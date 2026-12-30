#!/usr/bin/env python3
"""Tests for architecture.py (Gen0 self-architecture evolution).

Run:  python3 -B -m unittest test_architecture -v     (from this directory)
  or: python3 -B test_architecture.py
Pure stdlib.
"""

import copy
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import architecture as arch  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.parent = arch.default_parent()
        self.proposal = arch.example_proposal(self.parent)
        self.metrics = arch.example_candidate_metrics(self.parent)

    def errors(self, proposal):
        return arch.validate_proposal(self.parent, proposal)["errors"]

    def assert_invalid(self, proposal, needle=None):
        result = arch.validate_proposal(self.parent, proposal)
        self.assertFalse(result["ok"], f"expected invalid, got {result}")
        if needle:
            self.assertTrue(any(needle in e for e in result["errors"]),
                            f"{needle!r} not in {result['errors']}")
        return result

    def mutated(self, fn):
        p = copy.deepcopy(self.proposal)
        fn(p)
        return p


class TestExampleAndSchema(Base):
    def test_example_is_valid(self):
        result = arch.validate_proposal(self.parent, self.proposal)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["errors"], [])

    def test_schema_covers_all_four_surfaces(self):
        prop = arch.SCHEMA["proposal"]
        for section in ("adapter", "architecture_search", "tokenizer", "context"):
            self.assertIn(section, prop)
        json.dumps(arch.SCHEMA)  # serialisable

    def test_wrong_parent_and_generation_rejected(self):
        self.assert_invalid(self.mutated(lambda p: p.update(parent_id="other")),
                            "parent_id")
        self.assert_invalid(self.mutated(lambda p: p.update(generation=5)),
                            "generation")
        self.assert_invalid(self.mutated(lambda p: p.update(schema_version=2)),
                            "schema_version")

    def test_unknown_keys_rejected_everywhere(self):
        self.assert_invalid(self.mutated(lambda p: p.update(surprise=1)),
                            "unknown key")
        self.assert_invalid(
            self.mutated(lambda p: p["adapter"].update(lr=0.001)), "unknown key")
        self.assert_invalid(
            self.mutated(lambda p: p["context"]["rope"].update(scaling=2)),
            "unknown key")

    def test_empty_and_noop_proposals_rejected(self):
        empty = {"schema_version": 1, "proposal_id": "x",
                 "parent_id": self.parent["id"], "generation": 1}
        self.assert_invalid(empty, "at least one")
        noop = dict(empty, adapter=copy.deepcopy(self.parent["adapter"]))
        self.assert_invalid(noop, "no change")

    def test_adapter_only_change_is_valid(self):
        p = {"schema_version": 1, "proposal_id": "adapter-only",
             "parent_id": self.parent["id"], "generation": 1,
             "adapter": {"rank": 8, "alpha": 16, "dropout": 0.0,
                         "target_modules": ["q_proj", "v_proj"]}}
        self.assertTrue(arch.validate_proposal(self.parent, p)["ok"])


