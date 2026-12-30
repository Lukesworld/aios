#!/usr/bin/env python3
"""Tests for curriculum.py. Run: python3 -m unittest test_curriculum -v
(or python3 test_curriculum.py) from this directory. Pure stdlib."""
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from curriculum import (  # noqa: E402
    AdmissionPolicy, CurriculumConfig, DistillationPlan, Example,
    MonitorThresholds, Stage, TeacherSnapshot, admit_dataset,
    assess_collapse, dataset_metrics, difficulty_target, difficulty_window,
    evaluate_advancement, external_fraction, kl_divergence, normalize_text,
    plan_mix, regression_guard, select_mix, self_generated_fraction, softmax,
    validate_mix,
)

CONFIG = CurriculumConfig()
CORE = CONFIG.stage("core")


def ext(i, difficulty=0.4, **kw):
    kw.setdefault("verified", True)
    kw.setdefault("provenance", "real-tests")
    return Example(id=f"ext-{i}", source="external", difficulty=difficulty,
                   topic=f"topic{i % 8}",
                   text=f"external case{i} alpha{i} beta{i} gamma{i}", **kw)


def self_row(i, difficulty=0.4, **kw):
    return Example(id=f"self-{i}", source="self", difficulty=difficulty,
                   topic=f"topic{i % 8}",
                   text=f"self attempt{i} epsilon{i} zeta{i} eta{i}", **kw)


def good_dataset():
    plan = DistillationPlan(TeacherSnapshot("parent-gen0", 0, "a" * 64), 1)
    rows = [ext(i, 0.25 + (i % 10) * 0.03) for i in range(40)]
    rows += [self_row(i, 0.30 + (i % 10) * 0.025) for i in range(30)]
    rows += [plan.make_example(id=f"distill-{i}",
                               difficulty=0.35 + (i % 5) * 0.04,
                               topic=f"topic{i % 8}",
                               text=f"teacher trace{i} iota{i} kappa{i}")
             for i in range(10)]
    return rows, plan


class TestExampleValidation(unittest.TestCase):
    def test_bad_source_difficulty_and_text(self):
        with self.assertRaises(ValueError):
            Example(id="x", text="hello world", source="synthetic",
                    difficulty=0.5)
        with self.assertRaises(ValueError):
            Example(id="x", text="hello world", source="self", difficulty=1.5)
        with self.assertRaises(ValueError):
            Example(id="x", text="!!! ???", source="self", difficulty=0.5)
        with self.assertRaises(ValueError):
            Example(id="", text="hello", source="self", difficulty=0.5)

    def test_teacher_id_only_for_distill(self):
        with self.assertRaises(ValueError):  # distill without teacher
            Example(id="x", text="hello world", source="distill",
                    difficulty=0.5)
        with self.assertRaises(ValueError):  # self claiming a teacher
            Example(id="x", text="hello world", source="self",
                    difficulty=0.5, teacher_id="parent")

    def test_normalize_and_hash_ignore_case_punct_space(self):
        a = Example(id="a", text="Hello,  WORLD!", source="self",
                    difficulty=0.5)
        b = Example(id="b", text="hello world", source="self",
                    difficulty=0.5)
        self.assertEqual(normalize_text(a.text), "hello world")
        self.assertEqual(a.content_hash, b.content_hash)


