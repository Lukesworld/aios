"""Dynamic cycle controller: the system decides its own timeframe.

Fleet Admiral 30 Dec 2026: cycle dynamic, 5-60 minutes, system
decides. Supersedes fixed one-hour cycle (hour is now the ceiling,
5-min pulse the floor). Inputs are measured state, not vibes:
tok/s, cache warm/cold, eval-gain slope, fallback rate, dataset
size, Colab availability, brakes/budget. Outputs cycle minutes,
rows/shard, role mix (sums to 20 runners), pulse vs evolution.

Model proposes, deterministic bounds dispose: a model proposal is
adopted only inside the same bounds fleet/cycle_policy.go enforces
(defence in depth, two implementations). Every decision is ledgered
with its inputs; outcomes (eval gain, accepted rows, fallback) are
learned from: a bounded bias multiplier per mode, updated from
ledger history, so the controller improves from results instead of
repeating a fixed schedule. Brakes always win: kill-switch off,
budget exhausted, or generation cap -> hold, no cycle at any length.
"""
import argparse, hashlib, json, math, os

def rows_for(tok_s, seconds, tokens_per_row=256, slots=1, efficiency=0.85):
    # Merged from self/cycle.py (fixed one-hour planner, superseded):
    # work quantum sized to measured tok/s so runners stay busy.
    if tok_s <= 0 or seconds <= 0 or tokens_per_row <= 0: raise ValueError("positive inputs")
    return max(1, math.floor(tok_s * seconds * slots * efficiency / tokens_per_row))

MIN_MIN, MAX_MIN, PULSE_MAX, EVOL_MIN = 5, 60, 10, 15
RUNNERS = 20
ROLE_BOUNDS = {"generate": (6, 12), "curate": (2, 6), "eval": (2, 5),
               "quantize": (1, 1), "admin": (1, 1), "orchestrate": (1, 1)}
ROWS_CAP = 6

def _clamp(v, lo, hi): return max(lo, min(hi, v))

def validate_plan(p):
    """Mirror of fleet/cycle_policy.go ValidateCyclePlan. Returns
    list of violations (empty = valid)."""
    v = []
    if p.get("mode") not in ("pulse", "evolution", "hold"): v.append("mode")
    m = p.get("cycle_minutes")
    if not isinstance(m, int) or isinstance(m, bool): v.append("minutes type")
    elif p["mode"] == "hold":
        if m != 0: v.append("hold minutes must be 0")
    elif not MIN_MIN <= m <= MAX_MIN: v.append("minutes 5-60")
    elif p["mode"] == "pulse" and m > PULSE_MAX: v.append("pulse >10")
    elif p["mode"] == "evolution" and m < EVOL_MIN: v.append("evolution <15")
    r = p.get("rows_per_shard")
    if not isinstance(r, int) or isinstance(r, bool) or not 1 <= r <= ROWS_CAP: v.append("rows 1-6")
    mix = p.get("role_mix") or {}
    if set(mix) != set(ROLE_BOUNDS): v.append("role_mix keys")
    else:
        for k, (lo, hi) in ROLE_BOUNDS.items():
            if not isinstance(mix[k], int) or isinstance(mix[k], bool) or not lo <= mix[k] <= hi:
                v.append(f"role {k} {lo}-{hi}")
        if sum(mix.values()) != RUNNERS: v.append("role_mix sum != 20")
    inp = p.get("inputs")
    if not isinstance(inp, dict) or not inp:
        v.append("inputs required (brakes cannot be verified without them)")
        inp = {}
    if p["mode"] != "hold" and inp.get("failure_streak", 0) >= 1 and isinstance(r, int) and r > 2:
        v.append("prior failed/unresolved cycle requires rows<=2")
    if inp.get("fallback_rate", 0) > 0.5 and p["mode"] == "evolution":
        v.append("fallback>0.5 cannot evolve")
    if inp.get("colab_available") is not True and p["mode"] == "evolution":
        v.append("no Colab heart cannot evolve")
    # Brakes always win, at validator layer too (H1).
    if p["mode"] != "hold":
        if inp.get("continuous") != "on": v.append("kill-switch off cannot run")
        if not isinstance(inp.get("daily_budget_remaining"), int) or inp["daily_budget_remaining"] <= 0:
            v.append("daily budget exhausted cannot run")
        if not isinstance(inp.get("generations_remaining"), int) or inp["generations_remaining"] <= 0:
            v.append("max generations cannot run")
    if "allow" in p and p["allow"] != (p["mode"] != "hold"):
        v.append("allow inconsistent with mode")
    if p["mode"] != "hold" and "fleet_parallel_min" in p:
        if p.get("fleet_parallel_min", -1) + p.get("assemble_min", -1) != m:
            v.append("fleet+assemble != cycle_minutes")
        if p.get("assemble_min", -1) < 0: v.append("assemble negative")
    return v