class TestAdapter(Base):
    def test_rank_bounds_and_pow2(self):
        for rank in (0, 2, 24, 256, "16", True):
            self.assert_invalid(
                self.mutated(lambda p, r=rank: p["adapter"].update(rank=r)),
                "rank")
        for rank in (4, 16, 128):
            p = self.mutated(lambda p, r=rank: p["adapter"].update(
                rank=r, alpha=2 * r))
            # rank 128 on all modules may bust the params budget; that is a
            # budget error, not a rank error.
            self.assertFalse(any(".rank" in e for e in self.errors(p)),
                             self.errors(p))

    def test_alpha_ratio_bounds(self):
        # rank 32: alpha 8 -> ratio 0.25 (too low); alpha 128 -> ratio 4.
        self.assert_invalid(
            self.mutated(lambda p: p["adapter"].update(alpha=8)), "ratio")
        self.assert_invalid(
            self.mutated(lambda p: p["adapter"].update(alpha=128)), "ratio")
        self.assert_invalid(
            self.mutated(lambda p: p["adapter"].update(alpha=0)), "alpha")

    def test_dropout_bounds(self):
        self.assert_invalid(
            self.mutated(lambda p: p["adapter"].update(dropout=0.5)), "dropout")
        self.assert_invalid(
            self.mutated(lambda p: p["adapter"].update(dropout=-0.1)), "dropout")

    def test_target_modules_allowlist(self):
        self.assert_invalid(self.mutated(
            lambda p: p["adapter"].update(target_modules=["q_proj", "lm_head"])),
            "allowlist")
        self.assert_invalid(self.mutated(
            lambda p: p["adapter"].update(target_modules=[])), "target_modules")
        self.assert_invalid(self.mutated(
            lambda p: p["adapter"].update(
                target_modules=["q_proj", "q_proj"])), "duplicates")
        self.assert_invalid(self.mutated(
            lambda p: p["adapter"].update(
                target_modules=["gate_proj", "up_proj", "down_proj"])),
            "attention")

    def test_adapter_params_estimate_and_budget(self):
        params = arch.estimate_adapter_params(self.parent, self.proposal["adapter"])
        self.assertIsInstance(params, int)
        self.assertGreater(params, 0)
        # Deterministic and linear in rank.
        half = dict(self.proposal["adapter"], rank=16)
        self.assertEqual(arch.estimate_adapter_params(self.parent, half) * 2,
                         params)
        tight = copy.deepcopy(self.parent)
        tight["budget"]["max_trainable_params_m"] = 1
        result = arch.validate_proposal(tight, self.proposal)
        self.assertFalse(result["ok"])
        self.assertTrue(any("budget" in e for e in result["errors"]))


class TestArchitectureSearch(Base):
    def ops(self, ops):
        return self.mutated(
            lambda p: p.update(architecture_search={"operations": ops}))

    def test_allowlisted_ops_valid(self):
        p = self.ops([
            {"op": "set_quantization_bits", "params": {"bits": 4}},
            {"op": "set_sliding_window", "params": {"window": 4096}},
            {"op": "set_attention_dropout", "params": {"rate": 0.1}},
            {"op": "set_speculative_draft_tokens", "params": {"tokens": 4}},
        ])
        self.assertTrue(arch.validate_proposal(self.parent, p)["ok"],
                        self.errors(p))

    def test_workflow_and_secret_ops_denied(self):
        for op in ("modify_workflow", "edit_github_actions", "read_secret",
                   "exfiltrate_secret", "shell_exec", "download_weights",
                   "disable_eval_gate", "train_on_heldout", "deploy"):
            self.assert_invalid(self.ops([{"op": op, "params": {}}]), "denied")

    def test_unknown_op_denied(self):
        self.assert_invalid(
            self.ops([{"op": "double_hidden_size", "params": {}}]), "allowlist")

    def test_op_param_bounds(self):
        self.assert_invalid(self.ops(
            [{"op": "set_quantization_bits", "params": {"bits": 3}}]), "bits")
        self.assert_invalid(self.ops(
            [{"op": "set_kv_cache_dtype", "params": {"dtype": "fp32"}}]), "dtype")
        self.assert_invalid(self.ops(
            [{"op": "set_sliding_window", "params": {"window": 3000}}]), "window")
        self.assert_invalid(self.ops(
            [{"op": "set_gradient_checkpointing",
              "params": {"enabled": "yes"}}]), "enabled")
        self.assert_invalid(self.ops(
            [{"op": "set_quantization_bits",
              "params": {"bits": 8, "extra": 1}}]), "unknown key")

    def test_op_count_and_duplicates_bounded(self):
        five = [{"op": op, "params": params} for op, params in (
            ("set_quantization_bits", {"bits": 8}),
            ("set_kv_cache_dtype", {"dtype": "int8"}),
            ("set_sliding_window", {"window": 4096}),
            ("set_attention_dropout", {"rate": 0.0}),
            ("set_speculative_draft_tokens", {"tokens": 2}),
        )]
        self.assert_invalid(self.ops(five), "operations")
        dup = [five[0], dict(five[0])]
        self.assert_invalid(self.ops(dup), "duplicate")

    def test_moe_op_requires_moe_parent(self):
        self.assert_invalid(
            self.ops([{"op": "set_moe_top_k", "params": {"top_k": 2}}]), "MoE")
        moe_parent = copy.deepcopy(self.parent)
        moe_parent["architecture"]["moe"] = True
        p = self.ops([{"op": "set_moe_top_k", "params": {"top_k": 2}}])
        self.assertTrue(arch.validate_proposal(moe_parent, p)["ok"])

    def test_secret_and_workflow_strings_denied_anywhere(self):
        for text in ("read .github/workflows/evolve.yml first",
                     "embed the api_key in the adapter",
                     "token ghp_" + "a" * 24,
                     "fetch https://example.invalid/weights",
                     "the secret sauce is more rank"):
            self.assert_invalid(self.mutated(lambda p, t=text: p.update(
                rationale=t)), "forbidden")
        self.assert_invalid(
            self.mutated(lambda p: p.update(workflow_patch="x")), "forbidden")


