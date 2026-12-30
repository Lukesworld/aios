#!/usr/bin/env python3
"""Tests for goals_eval: allowlist, hash split, contamination, freeze, gate.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest self.test_goals_eval
     PYTHONDONTWRITEBYTECODE=1 python3 self/test_goals_eval.py
(from gen0-encapsulated/; the second form works from anywhere)
"""
import itertools
import json
import math
import os
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import goals_eval as ge  # noqa: E402

GOAL = {"schema_version": ge.SCHEMA_VERSION, "proposal_id": "goal-1",
        "kind": "eval_suite", "title": "Harder held-out suite",
        "objective": "Generate tiered eval tasks and freeze the split.",
        "difficulty": "medium", "capabilities": ["generate", "evaluate"],
        "tags": ["coding"], "estimated_steps": 4,
        "generation": 0, "proposer": "gen0-model"}
TASK = {"schema_version": ge.SCHEMA_VERSION, "proposal_id": "tasks-1",
        "kind": "eval_task", "family": "merge_sorted", "difficulty": "hard",
        "count": 3, "seed": "gen0", "generation": 0,
        "proposer": "gen0-model"}

# Independent correct implementations: generated tests must pass against
# these, proving the reference case generators compute true expected values.
REFERENCE = {
    "add": lambda a, b: a + b,
    "reverse_str": lambda s: s[::-1],
    "count_vowels": lambda s: sum(c in "aeiou" for c in s.lower()),
    "factorial": math.factorial,
    "flatten": lambda xs: [x for sub in xs for x in sub],
    "dedupe_preserve": lambda xs: list(dict.fromkeys(xs)),
    "is_palindrome": lambda s: (t := "".join(
        c.lower() for c in s if c.isalnum())) == t[::-1],
    "sum_even": lambda xs: sum(x for x in xs if x % 2 == 0),
    "merge_sorted": lambda a, b: sorted(a + b),
    "rotate_left": lambda xs, k: xs[k % len(xs):] + xs[:k % len(xs)]
    if xs else [],
    "word_frequencies": lambda s: dict(Counter(s.lower().split())),
    "run_length_encode": lambda s: [(c, len(list(g)))
                                    for c, g in itertools.groupby(s)],
}


def suite(seed="test-seed"):
    return ge.generate_eval_suite(
        seed, {"easy": 3, "medium": 3, "hard": 3},
        {"easy": 2, "medium": 2, "hard": 2})


class ProposalValidation(unittest.TestCase):
    def test_valid_goal_and_task_admitted(self):
        self.assertEqual(ge.validate_proposal(GOAL), ())
        self.assertEqual(ge.validate_proposal(TASK), ())
        self.assertIs(ge.admit_proposal(GOAL), GOAL)

    def test_allowlist_rejections(self):
        bad = [
            {**GOAL, "deploy": True},                       # unknown key
            {**GOAL, "kind": "workflow_edit"},              # unlisted kind
            {**GOAL, "capabilities": ["spend"]},            # unlisted cap
            {**GOAL, "capabilities": ["generate", "push"]},
            {**GOAL, "capabilities": []},
            {**GOAL, "tags": ["secrets"]},
            {**GOAL, "schema_version": "goals-eval-v2"},
            {**GOAL, "difficulty": "extreme"},
            {**GOAL, "estimated_steps": 0},
            {**GOAL, "estimated_steps": ge.MAX_STEPS + 1},
            {**GOAL, "estimated_steps": True},              # bool is not int
            {**GOAL, "generation": -1},
            {**GOAL, "proposal_id": "Not A Slug!"},
            {**GOAL, "objective": "  "},
            {k: v for k, v in GOAL.items() if k != "objective"},
            {**TASK, "family": "shell_command"},
            {**TASK, "difficulty": "easy"},                 # tier mismatch
            {**TASK, "count": 0},
            {**TASK, "count": ge.MAX_TASK_COUNT + 1},
            {**TASK, "capabilities": ["read"]},             # task caps only
            {**TASK, "prompt": "assert True"},              # proposer tests
            {**TASK, "tests": "assert True"},
            "not a dict", None, 42, [],
        ]
        for proposal in bad:
            with self.subTest(proposal=repr(proposal)[:60]):
                self.assertTrue(ge.validate_proposal(proposal))
                with self.assertRaises(ge.ValidationError):
                    ge.admit_proposal(proposal)

    def test_malformed_types_do_not_crash_validator(self):
        for proposal in ({**GOAL, "kind": ["eval_suite"]},
                         {**GOAL, "tags": [["coding"]]},
                         {**GOAL, "capabilities": [{}]},
                         {**TASK, "family": ["add"]},
                         {**GOAL, 7: "x"}):
            self.assertTrue(ge.validate_proposal(proposal))