class TestStagesAndRamp(unittest.TestCase):
    def test_default_stages_ramp_and_respect_floor_cap(self):
        centres = [s.difficulty_centre for s in CONFIG.stages]
        self.assertEqual(centres, sorted(centres))
        for stage in CONFIG.stages:
            self.assertGreaterEqual(stage.mix_external,
                                    CONFIG.min_external_fraction)
            self.assertLessEqual(stage.self_generated_fraction,
                                 CONFIG.max_self_generated_fraction)

    def test_config_rejects_zero_floor_and_full_cap(self):
        with self.assertRaises(ValueError):
            CurriculumConfig(min_external_fraction=0.0)
        with self.assertRaises(ValueError):
            CurriculumConfig(max_self_generated_fraction=1.0)

    def test_config_rejects_stage_below_floor(self):
        bad = Stage("bad", 0.0, 0.5, 0.10, 0.80, 0.10)
        with self.assertRaises(ValueError):
            CurriculumConfig(stages=(bad,))

    def test_stage_mix_must_sum_to_one(self):
        with self.assertRaises(ValueError):
            Stage("bad", 0.0, 0.5, 0.5, 0.5, 0.5)

    def test_ramp_monotone_endpoints_all_schedules(self):
        for schedule in ("linear", "cosine", "step"):
            vals = [difficulty_target(p / 50, schedule=schedule)
                    for p in range(51)]
            self.assertEqual(vals, sorted(vals), schedule)
            self.assertAlmostEqual(vals[0], 0.10)
            self.assertAlmostEqual(vals[-1], 0.90)
        with self.assertRaises(ValueError):
            difficulty_target(1.5)
        with self.assertRaises(ValueError):
            difficulty_target(0.5, schedule="exponential-ish")

    def test_difficulty_window_clamped(self):
        lo, hi = difficulty_window(0.0, width=0.9)
        self.assertEqual(lo, 0.0)
        self.assertLessEqual(hi, 1.0)
        lo, hi = difficulty_window(1.0, width=0.9)
        self.assertEqual(hi, 1.0)
        self.assertGreaterEqual(lo, 0.0)

    def test_stage_for_progress(self):
        self.assertEqual(CONFIG.stage_for_progress(0.0).name, "foundation")
        self.assertEqual(CONFIG.stage_for_progress(0.5).name, "stretch")
        self.assertEqual(CONFIG.stage_for_progress(1.0).name, "frontier")
        with self.assertRaises(ValueError):
            CONFIG.stage_for_progress(-0.1)
        with self.assertRaises(ValueError):
            CONFIG.stage("nope")

    def test_advancement_gate(self):
        self.assertTrue(evaluate_advancement(CONFIG, "foundation", 200, 0.9)[0])
        self.assertFalse(evaluate_advancement(CONFIG, "foundation", 5, 0.9)[0])
        self.assertFalse(evaluate_advancement(CONFIG, "foundation", 200, 0.5)[0])
        self.assertFalse(evaluate_advancement(
            CONFIG, "foundation", 200, 0.9, collapse_ok=False)[0])
        ok, reasons = evaluate_advancement(CONFIG, "frontier", 9999, 1.0)
        self.assertFalse(ok)
        self.assertTrue(any("terminal" in r for r in reasons))


