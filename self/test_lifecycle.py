#!/usr/bin/env python3
"""Tests for lifecycle.py. Run: python3 -m unittest test_lifecycle -v
(from this directory) or python3 test_lifecycle.py. Pure stdlib."""
import copy
import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lifecycle as lc
from lifecycle import Brakes, Lifecycle, LifecycleError, State

CLEAR = Brakes(continuous=True, generation=1, max_generations=100,
               daily_used=0, daily_budget=8, backoff_active=False)


def make_life():
    ticks = itertools.count(1_700_000_000)
    life = Lifecycle(clock=lambda: next(ticks))
    life.register("gen0", state=State.PROMOTED)
    return life


def evaluating_child(life, gen_id="gen1", parent="gen0"):
    life.register(gen_id, parent_id=parent)
    life.transition(gen_id, State.EVALUATING)
    return gen_id


class TestStatesAndTransitions(unittest.TestCase):
    def test_all_five_states(self):
        self.assertEqual({s.value for s in State},
                         {"candidate", "evaluating", "promoted", "held", "rolled-back"})

    def test_happy_path_states(self):
        life = make_life()
        life.register("gen1", parent_id="gen0")
        self.assertIs(life.get("gen1").state, State.CANDIDATE)
        life.transition("gen1", "evaluating")
        decision = life.attempt_promotion("gen1", 0.60, 0.75, brakes=CLEAR)
        self.assertTrue(decision.allowed)
        self.assertIs(life.get("gen1").state, State.PROMOTED)
        self.assertEqual(life.current_id, "gen1")
        life.rollback()
        self.assertIs(life.get("gen1").state, State.ROLLED_BACK)
        self.assertEqual(life.current_id, "gen0")

    def test_held_round_trip(self):
        life = make_life()
        life.register("gen1", parent_id="gen0")
        life.transition("gen1", State.HELD)
        life.transition("gen1", State.CANDIDATE)
        life.transition("gen1", State.EVALUATING)
        life.transition("gen1", State.HELD)
        life.transition("gen1", State.EVALUATING)  # re-evaluate after hold

    def test_illegal_transitions(self):
        life = make_life()
        life.register("gen1", parent_id="gen0")
        with self.assertRaises(LifecycleError):  # candidate -> promoted bypass
            life.transition("gen1", State.PROMOTED)
        with self.assertRaises(LifecycleError):  # rollback bypass
            life.transition("gen1", State.ROLLED_BACK)
        with self.assertRaises(LifecycleError):  # same-state no-op
            life.transition("gen1", State.CANDIDATE)
        with self.assertRaises(LifecycleError):  # unknown generation
            life.transition("gen9", State.HELD)
        with self.assertRaises(LifecycleError):  # bogus state
            life.transition("gen1", "deployed")
        life.transition("gen1", State.EVALUATING)
        with self.assertRaises(LifecycleError):  # evaluating -> candidate
            life.transition("gen1", State.CANDIDATE)
        with self.assertRaises(LifecycleError):  # promoted head cannot move directly
            life.transition("gen0", State.HELD)

    def test_rolled_back_is_terminal(self):
        life = make_life()
        evaluating_child(life)
        life.rollback("gen1")
        for target in (State.CANDIDATE, State.EVALUATING, State.HELD):
            with self.assertRaises(LifecycleError):
                life.transition("gen1", target)
        with self.assertRaises(LifecycleError):
            life.rollback("gen1")
        with self.assertRaises(LifecycleError):
            life.attempt_promotion("gen1", 0.1, 0.9, brakes=CLEAR)

    def test_promotion_requires_evaluating(self):
        life = make_life()
        life.register("gen1", parent_id="gen0")  # still candidate
        with self.assertRaises(LifecycleError):
            life.attempt_promotion("gen1", 0.1, 0.9, brakes=CLEAR)