def learn_bias(history):
    """Bounded per-mode minute bias from ledger outcomes.

    Reward per past cycle = eval_gain*10 + accepted_per_runner_hour/10
    - fallback_rate, normalised per minute so long cycles must earn
    their length. Bias in [0.7, 1.3]; no history -> 1.0 (neutral)."""
    agg, seen = {}, set()
    for h in history or []:
        d, o = h.get("decision") or {}, h.get("outcome") or {}
        mode, mins = d.get("mode"), d.get("cycle_minutes") or 0
        if mode not in ("pulse", "evolution") or not isinstance(mins, int) or mins <= 0: continue
        did = (d.get("decision_id"), d.get("generation"))
        if did[0] and did in seen: continue  # replay cannot manufacture evidence
        if did[0]: seen.add(did)
        # Dimensionally honest: eval gain per hour; accepted already a
        # per-runner-hour rate (no second division); fallback undiluted.
        gain = _clamp(o.get("eval_gain", 0) if isinstance(o.get("eval_gain", 0), (int, float)) else 0, -1, 1)
        acc = _clamp(o.get("accepted_per_runner_hour", 0) if isinstance(o.get("accepted_per_runner_hour", 0), (int, float)) else 0, 0, 200)
        fb = _clamp(o.get("fallback_rate", 0) if isinstance(o.get("fallback_rate", 0), (int, float)) else 0, 0, 1)
        reward = gain * 60 / mins + acc / 100 - fb
        s, n = agg.get(mode, (0.0, 0))
        agg[mode] = (s * 0.7 + reward, n + 1)  # EWMA recency decay
    bias = {}
    for mode in ("pulse", "evolution"):
        if mode in agg and agg[mode][1] >= 2:
            mean = agg[mode][0] / max(1.0, sum(0.7 ** k for k in range(agg[mode][1])))
            bias[mode] = round(_clamp(1.0 + mean, 0.7, 1.3), 4)
        else:
            bias[mode] = 1.0
    return bias

def _role_mix(mode, slope, fallback, dataset_rows):
    if mode == "pulse":  # diagnose: eval/curate heavy, generate light
        mix = {"generate": 8, "curate": 4, "eval": 5,
               "quantize": 1, "admin": 1, "orchestrate": 1}
    elif slope < 0:      # regressing: curate/eval gate harder
        mix = {"generate": 9, "curate": 5, "eval": 3,
               "quantize": 1, "admin": 1, "orchestrate": 1}
    elif dataset_rows < 500:  # hungry: generate heavy
        mix = {"generate": 12, "curate": 3, "eval": 2,
               "quantize": 1, "admin": 1, "orchestrate": 1}
    else:
        mix = {"generate": 10, "curate": 4, "eval": 3,
               "quantize": 1, "admin": 1, "orchestrate": 1}
    assert sum(mix.values()) == RUNNERS
    return mix