class TestMixFloorCap(unittest.TestCase):
    def test_required_external_rounding_is_adversarial(self):
        # floor 0.30 / cap 0.70: size 7 needs ceil(2.1)=3 external,
        # and 7 - floor(4.9) = 3; size 3 needs 1 by floor but
        # 3 - floor(2.1) = 1... size 9: ceil(2.7)=3, 9-floor(6.3)=3.
        self.assertEqual(CONFIG.required_external(10), 3)
        self.assertEqual(CONFIG.required_external(7), 3)
        self.assertEqual(CONFIG.required_external(3), 1)
        strict = CurriculumConfig(min_external_fraction=0.5,
                                  max_self_generated_fraction=0.4,
                                  stages=(Stage("s", 0.0, 0.5, 0.6, 0.3, 0.1),))
        # cap binds harder than floor: 10 - floor(4.0) = 6 > ceil(5.0)
        self.assertEqual(strict.required_external(10), 6)
        self.assertEqual(strict.max_self_generated(10), 4)

    def test_plan_mix_always_sums_and_respects_floor_cap(self):
        for stage in CONFIG.stages:
            for size in list(range(1, 60)) + [100, 333, 1000]:
                counts = plan_mix(size, stage, CONFIG)
                self.assertEqual(sum(counts.values()), size)
                self.assertGreaterEqual(counts["external"],
                                        CONFIG.required_external(size))
                self.assertLessEqual(counts["self"] + counts["distill"],
                                     CONFIG.max_self_generated(size))

    def test_validate_mix(self):
        ok, _ = validate_mix([ext(i) for i in range(5)] +
                             [self_row(i) for i in range(5)], CONFIG)
        self.assertTrue(ok)
        ok, reasons = validate_mix([self_row(i) for i in range(10)], CONFIG)
        self.assertFalse(ok)
        self.assertEqual(len(reasons), 2)  # floor and cap both breached
        ok, reasons = validate_mix([], CONFIG)
        self.assertFalse(ok)

    def test_select_mix_honours_floor_cap_and_orders_easy_to_hard(self):
        pool = [ext(i, 0.2 + (i % 10) * 0.04) for i in range(60)]
        pool += [self_row(i, 0.2 + (i % 10) * 0.04) for i in range(60)]
        selected = select_mix(pool, 50, CORE, CONFIG)
        self.assertEqual(len(selected), 50)
        self.assertGreaterEqual(external_fraction(selected), 0.30)
        self.assertLessEqual(self_generated_fraction(selected), 0.70)
        difficulties = [ex.difficulty for ex in selected]
        self.assertEqual(difficulties, sorted(difficulties))
        # deterministic
        again = select_mix(list(reversed(pool)), 50, CORE, CONFIG)
        self.assertEqual([e.id for e in selected], [e.id for e in again])

    def test_select_mix_refuses_to_dilute_ground_truth(self):
        pool = [self_row(i) for i in range(100)] + [ext(i) for i in range(5)]
        with self.assertRaisesRegex(ValueError, "external floor"):
            select_mix(pool, 40, CORE, CONFIG)

    def test_select_mix_backfills_with_external_when_self_runs_dry(self):
        pool = [ext(i) for i in range(50)] + [self_row(i) for i in range(2)]
        selected = select_mix(pool, 20, CORE, CONFIG)
        self.assertEqual(len(selected), 20)
        self.assertGreaterEqual(external_fraction(selected), 0.30)

    def test_select_mix_rejects_oversize_and_duplicate_ids(self):
        pool = [ext(0), ext(0)]
        with self.assertRaises(ValueError):
            select_mix(pool, 5, CORE, CONFIG)
        with self.assertRaises(ValueError):
            select_mix(pool, 2, CORE, CONFIG)


class TestDistillation(unittest.TestCase):
    def test_teacher_must_be_frozen_parent(self):
        with self.assertRaises(ValueError):
            TeacherSnapshot("m", 0, "a" * 64, frozen=False)
        with self.assertRaises(ValueError):
            TeacherSnapshot("m", 0, "not-a-hash")
        teacher = TeacherSnapshot("parent", 2, "a" * 64)
        with self.assertRaises(ValueError):  # self-distillation, same gen
            DistillationPlan(teacher, student_generation=2)
        with self.assertRaises(ValueError):  # skipping a generation
            DistillationPlan(teacher, student_generation=4)
        plan = DistillationPlan(teacher, student_generation=3)
        row = plan.make_example("d0", "teacher reasoning here", 0.5)
        self.assertEqual(row.source, "distill")
        self.assertEqual(row.teacher_id, "parent")
        self.assertEqual(row.generation, 3)
        self.assertTrue(row.is_self_generated)  # counts against the cap
        self.assertFalse(row.is_external)

    def test_teacher_drift_detectable(self):
        teacher = TeacherSnapshot("parent", 0, "a" * 64)
        self.assertTrue(teacher.verify_unchanged("a" * 64))
        self.assertFalse(teacher.verify_unchanged("b" * 64))
        teacher.assert_unchanged("a" * 64)
        with self.assertRaises(ValueError):
            teacher.assert_unchanged("b" * 64)

    def test_softmax_temperature_flattens(self):
        sharp = softmax([2.0, 0.0], temperature=0.5)
        flat = softmax([2.0, 0.0], temperature=4.0)
        self.assertAlmostEqual(sum(sharp), 1.0)
        self.assertGreater(sharp[0], flat[0])
        self.assertGreater(flat[0], 0.5)
        with self.assertRaises(ValueError):
            softmax([1.0], temperature=0)

    def test_kl_divergence(self):
        self.assertEqual(kl_divergence([0.5, 0.5], [0.5, 0.5]), 0.0)
        self.assertGreater(kl_divergence([0.9, 0.1], [0.5, 0.5]), 0.3)
        # asymmetry: KL(p||q) != KL(q||p) in general
        self.assertNotAlmostEqual(kl_divergence([0.9, 0.1], [0.5, 0.5]),
                                  kl_divergence([0.5, 0.5], [0.9, 0.1]))
        with self.assertRaises(ValueError):
            kl_divergence([0.5, 0.6], [0.5, 0.5])  # not a distribution
        with self.assertRaises(ValueError):
            kl_divergence([0.5, 0.5], [1.0])

    def test_regression_guard(self):
        self.assertTrue(regression_guard(0.80, 0.79).ok)
        self.assertTrue(regression_guard(0.80, 0.85).ok)
        result = regression_guard(0.80, 0.70)
        self.assertFalse(result.ok)
        self.assertAlmostEqual(result.score_delta, -0.10)
        self.assertFalse(regression_guard(0.80, 0.90, kl=2.0, max_kl=0.5).ok)
        self.assertTrue(regression_guard(0.80, 0.90, kl=0.1, max_kl=0.5).ok)
        with self.assertRaises(ValueError):
            regression_guard(1.5, 0.5)