class TestPromotionGate(unittest.TestCase):
    def test_margin_boundary(self):
        self.assertTrue(lc.promotion_gate(0.60, 0.61, brakes=CLEAR).allowed)
        self.assertFalse(lc.promotion_gate(0.60, 0.609, brakes=CLEAR).allowed)
        self.assertFalse(lc.promotion_gate(0.60, 0.60, brakes=CLEAR).allowed)
        self.assertTrue(lc.promotion_gate(0.60, 0.65, brakes=CLEAR, margin=0.05).allowed)
        self.assertFalse(lc.promotion_gate(0.60, 0.649, brakes=CLEAR, margin=0.05).allowed)

    def test_zero_regressions_required(self):
        for regressions in (1, 3, ["task-7"], ("a", "b")):
            decision = lc.promotion_gate(0.10, 0.99, regressions=regressions, brakes=CLEAR)
            self.assertFalse(decision.allowed, regressions)
            self.assertTrue(any("regressions" in r for r in decision.reasons))
        self.assertTrue(lc.promotion_gate(0.10, 0.99, regressions=[], brakes=CLEAR).allowed)
        self.assertTrue(lc.promotion_gate(0.10, 0.99, regressions=0, brakes=CLEAR).allowed)

    def test_brakes_each_block(self):
        cases = [
            Brakes(continuous=False, generation=1),                      # kill-switch
            Brakes(continuous=True, generation=100, max_generations=100),  # max gens
            Brakes(continuous=True, generation=1, daily_used=8, daily_budget=8),
            Brakes(continuous=True, generation=1, backoff_active=True),
        ]
        for brakes in cases:
            decision = lc.promotion_gate(0.10, 0.99, brakes=brakes)
            self.assertFalse(decision.allowed, brakes)
            self.assertTrue(any(r.startswith("brakes:") for r in decision.reasons))
        # dict form, brake.py on/off spelling
        self.assertTrue(lc.promotion_gate(
            0.10, 0.99, brakes={"continuous": "on", "generation": 1}).allowed)
        self.assertFalse(lc.promotion_gate(
            0.10, 0.99, brakes={"continuous": "off", "generation": 1}).allowed)

    def test_brakes_missing_fails_closed(self):
        decision = lc.promotion_gate(0.10, 0.99)
        self.assertFalse(decision.allowed)
        self.assertTrue(any("fail-closed" in r for r in decision.reasons))

    def test_all_failures_reported_together(self):
        decision = lc.promotion_gate(0.90, 0.91, regressions=["t1"],
                                     brakes=Brakes(generation=1), margin=0.05)
        self.assertFalse(decision.allowed)
        self.assertEqual(len(decision.reasons), 3)  # margin + regressions + kill-switch

    def test_gate_input_validation(self):
        for args in [(-0.1, 0.5), (0.5, 1.1), (float("nan"), 0.5), (0.5, float("inf")),
                     (True, 0.5), ("0.5", 0.5)]:
            with self.assertRaises(LifecycleError, msg=str(args)):
                lc.promotion_gate(*args, brakes=CLEAR)
        for margin in (0, -0.01, 1.5, float("nan")):
            with self.assertRaises(LifecycleError, msg=str(margin)):
                lc.promotion_gate(0.1, 0.9, brakes=CLEAR, margin=margin)
        with self.assertRaises(LifecycleError):
            lc.promotion_gate(0.1, 0.9, regressions=-1, brakes=CLEAR)
        with self.assertRaises(LifecycleError):
            lc.promotion_gate(0.1, 0.9, brakes={"continuous": "maybe"})
        with self.assertRaises(LifecycleError):
            lc.promotion_gate(0.1, 0.9, brakes={"continuous": True, "turbo": True})

    def test_failed_gate_holds_parent(self):
        life = make_life()
        evaluating_child(life)
        decision = life.attempt_promotion("gen1", 0.60, 0.605, brakes=CLEAR)
        self.assertFalse(decision.allowed)
        self.assertIs(life.get("gen1").state, State.HELD)
        self.assertEqual(life.current_id, "gen0")  # HOLD_PARENT
        # Held is recoverable: re-evaluate with a passing score.
        life.transition("gen1", State.EVALUATING)
        self.assertTrue(life.attempt_promotion("gen1", 0.60, 0.70, brakes=CLEAR).allowed)
        self.assertEqual(life.current_id, "gen1")


class TestRollback(unittest.TestCase):
    def promote_chain(self):
        life = make_life()
        for n in (1, 2):
            evaluating_child(life, f"gen{n}", parent=f"gen{n - 1}")
            brakes = Brakes(continuous=True, generation=n)
            self.assertTrue(life.attempt_promotion(
                f"gen{n}", 0.50, 0.60, brakes=brakes).allowed)
        return life

    def test_rollback_chain_to_root(self):
        life = self.promote_chain()
        self.assertEqual(life.current_id, "gen2")
        self.assertEqual(life.rollback(reason="regression in prod"), "gen1")
        self.assertEqual(life.current_id, "gen1")
        self.assertEqual(life.rollback(), "gen0")
        self.assertEqual(life.current_id, "gen0")
        with self.assertRaises(LifecycleError):  # root: nowhere to roll back to
            life.rollback()

    def test_promoted_non_head_refused(self):
        life = self.promote_chain()
        with self.assertRaises(LifecycleError):
            life.rollback("gen1")  # gen2 head must go first
        self.assertEqual(life.current_id, "gen2")

    def test_discard_candidate_leaves_head(self):
        life = make_life()
        life.register("gen1", parent_id="gen0")
        self.assertEqual(life.rollback("gen1"), "gen0")
        self.assertEqual(life.current_id, "gen0")
        self.assertIs(life.get("gen1").state, State.ROLLED_BACK)

    def test_rollback_unknown(self):
        life = make_life()
        with self.assertRaises(LifecycleError):
            life.rollback("gen9")