def decide(inp, proposal=None, history=None):
    """inp keys: tok_s, cache_warm, eval_gain_slope, fallback_rate,
    dataset_rows, colab_available, continuous, daily_budget_remaining,
    generations_remaining, failure_streak. Missing = measured default."""
    i = {"tok_s": 3.0, "cache_warm": False, "eval_gain_slope": 0.0,
         "fallback_rate": 0.0, "dataset_rows": 0, "colab_available": True,
         "continuous": "off", "daily_budget_remaining": 8,
         "generations_remaining": 100, "failure_streak": 0}
    unknown = set(inp or {}) - set(i)
    i.update({k: v for k, v in (inp or {}).items() if k in i})
    reasons = []
    bad = []
    if unknown: bad.append(f"unknown inputs {sorted(unknown)}")
    for k in ("tok_s", "eval_gain_slope", "fallback_rate"):
        if not isinstance(i[k], (int, float)) or isinstance(i[k], bool) or not math.isfinite(i[k]):
            bad.append(f"{k} not finite number")
    if not bad:
        if i["tok_s"] <= 0: bad.append("tok_s <= 0")
        if not 0 <= i["fallback_rate"] <= 1: bad.append("fallback_rate outside 0-1")
    for k in ("dataset_rows", "daily_budget_remaining", "generations_remaining", "failure_streak"):
        if not isinstance(i[k], int) or isinstance(i[k], bool) or i[k] < 0:
            bad.append(f"{k} not non-negative int")
    for k in ("cache_warm", "colab_available"):
        if not isinstance(i[k], bool): bad.append(f"{k} not bool")
    if bad:
        plan = {"mode": "hold", "cycle_minutes": 0, "rows_per_shard": 1,
                "role_mix": _role_mix("pulse", 0, 0, 0), "inputs": i,
                "reasons": ["invalid measured inputs, fail-closed: " + "; ".join(bad)],
                "allow": False}
        plan["decision_id"] = _decision_id(plan); return plan
    hold = None
    if i["continuous"] != "on": hold = "kill-switch CONTINUOUS != on"
    elif i["daily_budget_remaining"] <= 0: hold = "daily budget exhausted"
    elif i["generations_remaining"] <= 0: hold = "max generations reached"
    if hold:
        plan = {"mode": "hold", "cycle_minutes": 0, "rows_per_shard": 1,
                "role_mix": _role_mix("pulse", 0, 0, 0), "inputs": i,
                "reasons": [hold], "allow": False}
        plan["decision_id"] = _decision_id(plan); return plan

    overhead = 2 if i["cache_warm"] else 8  # download/load minutes
    # Score evolution appetite 0..1 from measured state.
    appetite = 0.45
    appetite += _clamp(i["eval_gain_slope"] * 4, -0.35, 0.35)
    if i["dataset_rows"] < 500: appetite += 0.15; reasons.append("dataset hungry")
    elif i["dataset_rows"] > 5000: appetite -= 0.1; reasons.append("dataset saturated")
    if i["fallback_rate"] > 0.5:
        appetite = 0.0; reasons.append("fallback>0.5: diagnose, do not burn hour")
    elif i["fallback_rate"] > 0.25:
        appetite -= 0.2; reasons.append("fallback elevated")
    if not i["colab_available"]:
        appetite = min(appetite, 0.2); reasons.append("no Colab heart: bank data only")
    if i["failure_streak"] >= 2:
        appetite = 0.0; reasons.append(f"failure streak {i['failure_streak']}: pulse")
    if i["eval_gain_slope"] < -0.02: reasons.append("eval regressing")
    elif i["eval_gain_slope"] > 0.02: reasons.append("eval gaining: feed it")
    if not i["cache_warm"]: reasons.append("cold cache overhead 8min")

    bias = learn_bias(history)
    if appetite <= 0.25:
        mode = "pulse"
        minutes = PULSE_MAX if i["cache_warm"] else PULSE_MAX  # cold load eats 8min
        if (i["fallback_rate"] > 0.5 or i["failure_streak"] >= 2) and i["cache_warm"]:
            minutes = MIN_MIN
        if bias["pulse"] < 0.85 and i["cache_warm"]:
            minutes = MIN_MIN  # learned pulse bias actually applies
    else:
        mode = "evolution"
        minutes = int(round((EVOL_MIN + appetite * (MAX_MIN - EVOL_MIN))
                            * bias["evolution"]))
        # Cold cache: short evolution wastes overhead fraction.
        if not i["cache_warm"]: minutes = max(minutes, 30)
        # Last cycle of the day: make it count if state is healthy.
        if i["daily_budget_remaining"] == 1 and appetite > 0.5:
            minutes = MAX_MIN; reasons.append("last budget cycle: full hour")
    minutes = int(_clamp(minutes, MIN_MIN, MAX_MIN))
    if mode == "pulse": minutes = min(minutes, PULSE_MAX)
    else: minutes = max(minutes, EVOL_MIN)

    # Model proposal: adopted only inside deterministic bounds.
    proposal_verdict = None
    if proposal:
        cand = {"mode": proposal.get("mode", mode),
                "cycle_minutes": proposal.get("cycle_minutes", minutes),
                "rows_per_shard": proposal.get("rows_per_shard", 2 if i["failure_streak"] >= 1 else ROWS_CAP),
                "role_mix": proposal.get("role_mix") or _role_mix(
                    proposal.get("mode", mode), i["eval_gain_slope"],
                    i["fallback_rate"], i["dataset_rows"]),
                "inputs": i}
        viol = validate_plan(cand)
        if cand["mode"] == "hold": viol.append("hold proposal rejected")
        if cand["mode"] != mode: viol.append("proposal cannot override controller mode")
        if abs(cand["cycle_minutes"] - minutes) > 10:
            viol.append("proposal minutes >10 from controller decision")
        if i["failure_streak"] >= 2 and cand["mode"] == "evolution":
            viol.append("failure streak cannot evolve")
        if viol:
            proposal_verdict = f"rejected: {viol}"
            reasons.append("model proposal outside bounds, controller plan stands")
        else:
            proposal_verdict = "adopted"
            mode, minutes = cand["mode"], cand["cycle_minutes"]
            reasons.append("model proposal inside bounds+controller mode: adopted")

    assemble_min = max(2, minutes // 6)
    fleet_min = max(1, minutes - overhead - assemble_min)
    assemble_min = minutes - fleet_min  # overhead rides in assemble tail accounting
    rows = _clamp(math.floor(rows_for(i["tok_s"], fleet_min * 60) * 4 / 10), 1, ROWS_CAP)
    if i["failure_streak"] >= 1: rows = min(rows, 2)
    mix = _role_mix(mode, i["eval_gain_slope"], i["fallback_rate"], i["dataset_rows"])
    if proposal_verdict == "adopted" and proposal:
        if proposal.get("rows_per_shard"): rows = min(rows, proposal["rows_per_shard"])
        if proposal.get("role_mix"): mix = proposal["role_mix"]
    plan = {"mode": mode, "cycle_minutes": minutes,
            "fleet_parallel_min": fleet_min,
            "assemble_min": assemble_min,
            "rows_per_shard": rows,
            "role_mix": mix,
            "inputs": i, "bias": bias, "appetite": round(appetite, 4),
            "overhead_min": overhead, "reasons": reasons,
            "proposal": proposal_verdict, "allow": True}
    viol = validate_plan(plan)
    assert not viol, viol
    plan["decision_id"] = _decision_id(plan)
    return plan

def _decision_id(plan):
    body = {k: plan[k] for k in ("mode", "cycle_minutes", "rows_per_shard",
            "role_mix", "inputs") if k in plan}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]

