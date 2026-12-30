#!/usr/bin/env python3
"""Inspect-style eval harness: Task = dataset + solver + scorer.

Adopts Inspect AI's separation (UK AISI) without the dependency:
solvers are pluggable (parent combo, child combo, reference),
scorers are execution-based (SWE-bench style: run candidate code
against frozen tests, never string-match), every sample logs
input/output/score for ledger provenance.
"""
import json, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from eval import extract_code, load_jsonl, run_candidate  # noqa: E402

class Task:
    def __init__(self, name, dataset, solver, scorer):
        self.name, self.dataset, self.solver, self.scorer = name, dataset, solver, scorer
    def run(self):
        samples = []
        for item in self.dataset:
            output = self.solver(item)
            samples.append({"id": item.get("id"), "tier": item.get("tier"),
                            "output": output, "score": self.scorer(item, output)})
        passed = sum(1 for s in samples if s["score"] == 1.0)
        tiers = {}
        for s in samples:
            t = tiers.setdefault(s["tier"], [0, 0]); t[1] += 1; t[0] += s["score"] == 1.0
        return {"task": self.name, "passed": passed, "total": len(samples),
                "accuracy": passed / len(samples) if samples else 0.0,
                "tiers": {k: f"{v[0]}/{v[1]}" for k, v in tiers.items()},
                "samples": samples}

def execution_scorer(item, output):
    """SWE-style: candidate code must pass frozen tests in sandbox."""
    ok, _ = run_candidate(extract_code(output or ""), item["tests"])
    return 1.0 if ok else 0.0

def reference_solver_factory(reference):
    by_id = {r["id"]: r.get("code", "") for r in reference}
    return lambda item: by_id.get(item["id"], "")

def self_test():
    held = load_jsonl(__file__.rsplit("/", 1)[0] + "/heldout.jsonl")
    ref = load_jsonl(__file__.rsplit("/", 1)[0] + "/reference.jsonl")
    result = Task("tiered-v2-reference", held, reference_solver_factory(ref),
                  execution_scorer).run()
    assert result["total"] == 20 and result["accuracy"] == 1.0, result["tiers"]
    bad = Task("bad", held, lambda item: "def f(): pass", execution_scorer).run()
    assert bad["accuracy"] < 1.0
    print(f"harness self-test PASS ref={result['passed']}/{result['total']} tiers={result['tiers']}")
    return 0

if __name__ == "__main__":
    sys.exit(self_test())