class TestLineage(unittest.TestCase):
    def test_register_rules(self):
        life = Lifecycle(clock=lambda: 1_700_000_000)
        with self.assertRaises(LifecycleError):  # first must be root
            life.register("gen1", parent_id="gen0")
        life.register("gen0", state=State.PROMOTED)
        with self.assertRaises(LifecycleError):  # duplicate
            life.register("gen0")
        with self.assertRaises(LifecycleError):  # second root
            life.register("other-root")
        with self.assertRaises(LifecycleError):  # missing parent
            life.register("gen1", parent_id="ghost")
        with self.assertRaises(LifecycleError):  # self-parent
            life.register("gen1", parent_id="gen1")
        with self.assertRaises(LifecycleError):  # multiple parents
            life.register("gen1", parent_id=["gen0", "gen0"])
        with self.assertRaises(LifecycleError):  # non-root promoted bootstrap
            life.register("gen1", parent_id="gen0", state=State.PROMOTED)
        with self.assertRaises(LifecycleError):  # bad artefact hash
            life.register("gen1", parent_id="gen0", artefact_hash="xyz")
        with self.assertRaises(LifecycleError):  # bad id
            life.register("gen 1", parent_id="gen0")

    def test_branching_lineage_and_children(self):
        life = make_life()
        life.register("gen1a", parent_id="gen0")
        life.register("gen1b", parent_id="gen0")
        life.register("gen2", parent_id="gen1b")
        self.assertTrue(life.validate_lineage())
        self.assertEqual(life.lineage("gen2"), ["gen0", "gen1b", "gen2"])
        self.assertEqual(sorted(life.children("gen0")), ["gen1a", "gen1b"])

    def test_validate_lineage_valid_forms(self):
        self.assertEqual(lc.validate_lineage({"gen0": None, "gen1": "gen0"}), [])
        self.assertEqual(lc.validate_lineage(
            [{"id": "gen0", "parent_id": None}, {"id": "gen1", "parent": "gen0"}]), [])
        forest = {"a": None, "b": None, "c": "a"}
        self.assertTrue(lc.validate_lineage(forest))  # two roots by default
        self.assertEqual(lc.validate_lineage(forest, allow_multiple_roots=True), [])

    def test_validate_lineage_cycles(self):
        errors = lc.validate_lineage({"a": "b", "b": "a"})
        self.assertTrue(any("cycle" in e for e in errors), errors)
        errors = lc.validate_lineage({"root": None, "a": "c", "b": "a", "c": "b"})
        self.assertTrue(any("cycle" in e for e in errors), errors)
        errors = lc.validate_lineage({"a": "a"})
        self.assertTrue(any("self-parent" in e for e in errors), errors)

    def test_validate_lineage_single_parent(self):
        errors = lc.validate_lineage(
            [{"id": "gen0", "parent_id": None},
             {"id": "gen1", "parent_id": ["gen0", "other"]}])
        self.assertTrue(any("multiple parents" in e for e in errors), errors)
        errors = lc.validate_lineage(
            [{"id": "gen0", "parent_id": None},
             {"id": "gen1", "parent_id": "gen0"},
             {"id": "gen1", "parent_id": "gen0"}])
        self.assertTrue(any("duplicate" in e for e in errors), errors)
        errors = lc.validate_lineage(
            [{"id": "a", "parent_id": None}, {"id": "b", "parent_id": None},
             {"id": "c", "parent_id": "a"}, {"id": "c", "parent_id": "b"}])
        self.assertTrue(any("multiple parents" in e for e in errors), errors)

    def test_validate_lineage_missing_and_empty(self):
        self.assertTrue(any("missing parent" in e for e in
                            lc.validate_lineage({"gen1": "ghost"})))
        self.assertTrue(lc.validate_lineage({}))
        self.assertTrue(lc.validate_lineage([]))