def inputs_from_ledger(entries, *, current_generation=None, **overrides):
    """Measured inputs from ledger history: slope from child scores,
    fallback/dataset from last CYCLE entry's controller outcome."""
    cycles = [e for e in entries
              if e.get("eval", {}).get("verdict") in ("CYCLE", "CYCLE_FAIL")]
    scores = [e["eval"]["child"] for e in cycles
              if isinstance(e.get("eval", {}).get("child"), (int, float))]
    slope = (scores[-1] - scores[0]) / max(1, len(scores) - 1) if len(scores) > 1 else 0.0
    last = cycles[-1]["eval"] if cycles else {}
    outcome = last.get("controller_outcome") or {}
    streak = 0
    if current_generation is None:
        verdicts = [e["eval"]["verdict"] for e in reversed(cycles)]
    else:
        latest = {e["generation"]: e.get("eval", {}).get("verdict")
                  for e in entries if type(e.get("generation")) is int
                  and e["generation"] < current_generation
                  and e.get("eval", {}).get("verdict") in ("RESERVED","CYCLE","CYCLE_FAIL")}
        verdicts = [latest[g] for g in sorted(latest, reverse=True)]
    for verdict in verdicts:
        if verdict in ("CYCLE_FAIL", "RESERVED"): streak += 1
        else: break
    inp = {"eval_gain_slope": round(slope, 6),
           "fallback_rate": outcome.get("fallback_rate", 0.0),
           "dataset_rows": outcome.get("dataset_rows", 0),
           "failure_streak": streak}
    inp.update(overrides); return inp