class GenerationAndSplit(unittest.TestCase):
    def test_families_cover_all_tiers(self):
        for tier in ge.TIERS:
            self.assertTrue(ge.FAMILIES_BY_TIER[tier], tier)
        self.assertEqual(set(ge.FAMILIES), set(REFERENCE))

    def test_generated_tests_pass_reference(self):
        for family in sorted(ge.FAMILIES):
            for index in range(5):
                task = ge.make_task(family, "check|%s|%d" % (family, index))
                self.assertEqual(task["tier"], ge.FAMILIES[family]["tier"])
                exec(task["tests"], {family: REFERENCE[family]})

    def test_suite_exact_quotas_and_determinism(self):
        first, second = suite(), suite()
        self.assertEqual(first["tier_counts"],
                         {"train": {"easy": 3, "medium": 3, "hard": 3},
                          "heldout": {"easy": 2, "medium": 2, "hard": 2}})
        self.assertEqual([t["id"] for t in first["heldout"]],
                         [t["id"] for t in second["heldout"]])
        self.assertNotEqual([t["id"] for t in suite("other")["heldout"]],
                            [t["id"] for t in first["heldout"]])

    def test_split_is_pure_function_of_content(self):
        # The same task lands in the same split alone, shuffled, or in a
        # different batch: a held-out task cannot be re-proposed into train.
        result = suite()
        everyone = result["train"] + result["heldout"]
        for task in everyone:
            self.assertEqual(ge.split_of(task), task["split"])
        train, heldout = ge.split_by_hash(list(reversed(everyone)))
        self.assertEqual({t["id"] for t in train},
                         {t["id"] for t in result["train"]})
        self.assertEqual({t["id"] for t in heldout},
                         {t["id"] for t in result["heldout"]})
        self.assertFalse({t["content_hash"] for t in train}
                         & {t["content_hash"] for t in heldout})

    def test_split_rejects_duplicates_and_id_conflicts(self):
        task = ge.make_task("add", "dup|1")
        with self.assertRaises(ge.ValidationError):
            ge.split_by_hash([task, dict(task)])
        renamed = {**task, "id": "add-renamed"}
        with self.assertRaises(ge.ValidationError):
            ge.split_by_hash([task, renamed])  # same content, new id
        other = ge.make_task("add", "dup|2")
        with self.assertRaises(ge.ValidationError):
            ge.split_by_hash([task, {**other, "id": task["id"]}])
        with self.assertRaises(ValueError):
            ge.split_of(task, heldout_fraction=1)
        with self.assertRaises(ValueError):
            ge.generate_eval_suite("s", {}, {})  # empty heldout
        with self.assertRaises(ValueError):
            ge.generate_eval_suite("s", {"easy": -1}, {"easy": 1})

    def test_generate_from_proposals(self):
        proposals = [TASK,
                     {**TASK, "proposal_id": "tasks-2", "family": "add",
                      "difficulty": "easy", "count": 6}]
        result = ge.generate_from_proposals(proposals)
        self.assertEqual(len(result["train"]) + len(result["heldout"]), 9)
        self.assertTrue(result["contamination"]["ok"])
        with self.assertRaises(ge.ValidationError):
            ge.generate_from_proposals([{**TASK, "count": 999}])


class Contamination(unittest.TestCase):
    def setUp(self):
        result = suite()
        self.train, self.heldout = result["train"], result["heldout"]

    def test_clean_suite(self):
        report = ge.assert_no_contamination(
            self.train, self.heldout,
            corpus=["unrelated training text about sorting"])
        self.assertTrue(report["ok"])

    def test_exact_and_renamed_leaks(self):
        for leaked in (self.heldout[0],
                       {**self.heldout[0], "id": "fresh-id"}):
            report = ge.check_contamination([leaked], self.heldout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["overlaps"][0]["heldout_id"],
                             self.heldout[0]["id"])

    def test_normalised_and_tests_only_leaks(self):
        held = self.heldout[0]
        reworded = {"id": "x1", "tier": held["tier"],
                    "prompt": "  " + held["prompt"].upper() + " !!",
                    "tests": held["tests"].replace("assert", "ASSERT")}
        self.assertFalse(ge.check_contamination([reworded], self.heldout)["ok"])
        tests_only = {"id": "x2", "tier": held["tier"],
                      "prompt": "A completely different wording.",
                      "tests": held["tests"]}
        report = ge.check_contamination([tests_only], self.heldout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["overlaps"][0]["type"], "tests")

    def test_shared_prompt_alone_is_not_contamination(self):
        held = self.heldout[0]
        sibling = {"id": "x3", "tier": held["tier"], "prompt": held["prompt"],
                   "tests": "assert something_else() == 1"}
        self.assertTrue(ge.check_contamination([sibling], self.heldout)["ok"])

    def test_corpus_scan(self):
        held = self.heldout[0]
        for corpus in (["row: " + held["tests"]],
                       [{"text": held["prompt"] + " " + held["tests"]}]):
            report = ge.check_corpus_contamination(self.heldout, corpus)
            self.assertFalse(report["ok"])
        with self.assertRaises(ge.ContaminationError):
            ge.assert_no_contamination(
                self.train, self.heldout, corpus=[held["tests"]])