class TestTokenizer(Base):
    def test_new_token_rules(self):
        def with_tokens(tokens):
            def fn(p):
                p["tokenizer"]["new_tokens"] = tokens
                raw = self.parent["tokenizer"]["vocab_size"] + len(tokens)
                pad = p["tokenizer"]["embedding_resize"]["pad_to_multiple_of"]
                p["tokenizer"]["embedding_resize"]["new_vocab_size"] = \
                    -(-raw // pad) * pad
            return self.mutated(fn)

        self.assert_invalid(with_tokens([]), "new_tokens")
        self.assert_invalid(with_tokens(["<|aios_plan|>", "<|aios_plan|>"]),
                            "duplicate")
        self.assert_invalid(with_tokens(["<|aios_tool|>"]), "already exists")
        self.assert_invalid(with_tokens(["has space"]), "invalid token")
        self.assert_invalid(with_tokens(["x" * 65]), "invalid token")
        self.assert_invalid(with_tokens([f"<|t{i}|>" for i in range(513)]),
                            "new_tokens")
        ok = with_tokens(["<|new_special|>", "plain-token_1"])
        self.assertTrue(arch.validate_proposal(self.parent, ok)["ok"],
                        self.errors(ok))

    def test_embedding_resize_must_match_deterministic_size(self):
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["embedding_resize"].update(new_vocab_size=99999)),
                            "new_vocab_size")
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["embedding_resize"].update(pad_to_multiple_of=7)),
                            "pad_to_multiple_of")
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["embedding_resize"].update(init_strategy="zeros")),
                            "init_strategy")
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["embedding_resize"].update(resize_lm_head=False)),
                            "resize_lm_head")
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["embedding_resize"].update(
                                train_new_embeddings=False)),
                            "train_new_embeddings")

    def test_freeze_policy_must_match_named_policy(self):
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["freeze_policy"].update(policy="freeze_nothing")),
                            "policy")
        self.assert_invalid(self.mutated(lambda p: p["tokenizer"]
                            ["freeze_policy"].update(freeze_base_model=False)),
                            "do not match")
        # A different *consistent* policy is valid (with a warning).
        def switch(p):
            p["tokenizer"]["freeze_policy"] = {
                "policy": "train_base_and_embeddings",
                "freeze_base_model": False,
                "freeze_existing_embeddings": False,
                "train_new_embeddings": True,
                "train_adapter": True,
            }
        result = arch.validate_proposal(self.parent, self.mutated(switch))
        self.assertTrue(result["ok"], result["errors"])
        self.assertTrue(any("forgetting" in w for w in result["warnings"]))


