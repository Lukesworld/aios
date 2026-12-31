import itertools, unittest
from dynamic_cycle import decide, validate_plan, learn_bias, inputs_from_ledger

BASE = {"continuous": "on", "cache_warm": True, "colab_available": True,
        "tok_s": 3.0, "dataset_rows": 1000}

class Scenarios(unittest.TestCase):
    def test_strong_gain_hungry_long_evolution(self):
        p = decide({**BASE, "eval_gain_slope": 0.05, "dataset_rows": 100})
        self.assertEqual(p["mode"], "evolution"); self.assertGreaterEqual(p["cycle_minutes"], 45)
        self.assertEqual(p["role_mix"]["generate"], 10)
    def test_high_fallback_pulse_floor(self):
        p = decide({**BASE, "fallback_rate": 0.9})
        self.assertEqual((p["mode"], p["cycle_minutes"]), ("pulse", 5))
        self.assertEqual(p["role_mix"]["eval"], 3)
    def test_no_colab_never_evolves(self):
        p = decide({**BASE, "colab_available": False, "eval_gain_slope": 0.09})
        self.assertEqual(p["mode"], "pulse"); self.assertLessEqual(p["cycle_minutes"], 10)
    def test_brakes_hold(self):
        for inp in ({"continuous": "off"}, {**BASE, "daily_budget_remaining": 0},
                    {**BASE, "generations_remaining": 0}):
            p = decide(inp)
            self.assertEqual((p["mode"], p["allow"], p["cycle_minutes"]), ("hold", False, 0))
    def test_cold_cache_evolution_not_short(self):
        p = decide({**BASE, "cache_warm": False})
        if p["mode"] == "evolution": self.assertGreaterEqual(p["cycle_minutes"], 30)
    def test_regressing_shorter_than_gaining(self):
        lo = decide({**BASE, "eval_gain_slope": -0.05})
        hi = decide({**BASE, "eval_gain_slope": 0.05})
        self.assertLess(lo["cycle_minutes"], hi["cycle_minutes"])
    def test_failure_streak_pulse(self):
        self.assertEqual(decide({**BASE, "failure_streak": 3})["mode"], "pulse")
    def test_last_budget_cycle_full_hour(self):
        p = decide({**BASE, "eval_gain_slope": 0.05, "dataset_rows": 100,
                    "daily_budget_remaining": 1})
        self.assertEqual(p["cycle_minutes"], 60)
    def test_rows_scale_with_tok_s_and_minutes(self):
        slow = decide({**BASE, "tok_s": 0.1}); fast = decide({**BASE, "tok_s": 9.0})
        self.assertLess(slow["rows_per_shard"], fast["rows_per_shard"])
        self.assertLessEqual(fast["rows_per_shard"], 6)
    def test_proposal_adopted_inside_bounds(self):
        # Proposal may tune within controller mode +-10min (H2 fix),
        # never override mode or jump the timeframe.
        base = decide(BASE)
        p = decide(BASE, proposal={"mode": base["mode"],
                   "cycle_minutes": base["cycle_minutes"] - 5, "rows_per_shard": 1})
        self.assertEqual(p["proposal"], "adopted")
        self.assertEqual(p["cycle_minutes"], base["cycle_minutes"] - 5)
        self.assertEqual(p["rows_per_shard"], 1)  # adopted, not discarded (M7)
    def test_proposal_cannot_override_controller(self):
        p = decide({**BASE, "failure_streak": 9, "eval_gain_slope": -1,
                    "fallback_rate": 0.49},
                   proposal={"mode": "evolution", "cycle_minutes": 60})
        self.assertEqual(p["mode"], "pulse")
        self.assertTrue(p["proposal"].startswith("rejected"))
    def test_hold_proposal_rejected(self):
        p = decide(BASE, proposal={"mode": "hold", "cycle_minutes": 0})
        self.assertNotEqual(p["mode"], "hold"); self.assertTrue(p["allow"])
        self.assertGreaterEqual(p["assemble_min"], 0)
    def test_invalid_inputs_fail_closed(self):
        for inp in ({**BASE, "fallback_rat": 0.9},
                    {**BASE, "eval_gain_slope": float("nan")},
                    {**BASE, "fallback_rate": float("nan")},
                    {**BASE, "colab_available": "false"},
                    {**BASE, "tok_s": 0}, {**BASE, "daily_budget_remaining": 0.5}):
            p = decide(inp)
            self.assertEqual((p["mode"], p["allow"]), ("hold", False), inp)
    def test_validator_enforces_brakes(self):
        p = decide(BASE); p["inputs"] = {**p["inputs"], "continuous": "off"}
        self.assertTrue(validate_plan(p))
        p = decide(BASE); del p["inputs"]
        self.assertTrue(validate_plan(p))
    def test_proposal_rejected_outside_bounds(self):
        for prop in ({"mode": "evolution", "cycle_minutes": 500},
                     {"mode": "evolution", "cycle_minutes": 5},
                     {"mode": "pulse", "cycle_minutes": 60},
                     {"mode": "evolution", "cycle_minutes": 60, "rows_per_shard": 999}):
            p = decide(BASE, proposal=prop)
            self.assertTrue(p["proposal"].startswith("rejected"), prop)
            self.assertEqual(validate_plan(p), [])
    def test_grid_always_valid(self):
        for slope, fb, warm, colab in itertools.product(
                (-0.1, 0, 0.1), (0, 0.3, 0.9), (True, False), (True, False)):
            p = decide({**BASE, "eval_gain_slope": slope, "fallback_rate": fb,
                        "cache_warm": warm, "colab_available": colab})
            self.assertEqual(validate_plan(p), [], p)
            self.assertEqual(sum(p["role_mix"].values()), 20)
            self.assertTrue(5 <= p["cycle_minutes"] <= 60)
    def test_deterministic(self):
        self.assertEqual(decide(BASE), decide(BASE))
    def test_learning_bias_bounded_and_moves(self):
        good = [{"decision": {"mode": "evolution", "cycle_minutes": 60},
                 "outcome": {"eval_gain": 0.1, "accepted_per_runner_hour": 50,
                             "fallback_rate": 0}}] * 3
        bad = [{"decision": {"mode": "evolution", "cycle_minutes": 60},
                "outcome": {"eval_gain": -0.1, "accepted_per_runner_hour": 0,
                            "fallback_rate": 0.9}}] * 3
        self.assertGreater(learn_bias(good)["evolution"], 1.0)
        self.assertLess(learn_bias(bad)["evolution"], 1.0)
        self.assertEqual(learn_bias([]), {"pulse": 1.0, "evolution": 1.0})
        p = decide({**BASE, "eval_gain_slope": 0.03}, history=bad)
        q = decide({**BASE, "eval_gain_slope": 0.03}, history=good)
        self.assertLessEqual(p["cycle_minutes"], q["cycle_minutes"])
    def test_wrong_topology(self):
        p = decide(BASE)
        p["role_mix"].update(generate=12, curate=3, eval=2)
        self.assertTrue(validate_plan(p))
        q = decide(BASE, proposal={"role_mix": p["role_mix"]})
        self.assertTrue(q["proposal"].startswith("rejected"))
        self.assertEqual(q["role_mix"], decide(BASE)["role_mix"])

    def test_workload_guards(self):
        self.assertLessEqual(decide(BASE)["rows_per_shard"], 6)
        self.assertLessEqual(decide({**BASE,"failure_streak":1})["rows_per_shard"], 2)
        self.assertTrue(decide(BASE, proposal={"rows_per_shard":200})["proposal"].startswith("rejected"))
        entries=[{"generation":0,"eval":{"verdict":"RESERVED"}},
                 {"generation":1,"eval":{"verdict":"RESERVED"}}]
        self.assertEqual(inputs_from_ledger(entries,current_generation=1)["failure_streak"],1)
        entries.append({"generation":0,"eval":{"verdict":"CYCLE"}})
        self.assertEqual(inputs_from_ledger(entries,current_generation=1)["failure_streak"],0)
    def test_inputs_from_ledger(self):
        entries = [{"eval": {"verdict": "CYCLE", "child": 0.5,
                             "controller_outcome": {"fallback_rate": 0.1, "dataset_rows": 700}}},
                   {"eval": {"verdict": "CYCLE", "child": 0.7,
                             "controller_outcome": {"fallback_rate": 0.2, "dataset_rows": 900}}}]
        inp = inputs_from_ledger(entries)
        self.assertAlmostEqual(inp["eval_gain_slope"], 0.2)
        self.assertEqual(inp["dataset_rows"], 900)

if __name__ == "__main__":
    unittest.main()