def history_from_ledger(entries):
    out = []
    for e in entries:
        ev = e.get("eval", {})
        if ev.get("controller") and ev.get("controller_outcome"):
            out.append({"decision": ev["controller"],
                        "outcome": ev["controller_outcome"]})
    return out

def self_test():
    base = {"continuous": "on", "cache_warm": True, "colab_available": True}
    p = decide({**base, "eval_gain_slope": 0.05, "dataset_rows": 100})
    assert p["mode"] == "evolution" and p["cycle_minutes"] >= 45, p
    assert decide({**base, "fallback_rate": 0.9})["mode"] == "pulse"
    assert decide({"continuous": "off"})["allow"] is False
    assert decide({**base, "colab_available": False})["mode"] == "pulse"
    bad = decide(base, proposal={"mode": "evolution", "cycle_minutes": 500})
    assert bad["proposal"].startswith("rejected") and bad["cycle_minutes"] <= 60
    print(json.dumps({"self_test": "PASS", "example": p}, indent=1))
    return 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--inputs", help="JSON file of measured inputs")
    ap.add_argument("--proposal", help="JSON file: model proposal")
    ap.add_argument("--ledger", help="derive inputs+history from ledger")
    ap.add_argument("--continuous", default=None)
    ap.add_argument("--daily-budget", type=int, default=None)
    ap.add_argument("--max-generations", type=int, default=None)
    ap.add_argument("--generation", type=int, default=None)
    ap.add_argument("--github-output", action="store_true")
    a = ap.parse_args()
    if a.self_test: raise SystemExit(self_test())
    inp = json.load(open(a.inputs)) if a.inputs else {}
    history = None
    if a.ledger and os.path.exists(a.ledger):
        entries = [json.loads(l) for l in open(a.ledger) if l.strip()]
        inp = {**inputs_from_ledger(entries,current_generation=a.generation), **inp}
        history = history_from_ledger(entries)
    if a.continuous: inp["continuous"] = a.continuous
    if a.daily_budget is not None and not (a.ledger and os.path.exists(a.ledger)):
        inp["daily_budget_remaining"] = 0  # authoritative state missing: hold
    if a.daily_budget is not None and a.ledger and os.path.exists(a.ledger):
        import time as _t
        entries = [json.loads(l) for l in open(a.ledger) if l.strip()]
        reserved = {e["generation"] for e in entries
                    if e.get("eval", {}).get("verdict") == "RESERVED"
                    and e.get("ts", 0) > _t.time() - 86400}
        inp["daily_budget_remaining"] = max(0, a.daily_budget - len(reserved))
    if a.max_generations is not None and a.generation is not None:
        inp["generations_remaining"] = max(0, a.max_generations - a.generation)
    prop = json.load(open(a.proposal)) if a.proposal else None
    plan = decide(inp, proposal=prop, history=history)
    print(json.dumps(plan, indent=1))
    out = os.environ.get("GITHUB_OUTPUT")
    if a.github_output and out:
        with open(out, "a") as f:
            f.write(f"allow={'true' if plan['allow'] else 'false'}\n")
            f.write(f"mode={plan['mode']}\ncycle_minutes={plan['cycle_minutes']}\n")
            f.write(f"rows_per_shard={plan['rows_per_shard']}\n")
            f.write(f"role_mix={json.dumps(plan['role_mix'])}\n")
            f.write(f"decision_id={plan['decision_id']}\n")
