#!/usr/bin/env python3
"""Self-trigger brakes with NEXT+RESERVED reservation semantics.

Ledger state per generation is its LATEST entry:
  RESERVED   generation claimed, pushed to ledger BEFORE dispatch/fleet
  CYCLE      generation completed
  CYCLE_FAIL generation completed as failure (counts toward backoff)

Purposes:
  --purpose dispatch (default): may generation N be dispatched?
      Allowed only if N == max_completed+1, no RESERVED entry for
      N (or later) exists, kill-switch on, N < max-generations,
      failure backoff elapsed, daily budget not exhausted.
      Caller must then append RESERVED for N, commit+push, and only
      dispatch after that push succeeds (push-before-dispatch), so a
      duplicate dispatcher sees the reservation and stands down.
  --purpose reserve: may generation N proceed to fleet work?
      Allowed if N is already RESERVED (idempotent: the reservation
      was pushed before dispatch) or N == max_completed+1 with no
      reservation yet (caller appends RESERVED + pushes before fleet).

Daily budget counts distinct generations RESERVED in last 24h.
Backoff counts trailing completed CYCLE_FAIL generations.
Exit 0 always: a brake is a decision, not a job failure. A corrupt
ledger raises (fail-closed: no dispatch on unverified history).
"""
import argparse, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ledger import load

def decide(entries, generation, max_generations, daily_budget, continuous, purpose, now=None):
    now = time.time() if now is None else now
    latest, reserved_at = {}, {}
    for e in entries:
        latest[e["generation"]] = e
        if str(e.get("eval", {}).get("verdict", "")) == "RESERVED":
            reserved_at[e["generation"]] = e.get("ts", 0)
    # New CYCLE entries mean dataset ready, not training complete. A later
    # owner-controlled independent review record may release the next cycle.
    # Hash binding is evidence; this function grants no write or model authority.
    pending = {}
    for e in entries:
        g=e["generation"]; ev=e.get("eval",{}); verdict=ev.get("verdict")
        if verdict=="CYCLE" and ev.get("training_pending") is True:
            pending[g]=e.get("entry_hash")
        elif verdict=="TRAINING_REVIEWED":
            if (g not in pending or not pending[g] or ev.get("cycle_receipt")!=pending[g]
                or not re.fullmatch(r"[0-9a-f]{64}",str(ev.get("training_receipt_sha256","")))
                or ev.get("review_verdict")!="HOLD_PARENT"):
                return False,"invalid or unbound training review"
            del pending[g]
        elif verdict=="CYCLE_FAIL":
            pending.pop(g,None)
    if pending:
        return False, "await independently reviewed supervised training return"
    completed = [g for g, e in latest.items()
                 if str(e.get("eval", {}).get("verdict", "")) in ("CYCLE", "CYCLE_FAIL", "TRAINING_REVIEWED")]
    expected = max(completed, default=-1) + 1
    reserved = [g for g, e in latest.items()
                if str(e.get("eval", {}).get("verdict", "")) == "RESERVED"]
    if continuous != "on":
        return False, "kill-switch: CONTINUOUS != on"
    if generation >= max_generations:
        return False, f"max-generations {max_generations} reached"
    if purpose == "reserve" and generation in reserved and generation == expected:
        return True, "already-reserved (pushed before dispatch)"
    if generation != expected:
        return False, f"stale or skipped generation: expected {expected}"
    if any(g >= generation for g in reserved):
        return False, "already-reserved: duplicate dispatch refused"
    streak = 0
    for g in sorted(completed, reverse=True):
        if str(latest[g].get("eval", {}).get("verdict", "")) == "CYCLE_FAIL":
            streak += 1
        else:
            break
    if streak:
        backoff = min(3600 * (2 ** min(5, streak - 1)), 86400)
        last = latest[max(completed)].get("ts", 0)
        if last and now - last < backoff:
            return False, f"failure backoff: streak={streak} need {backoff}s since last entry"
    today = [g for g, ts in reserved_at.items() if ts > now - 86400]
    if generation not in reserved_at and len(today) >= daily_budget:
        return False, f"daily budget {daily_budget} cycles/24h reached"
    return True, "ok"

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ledger", default="ledger/ledger.jsonl")
    p.add_argument("--generation", type=int, required=True)
    p.add_argument("--max-generations", type=int, default=100)
    p.add_argument("--daily-budget", type=int, default=8)
    p.add_argument("--continuous", default="off")
    p.add_argument("--purpose", choices=("dispatch", "reserve"), default="dispatch")
    a = p.parse_args()
    entries = load(a.ledger)  # raises on tamper: fail-closed
    allow, reason = decide(entries, a.generation, a.max_generations,
                           a.daily_budget, a.continuous, a.purpose)
    print(json.dumps({"allow": allow, "reason": reason, "generation": a.generation,
                      "purpose": a.purpose, "max_generations": a.max_generations,
                      "daily_budget": a.daily_budget}))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"allow={'true' if allow else 'false'}\nreason={reason}\n")

if __name__ == "__main__":
    main()