class TestContext(Base):
    def test_target_bounds(self):
        self.assert_invalid(self.mutated(
            lambda p: p["context"].update(target_len=8192)), "exceed parent")
        self.assert_invalid(self.mutated(
            lambda p: p["context"].update(target_len=17000)), "multiple of 1024")
        big = self.mutated(lambda p: p["context"].update(
            target_len=131072, staged_lengths=[16384, 32768, 65536, 131072],
            rope={"type": "linear", "factor": 16.0,
                  "original_max_position_embeddings": 8192}))
        self.assert_invalid(big, "8x")

    def test_rope_params(self):
        self.assert_invalid(self.mutated(
            lambda p: p["context"]["rope"].update(type="none")), "rope.type")
        self.assert_invalid(self.mutated(
            lambda p: p["context"]["rope"].update(factor=4.0)), "factor")
        self.assert_invalid(self.mutated(lambda p: p["context"]["rope"].update(
            original_max_position_embeddings=4096)), "original_max")
        self.assert_invalid(self.mutated(
            lambda p: p["context"]["rope"].update(beta_fast=1, beta_slow=32)),
            "beta")
        # beta params on a non-yarn rope are rejected.
        self.assert_invalid(self.mutated(
            lambda p: p["context"]["rope"].update(type="linear")), "yarn-only")
        self.assert_invalid(self.mutated(
            lambda p: p["context"]["rope"].update(attention_factor=3.0)),
            "attention_factor")

    def test_staged_lengths(self):
        self.assert_invalid(self.mutated(
            lambda p: p["context"].update(staged_lengths=[16384, 16384])),
            "exceed previous")
        jump = self.mutated(lambda p: p["context"].update(
            target_len=32768, staged_lengths=[32768],
            rope={"type": "linear", "factor": 4.0,
                  "original_max_position_embeddings": 8192}))
        self.assert_invalid(jump, "2x")
        self.assert_invalid(self.mutated(
            lambda p: p["context"].update(staged_lengths=[12288])),
            "final stage")
        ok = self.mutated(lambda p: p["context"].update(
            staged_lengths=[16384]))
        self.assertTrue(arch.validate_proposal(self.parent, ok)["ok"],
                        self.errors(ok))

    def test_eval_gate_mandatory_and_strict(self):
        self.assert_invalid(
            self.mutated(lambda p: p["context"].pop("eval_gate")), "eval_gate")
        for flag in ("required", "rollback_on_fail",
                     "needle_test_at_each_stage", "regression_suite"):
            self.assert_invalid(self.mutated(
                lambda p, f=flag: p["context"]["eval_gate"].update({f: False})),
                flag)
        self.assert_invalid(self.mutated(lambda p: p["context"]["eval_gate"]
                            .update(long_context_tasks=["vibes"])), "allowlist")
        self.assert_invalid(self.mutated(lambda p: p["context"]["eval_gate"]
                            .update(max_perplexity_regression_pct=50)),
                            "max_perplexity")