class FrozenManifest(unittest.TestCase):
    def setUp(self):
        self.heldout = suite()["heldout"]
        self.manifest = ge.freeze_heldout(
            self.heldout, generation=0, suite_seed="test-seed")

    def test_freeze_is_deterministic_and_order_free(self):
        again = ge.freeze_heldout(list(reversed(self.heldout)),
                                  generation=0, suite_seed="test-seed")
        self.assertEqual(again, self.manifest)
        self.assertTrue(ge.verify_frozen_manifest(
            list(reversed(self.heldout)), self.manifest)["ok"])
        self.assertEqual(self.manifest["count"], len(self.heldout))
        self.assertEqual(self.manifest["tier_counts"],
                         {"easy": 2, "medium": 2, "hard": 2})

    def test_tamper_add_remove_mutate_detected(self):
        mutated = [{**self.heldout[0],
                    "tests": self.heldout[0]["tests"] + "\n# easier"}] \
            + self.heldout[1:]
        for tasks in (mutated, self.heldout[1:],
                      self.heldout + [ge.make_task("add", "extra|1")]):
            self.assertFalse(
                ge.verify_frozen_manifest(tasks, self.manifest)["ok"])
        forged = {**self.manifest, "manifest_hash": "0" * 64}
        self.assertFalse(
            ge.verify_frozen_manifest(self.heldout, forged)["ok"])
        with self.assertRaises(ValueError):
            ge.freeze_heldout([])


class PromotionGate(unittest.TestCase):
    def setUp(self):
        self.heldout = suite()["heldout"]
        self.manifest = ge.freeze_heldout(self.heldout, suite_seed="test-seed")
        self.ids = [t["id"] for t in self.heldout]
        self.parent = {i: n < 3 for n, i in enumerate(self.ids)}
        self.child = {i: True for i in self.ids}

    def gate(self, parent, child, **kw):
        return ge.promotion_gate(parent, child, heldout=self.heldout,
                                 manifest=self.manifest, **kw)

    def test_promote_on_margin_zero_regressions(self):
        verdict = self.gate(self.parent, self.child, margin=0.01)
        self.assertEqual(verdict["verdict"], "PROMOTE")
        self.assertEqual(verdict["regressions"], [])
        self.assertEqual(verdict["tiers"]["easy"]["tasks"], 2)
        self.assertGreater(verdict["weighted"]["child"],
                           verdict["weighted"]["parent"])

    def test_equal_and_below_margin_hold(self):
        self.assertEqual(self.gate(self.child, self.child)["verdict"],
                         "HOLD_PARENT")  # reference vs reference never promotes
        # +3/6 = 0.5 improvement does not clear a 0.51 margin.
        verdict = self.gate(self.parent, self.child, margin=0.51)
        self.assertEqual(verdict["verdict"], "HOLD_PARENT")
        self.assertIn("margin_not_met", verdict["reasons"])
        self.assertEqual(self.gate(self.parent, self.child,
                                   margin=0.5)["verdict"], "PROMOTE")

    def test_any_regression_holds_despite_margin(self):
        child = {**self.child, self.ids[0]: False}
        verdict = self.gate(self.parent, child, margin=0.01)
        self.assertEqual(verdict["verdict"], "HOLD_PARENT")
        self.assertEqual(verdict["regressions"], [self.ids[0]])

    def test_structural_problems_fail_closed(self):
        cases = [
            ({**self.parent, "extra": True}, self.child),   # extra id
            ({k: v for k, v in self.parent.items()
              if k != self.ids[0]}, self.child),            # missing id
            (self.parent, {i: "yes" for i in self.ids}),    # non-bool
            ({}, {}),
            (None, self.child),
        ]
        for parent, child in cases:
            self.assertEqual(self.gate(parent, child)["verdict"],
                             "HOLD_PARENT")
        forged = {**self.manifest, "manifest_hash": "0" * 64}
        verdict = ge.promotion_gate(self.parent, self.child,
                                    heldout=self.heldout, manifest=forged)
        self.assertEqual(verdict["verdict"], "HOLD_PARENT")
        self.assertIn("manifest_mismatch", verdict["reasons"])
        with self.assertRaises(ValueError):
            self.gate(self.parent, self.child, margin=0)

    def test_list_form_results(self):
        parent = [{"id": i, "pass": p} for i, p in self.parent.items()]
        child = [{"id": i, "pass": p} for i, p in self.child.items()]
        self.assertEqual(self.gate(parent, child)["verdict"], "PROMOTE")


class Cli(unittest.TestCase):
    def test_self_test_cli(self):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("goals_eval.py")),
             "--self-test"], capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(all(report["checks"].values()))
        self.assertRegex(report["manifest_hash"], r"^[0-9a-f]{64}$")
        self.assertEqual(ge.self_test()["manifest_hash"],
                         report["manifest_hash"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
