#!/usr/bin/env python3
"""Orchestrator assignment + REAL validation of model proposals.

The local model (14B brain in Colab / same 14B GGUF on runners) proposes; this module and
fleet/policy.go dispose. A proposal is untrusted input: it must pass
schema validation (exact fields, types, ranges) AND the action allowlist
before anything executes. Standing authorisation explicitly excludes
workflow, secret, permission, deploy and spend writes — those are denied
here regardless of what the model proposes, and need a human yes on a
frozen payload.
"""
import argparse, json, os, sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROLES_PATH = os.path.join(_HERE, "..", "models", "roles.json")
ROLES = json.load(open(_ROLES_PATH))
RUNNER_ROLES = ["generator"]*10 + ["curator"]*4 + ["evaluator"]*3 + ["quantizer","administrator","orchestrator"]
ACTION_ROLES = dict(generate_shard="generator",evaluate="evaluator",quantize="quantizer",
                    ledger_append="administrator",embed="embedder")

def unique(pairs):
    if len(dict(pairs))!=len(pairs): raise ValidationError("duplicate key")
    return dict(pairs)

ALLOWED_ACTIONS = {"assign_role", "generate_shard", "evaluate",
                   "quantize", "ledger_append", "embed"}
DENIED_MARKERS = ("workflow", "secret", "permission", "deploy", "spend",
                  "token", "credential", ".github/", "push", "merge")
PROPOSAL_FIELDS = {"action", "role", "generation", "params"}
PLAN_FIELDS = {"runner", "role", "job", "generation"}


class ValidationError(ValueError):
    pass


def _check_no_denied(value, where):
    text = json.dumps(value).lower()
    for marker in DENIED_MARKERS:
        if marker in text:
            raise ValidationError(f"{where}: denied marker {marker!r} "
                                  f"(human-gated, outside standing authorisation)")


def validate_proposal(p):
    """Schema + allowlist validation for one model-proposed action."""
    if not isinstance(p, dict):
        raise ValidationError("proposal must be a JSON object")
    extra = set(p) - PROPOSAL_FIELDS
    if extra:
        raise ValidationError(f"unknown fields: {sorted(extra)}")
    missing = {"action", "role", "generation"} - set(p)
    if missing:
        raise ValidationError(f"missing fields: {sorted(missing)}")
    if type(p["action"]) is not str or p["action"] not in ALLOWED_ACTIONS:
        raise ValidationError(f"action not allowlisted: {p['action']!r}")
    if p["role"] not in RUNNER_ROLES+["embedder"] or ACTION_ROLES.get(p["action"],p["role"])!=p["role"]:
        raise ValidationError(f"unknown role: {p['role']!r}")
    if not isinstance(p["generation"], int) or isinstance(p["generation"], bool) \
            or not 0<=p["generation"]<=2147483647:
        raise ValidationError("generation must be a non-negative int")
    if "params" in p and not isinstance(p["params"], dict):
        raise ValidationError("params must be an object")
    _check_no_denied(p.get("params", {}), "params")
    for k,v in p.get("params",{}).items():
        if p["action"]!="generate_shard" or type(v)!=int or not (
                k=="seed" and 0<=v<=2147483647 or k=="count" and 1<=v<=200):
            raise ValidationError("invalid parameter")
    return True


def validate_plan(plan, runners=20):
    """Schema validation for a full runner assignment plan."""
    if not isinstance(plan, list) or len(plan) != runners:
        raise ValidationError(f"plan must be a list of {runners} assignments")
    seen = set()
    for entry in plan:
        if not isinstance(entry, dict) or set(entry) != PLAN_FIELDS:
            raise ValidationError(f"plan entry fields must be {sorted(PLAN_FIELDS)}: {entry!r}")
        r = entry["runner"]
        if type(r)!=int or not (0 <= r < runners) or r in seen:
            raise ValidationError(f"runner id invalid/duplicate: {r!r}")
        seen.add(r)
        if entry["role"] != RUNNER_ROLES[r%20]:
            raise ValidationError(f"role not runner-assignable: {entry['role']!r}")
        if entry["job"] != ROLES[entry["role"]]["job"]:
            raise ValidationError(f"job does not match roles.json for {entry['role']!r}")
        if type(entry["generation"])!=int or entry["generation"]!=plan[0]["generation"] or entry["generation"] < 0:
            raise ValidationError("generation must be a non-negative int")
    return True


def assign(generation: int, runners: int = 20):
    plan = [{"runner": i,
             "role": RUNNER_ROLES[i % len(RUNNER_ROLES)],
             "job": ROLES[RUNNER_ROLES[i % len(RUNNER_ROLES)]]["job"],
             "generation": generation} for i in range(runners)]
    validate_plan(plan, runners)
    return plan


def self_test():
    cases = [
        ({"action": "generate_shard", "role": "generator", "generation": 0,
          "params": {"seed": 3, "count": 20}}, True),
        ({"action": "assign_role", "role": "orchestrator", "generation": 1}, True),
        ({"action": "edit_workflow", "role": "administrator", "generation": 0}, False),
        ({"action": "generate_shard", "role": "generator", "generation": 0,
          "params": {"path": ".github/workflows/evolve.yml"}}, False),
        ({"action": "quantize", "role": "quantizer", "generation": -1}, False),
        ({"action": "evaluate", "role": "nobody", "generation": 0}, False),
        ({"action": "embed", "role": "embedder", "generation": 0,
          "surprise": True}, False),
        ({"action": "ledger_append", "role": "administrator", "generation": 0,
          "params": {"note": "rotate the secret token"}}, False),
        ("not-an-object", False),
    ]
    results = []
    for proposal, expected in cases:
        try:
            validate_proposal(proposal); ok = True
        except ValidationError:
            ok = False
        results.append({"proposal": proposal, "accepted": ok,
                        "expected": expected, "pass": ok == expected})
    plan_ok = validate_plan(assign(0))
    bad_plan = assign(0); bad_plan[1]["runner"] = 0
    try:
        validate_plan(bad_plan); dup_ok = True
    except ValidationError:
        dup_ok = False
    passed = all(r["pass"] for r in results) and plan_ok and not dup_ok
    print(json.dumps({"self_test": "PASS" if passed else "FAIL",
                      "proposal_cases": results,
                      "plan_valid": plan_ok,
                      "duplicate_runner_rejected": not dup_ok}, indent=1))
    return 0 if passed else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("generation", nargs="?", type=int, default=0)
    ap.add_argument("--validate", metavar="FILE",
                    help="validate a model proposal JSON file; exit 1 if denied")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test())
    if args.validate:
        try:
            validate_proposal(json.load(open(args.validate),object_pairs_hook=unique))
            print(json.dumps({"verdict": "ALLOW"}))
        except (ValidationError, json.JSONDecodeError) as e:
            print(json.dumps({"verdict": "DENY", "reason": str(e)}))
            sys.exit(1)
    else:
        print(json.dumps(assign(args.generation), indent=1))
