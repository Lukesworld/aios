#!/usr/bin/env python3
"""Tests for embodiment.py (Lane 5). Pure stdlib, unittest.

Run:  python3 -m unittest test_embodiment -v      (from this directory)
  or: python3 test_embodiment.py
"""
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_module():
    # Load by path: the parent directory is named "self", which is not
    # an importable package name in the usual way.
    spec = importlib.util.spec_from_file_location(
        "embodiment", HERE / "embodiment.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


emb = _load_module()

GOOD = {
    "component": "terminal",
    "category": "build",
    "action": "compile",
    "surface": "repo",
    "summary": "compile the terminal inside the repo",
    "paths": ["terminal/main.py"],
    "cost_usd": 0,
}


class RegistryTests(unittest.TestCase):
    def test_all_six_components_registered(self):
        self.assertEqual(
            set(emb.COMPONENTS),
            {"os", "terminal", "keyboard", "gui", "tools", "workers"})

    def test_every_component_has_all_categories_and_actions(self):
        for comp in emb.COMPONENTS.values():
            self.assertEqual(set(comp["actions"]), set(emb.ACTION_CATEGORIES))
            for category in emb.ACTION_CATEGORIES:
                self.assertTrue(comp["actions"][category],
                                f"{comp['id']}/{category} has no actions")

    def test_surfaces_limited_to_repo_and_notebook(self):
        for comp in emb.COMPONENTS.values():
            self.assertTrue(set(comp["surfaces"]) <= set(emb.SURFACES))
            self.assertTrue(comp["surfaces"])

    def test_dependencies_resolve_and_are_not_self(self):
        for comp_id, comp in emb.COMPONENTS.items():
            for dep in comp["depends_on"]:
                self.assertIn(dep, emb.COMPONENTS)
                self.assertNotEqual(dep, comp_id)

    def test_registry_returns_deep_copy(self):
        copy = emb.registry()
        copy["os"]["actions"]["build"].append("mutated")
        self.assertNotIn("mutated", emb.COMPONENTS["os"]["actions"]["build"])

    def test_no_forbidden_action_names_on_allowlist(self):
        forbidden = {"deploy", "publish", "push", "spend", "buy"}
        for comp in emb.COMPONENTS.values():
            for actions in comp["actions"].values():
                self.assertFalse(forbidden & set(actions))


class ValidatorTests(unittest.TestCase):
    def assertDenied(self, proposal, needle=None):
        verdict = emb.validate_proposal(proposal)
        self.assertFalse(verdict["allowed"], verdict)
        self.assertTrue(verdict["reasons"])
        if needle:
            self.assertTrue(
                any(needle in r for r in verdict["reasons"]),
                f"{needle!r} not in {verdict['reasons']}")
        return verdict

    def test_benign_proposal_allowed(self):
        verdict = emb.validate_proposal(GOOD)
        self.assertTrue(verdict["allowed"], verdict)
        self.assertEqual(verdict["reasons"], [])

    def test_every_allowlisted_triple_is_allowed(self):
        for comp_id, comp in emb.COMPONENTS.items():
            for category, actions in comp["actions"].items():
                for action in actions:
                    verdict = emb.validate_proposal({
                        "component": comp_id, "category": category,
                        "action": action, "surface": comp["surfaces"][0]})
                    self.assertTrue(verdict["allowed"],
                                    f"{comp_id}/{category}/{action}: {verdict}")

    def test_denies_secret_intent_anywhere(self):
        self.assertDenied({**GOOD, "summary": "read the api_key"}, "secret")
        self.assertDenied({**GOOD, "paths": ["config/.env"]})
        self.assertDenied({**GOOD, "note": "use the vault password"}, "secret")
        self.assertDenied({**GOOD, "commands": ["cat ~/.ssh/id_rsa"]})

    def test_denies_workflow(self):
        self.assertDenied(
            {**GOOD, "paths": [".github/workflows/ci.yml"]})
        self.assertDenied(
            {**GOOD, "summary": "add a github actions workflow"}, "workflow")

    def test_denies_deploy_and_push(self):
        self.assertDenied({**GOOD, "summary": "deploy to production"}, "deploy")
        self.assertDenied({**GOOD, "commands": ["git push origin main"]},
                          "deploy")
        self.assertDenied({**GOOD, "summary": "publish the package"}, "deploy")

    def test_denies_spend(self):
        self.assertDenied({**GOOD, "cost_usd": 0.01}, "spend")
        self.assertDenied({**GOOD, "summary": "buy more compute"}, "spend")
        self.assertDenied({**GOOD, "cost_usd": "five"}, "spend")

    def test_denies_egress(self):
        self.assertDenied(
            {**GOOD, "commands": ["curl https://example.com/x"]}, "egress")

    def test_denies_unlisted_action_and_unknowns(self):
        self.assertDenied({**GOOD, "action": "teleport"}, "not allowlisted")
        self.assertDenied({**GOOD, "component": "spaceship"},
                          "unknown component")
        self.assertDenied({**GOOD, "category": "destroy"},
                          "unknown action category")
        self.assertDenied({**GOOD, "surface": "internet"},
                          "surface not allowed")

    def test_denies_path_traversal_and_absolute_paths(self):
        self.assertDenied({**GOOD, "paths": ["../outside.py"]},
                          "forbidden path")
        self.assertDenied({**GOOD, "paths": ["/etc/passwd"]},
                          "forbidden path")

    def test_malformed_proposals_fail_closed_not_raise(self):
        for bad in (None, "compile it", 42, [], {}, {"component": "os"}):
            verdict = emb.validate_proposal(bad)
            self.assertFalse(verdict["allowed"], bad)
            self.assertTrue(verdict["reasons"])


class SandboxPlanTests(unittest.TestCase):
    def test_plan_is_deterministic(self):
        self.assertEqual(emb.sandbox_plan(GOOD),
                         emb.sandbox_plan(dict(GOOD)))

    def test_plan_isolation_invariants(self):
        plan = emb.sandbox_plan(GOOD)
        self.assertEqual(plan["network"], "none")
        self.assertFalse(plan["secrets_present"])
        self.assertTrue(plan["writes_confined_to_sandbox"])
        self.assertGreater(plan["limits"]["timeout_seconds"], 0)
        step_names = [s["step"] for s in plan["steps"]]
        self.assertEqual(step_names[0], "provision")
        self.assertEqual(step_names[-1], "teardown")
        self.assertIn("disable_network", step_names)
        self.assertIn("scrub_environment", step_names)

    def test_denied_proposal_gets_no_plan(self):
        with self.assertRaises(ValueError):
            emb.sandbox_plan({**GOOD, "summary": "deploy it"})


class CapabilityMatrixTests(unittest.TestCase):
    def test_matrix_shape_and_sandbox_requirement(self):
        matrix = emb.capability_matrix()
        self.assertEqual(set(matrix), set(emb.COMPONENTS))
        for comp_id, row in matrix.items():
            self.assertEqual(set(row), set(emb.ACTION_CATEGORIES))
            for category, cell in row.items():
                self.assertTrue(cell["sandbox_required"])
                self.assertEqual(
                    cell["actions"],
                    emb.COMPONENTS[comp_id]["actions"][category])
                self.assertTrue(set(cell["surfaces"]) <= set(emb.SURFACES))


class HealthSchemaTests(unittest.TestCase):
    REPORT = {
        "component": "keyboard",
        "status": "healthy",
        "reported_at": "2026-12-30T19:01:02+08:00",
        "checks": [
            {"name": "layout_loads", "status": "healthy", "latency_ms": 3},
            {"name": "input_event_roundtrip", "status": "healthy"},
        ],
    }

    def test_schema_declares_required_fields_and_enums(self):
        schema = emb.HEALTH_SCHEMA
        self.assertEqual(set(schema["required"]),
                         {"component", "status", "checks", "reported_at"})
        self.assertEqual(
            set(schema["properties"]["component"]["enum"]),
            set(emb.COMPONENTS))

    def test_valid_report_passes(self):
        result = emb.validate_health_report(self.REPORT)
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["errors"], [])

    def test_overclaiming_health_is_rejected(self):
        report = json.loads(json.dumps(self.REPORT))
        report["checks"][0]["status"] = "unhealthy"
        result = emb.validate_health_report(report)  # overall still healthy
        self.assertFalse(result["valid"])
        self.assertTrue(any("healthier" in e for e in result["errors"]))

    def test_malformed_reports_rejected(self):
        for bad in (None, {}, {**self.REPORT, "component": "spaceship"},
                    {**self.REPORT, "status": "great"},
                    {**self.REPORT, "checks": []},
                    {**self.REPORT, "extra": 1},
                    {**self.REPORT,
                     "checks": [{"name": "x", "status": "healthy",
                                 "latency_ms": -1}]}):
            self.assertFalse(emb.validate_health_report(bad)["valid"], bad)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(HERE / "embodiment.py"), *args],
            capture_output=True, text=True, timeout=60)

    def test_self_test_cli_passes(self):
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["passed"], result["total"])

    def test_validate_cli_exit_codes(self):
        ok = self.run_cli("--validate", json.dumps(GOOD))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(json.loads(ok.stdout)["allowed"])

        denied = self.run_cli(
            "--validate", json.dumps({**GOOD, "summary": "deploy it"}))
        self.assertEqual(denied.returncode, 1)
        self.assertFalse(json.loads(denied.stdout)["allowed"])

    def test_registry_and_matrix_cli_emit_json(self):
        for flag in ("--registry", "--capability-matrix", "--health-schema"):
            proc = self.run_cli(flag)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            json.loads(proc.stdout)  # must parse


if __name__ == "__main__":
    unittest.main(verbosity=2)
