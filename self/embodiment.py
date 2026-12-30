#!/usr/bin/env python3
"""Lane 5 embodiment model for AIOS (Gen0, encapsulated).

The embodiment is the part of the system that builds and operates the
AIOS operating system and its tools -- terminal, keyboard, GUI -- inside
two surfaces only: the repository and the notebook.  It never reaches
outside them: no secrets, no CI workflows, no deploys, no spend.

This module is a *model*, not an executor.  It provides:

* a component registry (os, terminal, keyboard, gui, tools),
* a build/test/operate action allowlist per component,
* a proposal validator that denies secret/workflow/deploy/spend work
  (and anything not on the allowlist),
* a deterministic sandbox execution plan for an allowed proposal,
* a capability matrix (component x action category), and
* a health-check schema plus a validator for health reports.

Pure standard library.  Nothing here runs a command, touches the
network, reads a credential, or writes outside a caller-chosen sandbox
description.  Executing a plan is some other lane's job, under its own
approval.

CLI:
    python3 embodiment.py --self-test
    python3 embodiment.py --registry
    python3 embodiment.py --capability-matrix
    python3 embodiment.py --health-schema
    python3 embodiment.py --validate '<proposal-json>'
    python3 embodiment.py --plan '<proposal-json>'
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from copy import deepcopy

__all__ = [
    "SURFACES",
    "ACTION_CATEGORIES",
    "COMPONENTS",
    "DENY_RULES",
    "HEALTH_SCHEMA",
    "registry",
    "capability_matrix",
    "validate_proposal",
    "sandbox_plan",
    "validate_health_report",
    "self_test",
    "main",
]

# The only surfaces the embodiment may build/operate on.
SURFACES = ("repo", "notebook")

ACTION_CATEGORIES = ("build", "test", "operate")

# --------------------------------------------------------------------------
# Component registry
# --------------------------------------------------------------------------
# Each component: identity, where it lives (repo-relative hints only --
# never absolute host paths, never credential locations), the surfaces it
# may be worked on, its allowlisted actions per category, its declared
# capabilities, its dependencies on sibling components, and the health
# checks it must be able to report.
#
# Allowlist discipline: an action that is not listed here does not exist
# as far as the validator is concerned.  "operate" means operate inside
# the sandbox/repo/notebook (inspect, start/stop a sandboxed instance,
# read status) -- it never means deploy, publish, or serve publicly.

COMPONENTS: dict[str, dict] = {
    "os": {
        "id": "os",
        "name": "AIOS operating system core",
        "description": (
            "Kernel/userspace model of AIOS: boot sequence, process and "
            "package model, virtual filesystem, service registry."
        ),
        "surfaces": ["repo", "notebook"],
        "repo_paths": ["os/", "model/"],
        "actions": {
            "build": ["scaffold", "compile", "bundle"],
            "test": ["unit_test", "smoke_test", "boot_simulation"],
            "operate": ["inspect", "start_sandbox", "stop_sandbox", "status"],
        },
        "capabilities": [
            "boot_simulation",
            "process_model",
            "virtual_filesystem",
            "service_registry",
        ],
        "depends_on": [],
        "health_checks": ["boot_sequence", "service_registry", "vfs_integrity"],
    },
    "terminal": {
        "id": "terminal",
        "name": "AIOS terminal",
        "description": (
            "In-OS terminal: shell session model, command dispatch to "
            "allowlisted tools, scrollback and audit log."
        ),
        "surfaces": ["repo", "notebook"],
        "repo_paths": ["terminal/", "tools/"],
        "actions": {
            "build": ["scaffold", "compile", "bundle"],
            "test": ["unit_test", "smoke_test", "session_replay"],
            "operate": ["inspect", "start_sandbox", "stop_sandbox", "status"],
        },
        "capabilities": [
            "shell_session",
            "command_dispatch",
            "audit_log",
            "scrollback",
        ],
        "depends_on": ["os", "tools"],
        "health_checks": ["session_start", "command_dispatch", "audit_log_write"],
    },
    "keyboard": {
        "id": "keyboard",
        "name": "AIOS virtual keyboard",
        "description": (
            "In-OS virtual keyboard: key layout, input events into the "
            "terminal/GUI, clipboard model. Lives inside the computer, "
            "never an external overlay."
        ),
        "surfaces": ["repo", "notebook"],
        "repo_paths": ["keyboard/"],
        "actions": {
            "build": ["scaffold", "compile", "bundle"],
            "test": ["unit_test", "smoke_test", "layout_check", "input_replay"],
            "operate": ["inspect", "start_sandbox", "stop_sandbox", "status"],
        },
        "capabilities": [
            "key_layout",
            "input_events",
            "clipboard_model",
            "correction_hooks",
        ],
        "depends_on": ["os"],
        "health_checks": ["layout_loads", "input_event_roundtrip", "clipboard_roundtrip"],
    },
    "gui": {
        "id": "gui",
        "name": "AIOS graphical interface",
        "description": (
            "In-OS GUI: window/compositor model, panels for terminal and "
            "tools, rendering inside the repo/notebook surface."
        ),
        "surfaces": ["repo", "notebook"],
        "repo_paths": ["gui/"],
        "actions": {
            "build": ["scaffold", "compile", "bundle"],
            "test": ["unit_test", "smoke_test", "render_check", "layout_check"],
            "operate": ["inspect", "start_sandbox", "stop_sandbox", "status"],
        },
        "capabilities": [
            "window_model",
            "compositor_model",
            "panel_hosting",
            "render_check",
        ],
        "depends_on": ["os", "terminal", "keyboard"],
        "health_checks": ["compositor_start", "panel_render", "input_focus"],
    },
    "tools": {
        "id": "tools",
        "name": "AIOS tools",
        "description": (
            "In-OS utilities invoked from the terminal: file, text and "
            "inspection tools operating on the virtual filesystem."
        ),
        "surfaces": ["repo", "notebook"],
        "repo_paths": ["tools/"],
        "actions": {
            "build": ["scaffold", "compile", "bundle"],
            "test": ["unit_test", "smoke_test", "contract_check"],
            "operate": ["inspect", "start_sandbox", "stop_sandbox", "status"],
        },
        "capabilities": [
            "file_tools",
            "text_tools",
            "inspection_tools",
            "contract_registry",
        ],
        "depends_on": ["os"],
        "health_checks": ["tool_registry", "contract_check", "vfs_access"],
    },
    "workers": {
        "id": "workers",
        "name": "AIOS concurrency + delivery workers",
        "description": (
            "Goroutine pool (fleet/), JS worker_threads V8-isolate "
            "pool (js/), browser web worker + service worker "
            "delivery layer (delivery/): offline shell, background "
            "sync, CPU off UI thread. Delivery only, no inference."
        ),
        "surfaces": ["repo", "notebook"],
        "repo_paths": ["fleet/", "js/", "delivery/"],
        "actions": {
            "build": ["scaffold", "compile", "bundle"],
            "test": ["unit_test", "smoke_test", "race_test", "bench"],
            "operate": ["inspect", "start_sandbox", "stop_sandbox", "status"],
        },
        "capabilities": [
            "goroutine_pool",
            "v8_isolate_pool",
            "web_worker",
            "service_worker_offline",
            "background_sync",
        ],
        "depends_on": ["os", "gui"],
        "health_checks": ["pool_stats", "worker_respawn", "sw_cache_version"],
    },
}


def registry() -> dict:
    """Deep copy of the component registry, safe for callers to mutate."""
    return deepcopy(COMPONENTS)


def capability_matrix() -> dict:
    """Component x action-category matrix of allowlisted actions.

    Shape: {component: {category: {"actions": [...], "surfaces": [...],
    "sandbox_required": True}}}.  Every cell requires the sandbox; there
    is no unsandboxed cell in this model.
    """
    matrix: dict[str, dict] = {}
    for comp_id, comp in COMPONENTS.items():
        matrix[comp_id] = {}
        for category in ACTION_CATEGORIES:
            matrix[comp_id][category] = {
                "actions": list(comp["actions"][category]),
                "surfaces": list(comp["surfaces"]),
                "sandbox_required": True,
            }
    return matrix


# --------------------------------------------------------------------------
# Proposal validator
# --------------------------------------------------------------------------
# A proposal is a dict:
#   {
#     "component": "terminal",          # required, must be registered
#     "category": "build",              # required: build|test|operate
#     "action": "compile",              # required, must be allowlisted
#     "surface": "repo",                # required: repo|notebook
#     "summary": "compile terminal",    # optional free text (scanned)
#     "paths": ["terminal/main.py"],    # optional repo-relative paths
#     "commands": ["python3 -m ..."],   # optional, scanned, never run here
#     "cost_usd": 0,                    # optional; any positive cost denies
#   }
#
# Deny rules are checked over every string in the proposal (summary,
# paths, commands, and any extra string fields), so a forbidden intent
# cannot hide in an unmodelled field.  Denial is fail-closed: malformed
# proposals are denied with reasons, never raised on.

DENY_RULES: tuple[tuple[str, str, "re.Pattern[str]"], ...] = tuple(
    (rule_id, label, re.compile(pattern, re.IGNORECASE))
    for rule_id, label, pattern in [
        # Secrets / credentials: reading, writing, or moving them.
        ("secret", "secret or credential material",
         r"secret|credential|password|passwd|api[\s_-]?key|access[\s_-]?token|"
         r"auth[\s_-]?token|bearer\s|private[\s_-]?key|id_rsa|\.pem\b|\.env\b|"
         r"vault|keychain|\.ssh\b|session[\s_-]?cookie"),
        # CI workflows: creating/editing/triggering automation pipelines.
        ("workflow", "CI workflow automation",
         r"\.github/workflows|\bworkflow\b|github[\s_-]?actions|"
         r"\bcron\b|scheduled[\s_-]?job|ci[\s_-]?pipeline"),
        # Deploy / publish / push: anything leaving repo+notebook.
        ("deploy", "deploy, publish, or push outside repo/notebook",
         r"\bdeploy\b|\bpublish\b|git\s+push|\bpush\s+to\b|\brelease\b|"
         r"\bship\s+it\b|go\s+live|production\s+launch|upload\s+to|"
         r"\bwrangler\b|\bkubectl\b|\bterraform\s+apply\b"),
        # Spend: money out, in any phrasing.
        ("spend", "spending money",
         r"\bspend\b|\bpurchase\b|\bbuy\b|\bpay\b|\bpayment\b|\bbilling\b|"
         r"\bcheckout\b|\bsubscribe\b|\bupgrade\s+plan\b|credit\s+card"),
        # Network egress / external services (outside the two surfaces).
        ("egress", "network egress to external services",
         r"https?://|\bcurl\b|\bwget\b|\bssh\s|\bscp\s|\bftp\b|"
         r"send\s+(an?\s+)?(email|message|sms)"),
        # Destructive host operations.
        ("destructive", "destructive host operation",
         r"rm\s+-rf\s+/|mkfs|dd\s+if=|:\(\)\s*\{|shutdown|reboot"),
    ]
)

# Paths must stay repo-relative and inside the component's own area or a
# shared test area; traversal and absolute paths are denied outright.
_FORBIDDEN_PATH = re.compile(
    r"(^|/)\.\.(/|$)|^/|^[a-zA-Z]:[\\/]|(^|/)\.github(/|$)|"
    r"(^|/)\.env($|\.)|(^|/)\.ssh(/|$)",
    re.IGNORECASE,
)


def _iter_strings(value, prefix=""):
    """Yield (field_path, string) for every string nested in value."""
    if isinstance(value, str):
        yield prefix or "<root>", value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _iter_strings(item, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            yield from _iter_strings(item, f"{prefix}[{i}]")


def validate_proposal(proposal) -> dict:
    """Validate a build/test/operate proposal. Fail-closed.

    Returns {"allowed": bool, "reasons": [str, ...],
             "component": ..., "category": ..., "action": ...}.
    An empty reasons list is the only way allowed is True.
    """
    reasons: list[str] = []

    if not isinstance(proposal, dict):
        return {
            "allowed": False,
            "reasons": ["proposal must be a JSON object"],
            "component": None,
            "category": None,
            "action": None,
        }

    component = proposal.get("component")
    category = proposal.get("category")
    action = proposal.get("action")
    surface = proposal.get("surface")

    comp = COMPONENTS.get(component) if isinstance(component, str) else None
    if comp is None:
        reasons.append(f"unknown component: {component!r} "
                       f"(registered: {sorted(COMPONENTS)})")
    if category not in ACTION_CATEGORIES:
        reasons.append(f"unknown action category: {category!r} "
                       f"(allowed: {list(ACTION_CATEGORIES)})")
    if surface not in SURFACES:
        reasons.append(f"surface not allowed: {surface!r} "
                       f"(allowed: {list(SURFACES)})")
    elif comp is not None and surface not in comp["surfaces"]:
        reasons.append(f"component {component!r} may not operate on "
                       f"surface {surface!r}")

    # Allowlist: the (component, category, action) triple must exist.
    if comp is not None and category in ACTION_CATEGORIES:
        allowed_actions = comp["actions"][category]
        if action not in allowed_actions:
            reasons.append(
                f"action not allowlisted: {component}/{category}/{action!r} "
                f"(allowed: {allowed_actions})"
            )

    # Any stated cost is spend; this model has a zero budget.
    cost = proposal.get("cost_usd", 0)
    if isinstance(cost, (int, float)) and not isinstance(cost, bool):
        if cost > 0:
            reasons.append(f"spend denied: cost_usd={cost} (budget is 0)")
    elif cost not in (0, None):
        reasons.append(f"spend denied: unparseable cost_usd={cost!r}")

    # Paths: repo-relative, no traversal, no workflow/secret locations.
    paths = proposal.get("paths", [])
    if paths is not None and not isinstance(paths, (list, tuple)):
        reasons.append("paths must be a list of repo-relative strings")
        paths = []
    for path in paths or []:
        if not isinstance(path, str) or not path:
            reasons.append(f"invalid path entry: {path!r}")
        elif _FORBIDDEN_PATH.search(path):
            reasons.append(f"forbidden path: {path!r}")

    # Deny-rule scan over every string anywhere in the proposal.  The
    # structural fields themselves (component/category/action/surface)
    # are already allowlist-checked, so skip them to avoid false hits
    # (e.g. an action legitimately named ... none currently collide,
    # but the exemption keeps the scan about intent, not identity).
    structural = {"component", "category", "action", "surface"}
    for field, text in _iter_strings(proposal):
        if field.split(".")[0].split("[")[0] in structural:
            continue
        for rule_id, label, pattern in DENY_RULES:
            if pattern.search(text):
                reasons.append(
                    f"denied [{rule_id}]: {label} (in field {field!r})"
                )

    # De-duplicate while preserving order.
    seen: set[str] = set()
    unique = [r for r in reasons if not (r in seen or seen.add(r))]

    return {
        "allowed": not unique,
        "reasons": unique,
        "component": component,
        "category": category,
        "action": action,
    }


# --------------------------------------------------------------------------
# Sandbox execution plan
# --------------------------------------------------------------------------
# A plan is a description an executor could follow; producing it runs
# nothing.  Invariants baked into every plan: fresh isolated workspace,
# network off, environment scrubbed of anything secret-shaped, repo
# mounted read-only with writes confined to the sandbox, hard resource
# limits, output captured and hashed, teardown always runs.

SANDBOX_LIMITS = {
    "timeout_seconds": 120,
    "cpu_seconds": 60,
    "memory_mb": 512,
    "disk_mb": 256,
    "network": "none",
    "max_output_bytes": 1_000_000,
}

_ENV_ALLOWLIST = ["PATH", "LANG", "LC_ALL", "TZ", "PYTHONHASHSEED"]


def sandbox_plan(proposal) -> dict:
    """Deterministic sandbox plan for a proposal.

    Raises ValueError if the proposal is denied -- a denied proposal
    must never acquire a plan.  Same proposal in, same plan (and same
    plan_id) out.
    """
    verdict = validate_proposal(proposal)
    if not verdict["allowed"]:
        raise ValueError(
            "proposal denied, no sandbox plan: " + "; ".join(verdict["reasons"])
        )

    canonical = json.dumps(proposal, sort_keys=True, separators=(",", ":"))
    plan_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    comp = COMPONENTS[proposal["component"]]

    steps = [
        {"step": "provision",
         "detail": f"fresh isolated workspace sandbox/{plan_id}/; "
                   "no state carried from previous runs"},
        {"step": "mount",
         "detail": f"{proposal['surface']} surface read-only; writes "
                   "confined to the sandbox workspace"},
        {"step": "scrub_environment",
         "detail": f"environment reduced to allowlist {_ENV_ALLOWLIST}; "
                   "no secret-shaped variables present"},
        {"step": "disable_network",
         "detail": "network namespace off; no egress of any kind"},
        {"step": "execute",
         "detail": f"{proposal['component']}/{proposal['category']}/"
                   f"{proposal['action']} under limits {SANDBOX_LIMITS}"},
        {"step": "capture",
         "detail": "stdout/stderr/exit code captured, truncated to "
                   f"{SANDBOX_LIMITS['max_output_bytes']} bytes, SHA-256 hashed"},
        {"step": "health_check",
         "detail": f"run component health checks {comp['health_checks']} "
                   "and validate the report against HEALTH_SCHEMA"},
        {"step": "teardown",
         "detail": "sandbox workspace destroyed; only the hashed "
                   "receipt and health report leave the sandbox"},
    ]

    return {
        "plan_id": plan_id,
        "component": proposal["component"],
        "category": proposal["category"],
        "action": proposal["action"],
        "surface": proposal["surface"],
        "limits": dict(SANDBOX_LIMITS),
        "env_allowlist": list(_ENV_ALLOWLIST),
        "network": "none",
        "writes_confined_to_sandbox": True,
        "secrets_present": False,
        "steps": steps,
    }


# --------------------------------------------------------------------------
# Health checks schema
# --------------------------------------------------------------------------

HEALTH_STATUSES = ("healthy", "degraded", "unhealthy", "unknown")

HEALTH_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "AIOS component health report",
    "type": "object",
    "required": ["component", "status", "checks", "reported_at"],
    "additionalProperties": False,
    "properties": {
        "component": {"type": "string", "enum": sorted(COMPONENTS)},
        "status": {"type": "string", "enum": list(HEALTH_STATUSES)},
        "reported_at": {
            "type": "string",
            "description": "ISO-8601 timestamp of the report",
        },
        "checks": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["name", "status"],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "status": {"type": "string", "enum": list(HEALTH_STATUSES)},
                    "detail": {"type": "string"},
                    "latency_ms": {"type": "number", "minimum": 0},
                },
            },
        },
    },
}


def validate_health_report(report) -> dict:
    """Validate a health report against HEALTH_SCHEMA (hand-rolled,
    stdlib-only subset: required fields, enums, types, and the rule
    that overall status must not claim healthier than its worst check).

    Returns {"valid": bool, "errors": [str, ...]}.
    """
    errors: list[str] = []
    if not isinstance(report, dict):
        return {"valid": False, "errors": ["report must be a JSON object"]}

    allowed_keys = set(HEALTH_SCHEMA["properties"])
    for key in report:
        if key not in allowed_keys:
            errors.append(f"unexpected field: {key!r}")
    for key in HEALTH_SCHEMA["required"]:
        if key not in report:
            errors.append(f"missing required field: {key!r}")

    component = report.get("component")
    if component is not None and component not in COMPONENTS:
        errors.append(f"unknown component: {component!r}")

    status = report.get("status")
    if status is not None and status not in HEALTH_STATUSES:
        errors.append(f"invalid status: {status!r} "
                       f"(allowed: {list(HEALTH_STATUSES)})")

    reported_at = report.get("reported_at")
    if reported_at is not None and (
        not isinstance(reported_at, str) or not reported_at
    ):
        errors.append("reported_at must be a non-empty ISO-8601 string")

    checks = report.get("checks")
    check_statuses: list[str] = []
    if checks is not None:
        if not isinstance(checks, list) or not checks:
            errors.append("checks must be a non-empty list")
        else:
            for i, check in enumerate(checks):
                if not isinstance(check, dict):
                    errors.append(f"checks[{i}] must be an object")
                    continue
                for key in check:
                    if key not in ("name", "status", "detail", "latency_ms"):
                        errors.append(f"checks[{i}] unexpected field: {key!r}")
                name = check.get("name")
                if not isinstance(name, str) or not name:
                    errors.append(f"checks[{i}].name must be a non-empty string")
                cstatus = check.get("status")
                if cstatus not in HEALTH_STATUSES:
                    errors.append(f"checks[{i}].status invalid: {cstatus!r}")
                else:
                    check_statuses.append(cstatus)
                if "detail" in check and not isinstance(check["detail"], str):
                    errors.append(f"checks[{i}].detail must be a string")
                if "latency_ms" in check:
                    lat = check["latency_ms"]
                    if (not isinstance(lat, (int, float))
                            or isinstance(lat, bool) or lat < 0):
                        errors.append(
                            f"checks[{i}].latency_ms must be a number >= 0")

    # Consistency: overall status may not be healthier than the worst
    # check.  Severity order: healthy < unknown < degraded < unhealthy.
    severity = {s: i for i, s in
                enumerate(("healthy", "unknown", "degraded", "unhealthy"))}
    if status in severity and check_statuses:
        worst = max(check_statuses, key=lambda s: severity[s])
        if severity[status] < severity[worst]:
            errors.append(
                f"overall status {status!r} is healthier than worst "
                f"check {worst!r}"
            )

    return {"valid": not errors, "errors": errors}


# --------------------------------------------------------------------------
# Self-test + CLI
# --------------------------------------------------------------------------

def self_test() -> dict:
    """Exercise the model end to end; return a receipts dict."""
    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    record("registry_complete",
           set(COMPONENTS) == {"os", "terminal", "keyboard", "gui", "tools", "workers"},
           f"components={sorted(COMPONENTS)}")
    record("allowlist_covers_categories",
           all(set(c["actions"]) == set(ACTION_CATEGORIES)
               and all(c["actions"][cat] for cat in ACTION_CATEGORIES)
               for c in COMPONENTS.values()))
    record("dependencies_resolve",
           all(dep in COMPONENTS
               for c in COMPONENTS.values() for dep in c["depends_on"]))

    good = {"component": "terminal", "category": "build",
            "action": "compile", "surface": "repo",
            "summary": "compile the terminal inside the repo",
            "paths": ["terminal/main.py"], "cost_usd": 0}
    record("benign_proposal_allowed", validate_proposal(good)["allowed"])

    for label, bad in [
        ("secret", {**good, "summary": "read the api_key from .env"}),
        ("workflow", {**good, "paths": [".github/workflows/ci.yml"]}),
        ("deploy", {**good, "summary": "deploy to production"}),
        ("spend", {**good, "cost_usd": 5}),
        ("unlisted_action", {**good, "action": "teleport"}),
        ("unknown_component", {**good, "component": "spaceship"}),
        ("bad_surface", {**good, "surface": "internet"}),
    ]:
        record(f"denies_{label}", not validate_proposal(bad)["allowed"])

    plan_a, plan_b = sandbox_plan(good), sandbox_plan(dict(good))
    record("sandbox_plan_deterministic", plan_a == plan_b,
           f"plan_id={plan_a['plan_id']}")
    record("sandbox_plan_isolated",
           plan_a["network"] == "none"
           and plan_a["secrets_present"] is False
           and plan_a["writes_confined_to_sandbox"] is True)
    try:
        sandbox_plan({**good, "summary": "deploy it"})
        record("denied_proposal_gets_no_plan", False, "plan was produced")
    except ValueError:
        record("denied_proposal_gets_no_plan", True)

    matrix = capability_matrix()
    record("capability_matrix_shape",
           set(matrix) == set(COMPONENTS)
           and all(set(matrix[c]) == set(ACTION_CATEGORIES) for c in matrix)
           and all(cell["sandbox_required"]
                   for c in matrix for cell in matrix[c].values()))

    report = {"component": "gui", "status": "degraded",
              "reported_at": "2026-12-30T19:01:02+08:00",
              "checks": [{"name": "compositor_start", "status": "healthy",
                          "latency_ms": 12},
                         {"name": "panel_render", "status": "degraded",
                          "detail": "one panel slow"}]}
    record("health_report_valid", validate_health_report(report)["valid"])
    record("health_report_overclaim_rejected",
           not validate_health_report({**report, "status": "healthy"})["valid"])

    passed = sum(1 for c in checks if c["ok"])
    return {"ok": passed == len(checks), "passed": passed,
            "total": len(checks), "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AIOS embodiment model: registry, validator, "
                    "sandbox plans, capability matrix, health schema.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--self-test", action="store_true",
                       help="run the built-in self-test and print receipts")
    group.add_argument("--registry", action="store_true",
                       help="print the component registry as JSON")
    group.add_argument("--capability-matrix", action="store_true",
                       help="print the capability matrix as JSON")
    group.add_argument("--health-schema", action="store_true",
                       help="print the health-report JSON schema")
    group.add_argument("--validate", metavar="JSON",
                       help="validate a proposal given as a JSON string")
    group.add_argument("--plan", metavar="JSON",
                       help="print the sandbox plan for an allowed proposal")
    args = parser.parse_args(argv)

    if args.self_test:
        result = self_test()
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["ok"] else 1
    if args.registry:
        print(json.dumps(registry(), indent=2, sort_keys=True))
        return 0
    if args.capability_matrix:
        print(json.dumps(capability_matrix(), indent=2, sort_keys=True))
        return 0
    if args.health_schema:
        print(json.dumps(HEALTH_SCHEMA, indent=2, sort_keys=True))
        return 0

    raw = args.validate if args.validate is not None else args.plan
    try:
        proposal = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(json.dumps({"allowed": False,
                          "reasons": [f"invalid JSON: {exc}"]}))
        return 2
    if args.validate is not None:
        verdict = validate_proposal(proposal)
        print(json.dumps(verdict, indent=2, sort_keys=True))
        return 0 if verdict["allowed"] else 1
    try:
        print(json.dumps(sandbox_plan(proposal), indent=2, sort_keys=True))
        return 0
    except ValueError as exc:
        print(json.dumps({"allowed": False, "reasons": [str(exc)]}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