class TestCollapseMonitors(unittest.TestCase):
    def test_metrics_known_values(self):
        rows = [Example(id="a", text="one two", source="external",
                        difficulty=0.2, verified=True, provenance="t"),
                Example(id="b", text="three four", source="self",
                        difficulty=0.6)]
        m = dataset_metrics(rows)
        self.assertEqual(m["n"], 2)
        self.assertAlmostEqual(m["external_fraction"], 0.5)
        self.assertAlmostEqual(m["duplicate_rate"], 0.0)
        self.assertAlmostEqual(m["distinct1"], 1.0)
        self.assertAlmostEqual(m["entropy_bits"], 2.0)  # 4 equiprobable
        self.assertAlmostEqual(m["mean_difficulty"], 0.4)

    def test_empty_dataset_alarms(self):
        report = assess_collapse([])
        self.assertFalse(report.ok)
        self.assertEqual(report.metrics["n"], 0)

    def test_good_dataset_passes(self):
        rows, _ = good_dataset()
        report = assess_collapse(rows)
        self.assertTrue(report.ok, report.alarms)

    def test_collapsed_dataset_alarms_on_many_monitors(self):
        rows = [Example(id=f"c{i}", text="same same same", source="self",
                        difficulty=0.4) for i in range(40)]
        report = assess_collapse(rows)
        self.assertFalse(report.ok)
        joined = " ".join(report.alarms)
        for needle in ("external", "self-generated", "duplicate",
                       "entropy"):
            self.assertIn(needle, joined)

    def test_duplicate_rate_alone(self):
        rows, _ = good_dataset()
        rows = rows + [Example(id=f"dup{i}", text=rows[0].text,
                               source="external", difficulty=0.4,
                               verified=True, provenance="t")
                       for i in range(20)]
        report = assess_collapse(rows)
        self.assertFalse(report.ok)
        self.assertTrue(any("duplicate" in a for a in report.alarms))

    def test_entropy_drop_vs_reference(self):
        rows, _ = good_dataset()
        entropy = dataset_metrics(rows)["entropy_bits"]
        self.assertTrue(assess_collapse(
            rows, reference_entropy_bits=entropy).ok)
        report = assess_collapse(rows, reference_entropy_bits=entropy * 2)
        self.assertFalse(report.ok)
        self.assertTrue(any("entropy dropped" in a for a in report.alarms))

    def test_kl_and_regression_alarms(self):
        rows, _ = good_dataset()
        self.assertFalse(assess_collapse(rows, kl=9.0).ok)
        self.assertFalse(assess_collapse(
            rows, parent_score=0.9, student_score=0.5).ok)
        self.assertTrue(assess_collapse(
            rows, kl=0.1, parent_score=0.8, student_score=0.81).ok)

    def test_topic_floor(self):
        rows, _ = good_dataset()
        report = assess_collapse(rows, MonitorThresholds(min_topics=99))
        self.assertFalse(report.ok)
        self.assertTrue(any("topic" in a for a in report.alarms))