class TestAuditLog(unittest.TestCase):
    def test_chain_structure(self):
        life = make_life()
        evaluating_child(life)
        life.attempt_promotion("gen1", 0.60, 0.75, brakes=CLEAR)
        life.rollback(reason="test")
        audit = life.audit
        self.assertTrue(life.verify_audit())
        self.assertTrue(lc.verify_audit(audit))
        self.assertEqual([e["seq"] for e in audit], list(range(len(audit))))
        self.assertEqual(audit[0]["prev"], lc.GENESIS)
        for prev, entry in zip(audit, audit[1:]):
            self.assertEqual(entry["prev"], prev["entry_hash"])
        self.assertEqual([e["event"] for e in audit],
                         ["register", "register", "transition", "promote", "rollback"])
        self.assertEqual(life.audit_head, audit[-1]["entry_hash"])
        json.dumps(audit)  # JSON-serialisable

    def test_hold_is_logged_with_gate_reasons(self):
        life = make_life()
        evaluating_child(life)
        life.attempt_promotion("gen1", 0.60, 0.99, regressions=["task-3"], brakes=CLEAR)
        hold = life.audit[-1]
        self.assertEqual(hold["event"], "hold")
        self.assertEqual(hold["to_state"], "held")
        self.assertFalse(hold["detail"]["gate"]["allowed"])
        self.assertEqual(hold["detail"]["gate"]["regressions"], ["task-3"])

    def test_tamper_gap_and_reorder_detected(self):
        life = make_life()
        evaluating_child(life)
        life.attempt_promotion("gen1", 0.60, 0.75, brakes=CLEAR)
        audit = life.audit

        tampered = copy.deepcopy(audit)
        tampered[1]["to_state"] = "promoted"
        self.assertFalse(lc.verify_audit(tampered))

        gapped = audit[:1] + audit[2:]
        self.assertFalse(lc.verify_audit(gapped))

        reordered = [audit[1], audit[0]] + audit[2:]
        self.assertFalse(lc.verify_audit(reordered))

        forged_hash = copy.deepcopy(audit)
        forged_hash[-1]["entry_hash"] = "0" * 64
        self.assertFalse(lc.verify_audit(forged_hash))

        self.assertFalse(lc.verify_audit("not-a-list"))
        self.assertTrue(lc.verify_audit([]))  # empty chain is vacuously valid

    def test_audit_is_a_copy(self):
        life = make_life()
        life.audit[0]["event"] = "forged"
        self.assertTrue(life.verify_audit())


class TestSnapshot(unittest.TestCase):
    def test_round_trip(self):
        life = make_life()
        evaluating_child(life)
        life.attempt_promotion("gen1", 0.60, 0.75, brakes=CLEAR)
        restored = Lifecycle.from_snapshot(json.loads(json.dumps(life.snapshot())))
        self.assertEqual(restored.current_id, "gen1")
        self.assertEqual(restored.audit_head, life.audit_head)
        self.assertEqual(restored.lineage("gen1"), ["gen0", "gen1"])
        self.assertIs(restored.get("gen1").state, State.PROMOTED)

    def test_snapshot_rejects_bad_lineage_and_audit(self):
        life = make_life()
        snap = life.snapshot()
        cyclic = copy.deepcopy(snap)
        cyclic["generations"] = [{"id": "a", "parent_id": "b", "state": "promoted"},
                                 {"id": "b", "parent_id": "a", "state": "promoted"}]
        cyclic["current_id"] = "a"
        with self.assertRaises(LifecycleError):
            Lifecycle.from_snapshot(cyclic)
        tampered = copy.deepcopy(snap)
        tampered["audit"][0]["detail"]["parent_id"] = "evil"
        with self.assertRaises(LifecycleError):
            Lifecycle.from_snapshot(tampered)
        bad_head = copy.deepcopy(snap)
        bad_head["current_id"] = "ghost"
        with self.assertRaises(LifecycleError):
            Lifecycle.from_snapshot(bad_head)


class TestCli(unittest.TestCase):
    def test_self_test_cli(self):
        script = Path(__file__).resolve().parent / "lifecycle.py"
        out = subprocess.run([sys.executable, str(script), "--self-test"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        verdict = json.loads(out.stdout)
        self.assertEqual(verdict["self_test"], "PASS")
        self.assertGreaterEqual(verdict["checks"], 8)
        self.assertEqual(len(verdict["audit_head"]), 64)


if __name__ == "__main__":
    unittest.main()