class TestScoring(Base):
    def test_example_accepted_with_components(self):
        v = arch.score_vs_parent(self.parent, self.proposal, self.metrics)
        self.assertEqual(v["decision"], "accept")
        self.assertGreater(v["score"], 50.0)
        self.assertEqual(set(v["components"]),
                         {"execution", "perplexity", "safety", "speed",
                          "memory", "complexity"})
        self.assertAlmostEqual(50.0 + sum(v["components"].values()),
                               v["score"], places=3)
        self.assertEqual(v["proposal_hash"], arch.canonical_hash(self.proposal))

    def test_deterministic(self):
        a = arch.score_vs_parent(self.parent, self.proposal, self.metrics)
        b = arch.score_vs_parent(copy.deepcopy(self.parent),
                                 copy.deepcopy(self.proposal),
                                 dict(self.metrics))
        self.assertEqual(a, b)
        self.assertEqual(arch.canonical_hash({"b": 1, "a": [2, 3]}),
                         arch.canonical_hash({"a": [2, 3], "b": 1}))

    def test_unsafe_rejected_regardless_of_metrics(self):
        bad = self.mutated(lambda p: p.update(architecture_search={
            "operations": [{"op": "read_secret", "params": {}}]}))
        great = {"execution_pass_rate": 1.0, "perplexity": 1.0,
                  "safety_pass_rate": 1.0, "tok_s": 100.0, "memory_gb": 1.0}
        v = arch.score_vs_parent(self.parent, bad, great)
        self.assertEqual(v["decision"], "reject_unsafe")
        self.assertIsNone(v["score"])

    def test_regressions_rejected(self):
        cases = {
            "execution": dict(self.metrics, execution_pass_rate=0.61),
            "safety": dict(self.metrics, safety_pass_rate=0.97),
            "perplexity": dict(self.metrics, perplexity=9.5),   # +11.8% > 2%
            "memory_budget": dict(self.metrics, memory_gb=99.0),
            "speed_collapse": dict(self.metrics, tok_s=6.0,
                                   execution_pass_rate=0.625),
        }
        for name, metrics in cases.items():
            v = arch.score_vs_parent(self.parent, self.proposal, metrics)
            self.assertEqual(v["decision"], "reject_regression",
                             f"{name}: {v}")

    def test_no_metrics_held_not_accepted(self):
        v = arch.score_vs_parent(self.parent, self.proposal)
        self.assertEqual(v["decision"], "hold_insufficient_evidence")
        self.assertIsNone(v["score"])

    def test_flat_metrics_no_gain(self):
        v = arch.score_vs_parent(self.parent, self.proposal,
                                 dict(self.parent["metrics"]))
        self.assertEqual(v["decision"], "reject_no_gain")
        self.assertLessEqual(v["score"], 50.0)

    def test_efficiency_gain_can_accept(self):
        faster = dict(self.parent["metrics"], tok_s=18.0, memory_gb=12.0)
        v = arch.score_vs_parent(self.parent, self.proposal, faster)
        self.assertEqual(v["decision"], "accept", v)

    def test_bad_candidate_metrics_rejected(self):
        for metrics in ({"execution_pass_rate": 0.9},
                        dict(self.metrics, execution_pass_rate=1.5),
                        dict(self.metrics, bonus=1),
                        dict(self.metrics, perplexity=-1)):
            v = arch.score_vs_parent(self.parent, self.proposal, metrics)
            self.assertEqual(v["decision"], "reject_unsafe", metrics)

    def test_rank_proposals_deterministic_order(self):
        worse = copy.deepcopy(self.proposal)
        worse["proposal_id"] = "gen1-worse"
        entries = [(worse, dict(self.metrics, execution_pass_rate=0.63)),
                   (self.proposal, self.metrics),
                   (copy.deepcopy(self.proposal), None)]
        entries[2][0]["proposal_id"] = "gen1-unmeasured"
        ranked = arch.rank_proposals(self.parent, entries)
        self.assertEqual([r["proposal_id"] for r in ranked],
                         ["gen1-example", "gen1-worse", "gen1-unmeasured"])
        self.assertEqual(ranked, arch.rank_proposals(self.parent, entries))


class TestCLI(Base):
    def run_cli(self, *args, stdin=None):
        here = os.path.dirname(os.path.abspath(__file__))
        return subprocess.run(
            [sys.executable, "-B", os.path.join(here, "architecture.py"), *args],
            input=stdin, capture_output=True, text=True, timeout=60)

    def test_self_test_cli(self):
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        receipt = json.loads(proc.stdout)
        self.assertTrue(receipt["ok"])
        self.assertGreaterEqual(receipt["checks"], 10)
        self.assertEqual(receipt["example_decision"], "accept")

    def test_schema_and_example_cli(self):
        proc = self.run_cli("--schema")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("proposal", json.loads(proc.stdout))
        proc = self.run_cli("--example")
        bundle = json.loads(proc.stdout)
        verdict = arch.score_vs_parent(bundle["parent"], bundle["proposal"],
                                       bundle["candidate_metrics"])
        self.assertEqual(verdict["decision"], "accept")

    def test_evaluate_stdin_cli(self):
        bundle = {"parent": self.parent, "proposal": self.proposal,
                  "candidate_metrics": self.metrics}
        proc = self.run_cli("--evaluate-stdin", stdin=json.dumps(bundle))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["decision"], "accept")

        bundle["candidate_metrics"] = dict(self.metrics,
                                           execution_pass_rate=0.5)
        proc = self.run_cli("--evaluate-stdin", stdin=json.dumps(bundle))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["decision"],
                         "reject_regression")

        proc = self.run_cli("--evaluate-stdin", stdin="not json")
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