class TestAdmissionGate(unittest.TestCase):
    def test_good_dataset_admitted(self):
        rows, plan = good_dataset()
        decision = admit_dataset(rows, CORE, CONFIG, distillation=plan)
        self.assertTrue(decision.admitted, decision.reasons)
        self.assertEqual(decision.reasons, ())
        self.assertAlmostEqual(decision.mix["external"], 0.5)

    def test_self_only_rejected(self):
        rows = [self_row(i) for i in range(40)]
        decision = admit_dataset(rows, CORE, CONFIG)
        self.assertFalse(decision.admitted)
        self.assertTrue(any("external" in r for r in decision.reasons))

    def test_unverified_or_unprovenanced_external_rejected(self):
        rows, plan = good_dataset()
        rows[0] = ext(0, verified=False)
        decision = admit_dataset(rows, CORE, CONFIG, distillation=plan)
        self.assertFalse(decision.admitted)
        self.assertTrue(any("unverified" in r for r in decision.reasons))
        rows, plan = good_dataset()
        rows[0] = ext(0, provenance="")
        decision = admit_dataset(rows, CORE, CONFIG, distillation=plan)
        self.assertFalse(decision.admitted)
        self.assertTrue(any("provenance" in r for r in decision.reasons))

    def test_distill_rows_need_matching_plan(self):
        rows, plan = good_dataset()
        # no plan supplied at all
        self.assertFalse(admit_dataset(rows, CORE, CONFIG).admitted)
        # wrong teacher
        other = DistillationPlan(TeacherSnapshot("other", 0, "c" * 64), 1)
        decision = admit_dataset(rows, CORE, CONFIG, distillation=other)
        self.assertFalse(decision.admitted)
        self.assertTrue(any("teacher" in r for r in decision.reasons))

    def test_difficulty_window_and_size_and_duplicate_ids(self):
        rows, plan = good_dataset()
        hard = [Example(id=r.id, text=r.text, source=r.source,
                        difficulty=0.99, topic=r.topic, verified=r.verified,
                        provenance=r.provenance, teacher_id=r.teacher_id,
                        generation=r.generation) for r in rows]
        decision = admit_dataset(hard, CORE, CONFIG, distillation=plan)
        self.assertFalse(decision.admitted)
        self.assertTrue(any("difficulty window" in r
                            for r in decision.reasons))
        small = admit_dataset(rows[:5], CORE, CONFIG, distillation=plan)
        self.assertFalse(small.admitted)
        dup = admit_dataset(rows + [rows[0]], CORE, CONFIG, distillation=plan)
        self.assertFalse(dup.admitted)
        self.assertTrue(any("duplicate example ids" in r
                            for r in dup.reasons))

    def test_stricter_config_floor_applies_at_gate(self):
        rows, plan = good_dataset()  # 50% external
        strict = CurriculumConfig(
            min_external_fraction=0.60, max_self_generated_fraction=0.40,
            stages=(Stage("core", 0.2, 0.6, 0.65, 0.25, 0.10),))
        decision = admit_dataset(rows, strict.stage("core"), strict,
                                 distillation=plan)
        self.assertFalse(decision.admitted)

    def test_policy_can_relax_provenance_but_not_floor(self):
        rows = [ext(i, verified=False, provenance="") for i in range(40)]
        decision = admit_dataset(
            rows, CORE, CONFIG,
            policy=AdmissionPolicy(require_external_verified=False,
                                   require_external_provenance=False))
        self.assertTrue(decision.admitted, decision.reasons)


class TestCLI(unittest.TestCase):
    def test_self_test_cli(self):
        here = os.path.dirname(os.path.abspath(__file__))
        proc = subprocess.run(
            [sys.executable, os.path.join(here, "curriculum.py"),
             "--self-test"], capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("SELF-TEST OK", proc.stdout)

    def test_plan_cli(self):
        here = os.path.dirname(os.path.abspath(__file__))
        proc = subprocess.run(
            [sys.executable, os.path.join(here, "curriculum.py"),
             "--stage", "frontier", "--size", "100"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('"external": 30', proc.stdout)
        bad = subprocess.run(
            [sys.executable, os.path.join(here, "curriculum.py"),
             "--stage", "nope"], capture_output=True, text=True, timeout=60)
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
