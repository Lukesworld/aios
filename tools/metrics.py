#!/usr/bin/env python3
"""Observability: cycle metrics from ledger + provenance.

Efficient doctrine needs numbers per cycle: accepted rows/runner-hour,
fallback rate (silent to Ben, never silent to audit), eval margin,
near-dup rate. Emits one JSON object for ledger/shared-memory.
No external telemetry service, no Neurons.
"""
import json, sys
from collections import Counter

def cycle_metrics(ledger_entries, provenance_rows, runner_hours=20.0):
    verdicts = Counter(e.get("eval", {}).get("verdict", "?") for e in ledger_entries)
    rungs = Counter(r.get("rung", "?") for r in provenance_rows)
    total = max(1, sum(rungs.values()))
    accepted = sum(1 for r in provenance_rows if r.get("admitted"))
    return {
        "generations": len(ledger_entries), "verdicts": dict(verdicts),
        "rungs": dict(rungs),
        "fallback_rate": round(1 - rungs.get("14b", 0) / total, 4),
        "accepted_rows": accepted,
        "accepted_per_runner_hour": round(accepted / runner_hours, 2) if runner_hours else 0,
    }

def self_test():
    m = cycle_metrics([{"eval": {"verdict": "PROMOTE"}}],
                      [{"rung": "14b", "admitted": True}] * 8 +
                      [{"rung": "deterministic", "admitted": False}] * 2)
    assert m["fallback_rate"] == 0.2 and m["accepted_per_runner_hour"] == 0.4, m
    print("metrics self-test PASS", json.dumps(m))
    return 0

if __name__ == "__main__":
    sys.exit(self_test())
