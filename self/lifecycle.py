#!/usr/bin/env python3
"""Generation lifecycle: promotion gate, rollback, lineage, audit log.

Pure stdlib, in-memory, no I/O. One registry holds every generation of a
single lineage (one root, e.g. gen0; branches allowed, each generation has
exactly one parent or is the root), the current promoted head, and an
append-only hash-chained audit log of every state change.

States and legal transitions:

    candidate  -> evaluating | held | rolled-back
    evaluating -> promoted (gate only) | held | rolled-back
    promoted   -> rolled-back (rollback of the current head, to its parent)
    held       -> candidate | evaluating | rolled-back
    rolled-back-> (terminal)

Promotion is never a bare transition: attempt_promotion() requires ALL of
  * child_score >= parent_score + margin   (eval gate, default margin 0.01)
  * zero regressions
  * brakes clear (kill-switch on, under max-generations, daily budget
    remaining, no failure backoff -- same semantics as tools/brake.py)
A failed gate holds the generation (HOLD_PARENT): the parent stays current.
Missing brakes fail closed. Rollback of the current head moves the head
back to its parent, which must still be in promoted state; rolling back a
non-promoted candidate/evaluating/held generation discards it and leaves
the head untouched.

The audit chain (sha256 over canonical JSON, prev-linked, GENESIS head,
as in tools/ledger.py) detects edits/gaps in a stored log; like any hash
chain it cannot authenticate a fully rewritten history -- anchor the head
externally (ledger) if that matters.

CLI: --self-test runs a deterministic scenario and prints a JSON verdict.
"""
import argparse
import hashlib
import json
import math
import re
import sys
import time
from dataclasses import dataclass
from enum import Enum

GENESIS = "GENESIS"
DEFAULT_MARGIN = 0.01
_ID_RE = re.compile(r"^[^\s\x00-\x1f\x7f]{1,128}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


class LifecycleError(ValueError):
    """Illegal lifecycle operation or invalid lineage/audit data."""


class State(str, Enum):
    CANDIDATE = "candidate"
    EVALUATING = "evaluating"
    PROMOTED = "promoted"
    HELD = "held"
    ROLLED_BACK = "rolled-back"

    @classmethod
    def parse(cls, value):
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value))
        except ValueError:
            raise LifecycleError(f"invalid state: {value!r}") from None


# Direct transitions allowed via Lifecycle.transition(). Promotion and
# rollback are deliberately absent: they go through attempt_promotion()
# and rollback() so their invariants cannot be bypassed.
_TRANSITIONS = {
    State.CANDIDATE: {State.EVALUATING, State.HELD},
    State.EVALUATING: {State.HELD},
    State.PROMOTED: set(),
    State.HELD: {State.CANDIDATE, State.EVALUATING},
    State.ROLLED_BACK: set(),
}


def _check_id(value, what="generation id"):
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise LifecycleError(f"invalid {what}: {value!r}")
    return value


def _check_hash(value):
    if value is None:
        return None
    if not isinstance(value, str) or not _HASH_RE.match(value.lower()):
        raise LifecycleError(f"invalid artefact_hash (want 64-hex): {value!r}")
    return value.lower()


def _check_score(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LifecycleError(f"{what} must be a number in [0, 1]: {value!r}")
    value = float(value)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise LifecycleError(f"{what} must be finite and in [0, 1]: {value!r}")
    return value


def _check_count(value, what):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise LifecycleError(f"{what} must be an int >= 0: {value!r}")
    return value


@dataclass
class Generation:
    id: str
    parent_id: str = None          # None only for the root
    state: State = State.CANDIDATE
    artefact_hash: str = None

    def to_dict(self):
        return {"id": self.id, "parent_id": self.parent_id,
                "state": self.state.value, "artefact_hash": self.artefact_hash}


@dataclass(frozen=True)
class Brakes:
    """Brake inputs, mirroring tools/brake.py. Defaults fail closed."""
    continuous: bool = False       # kill-switch: must be explicitly on
    generation: int = 0            # generation number being promoted
    max_generations: int = 100
    daily_used: int = 0            # generations reserved in last 24h
    daily_budget: int = 8
    backoff_active: bool = False   # failure backoff not yet elapsed

    @classmethod
    def parse(cls, value):
        if value is None:
            return None
        if isinstance(value, cls):
            brakes = value
        elif isinstance(value, dict):
            known = {f for f in cls.__dataclass_fields__}
            unknown = set(value) - known
            if unknown:
                raise LifecycleError(f"unknown brake fields: {sorted(unknown)}")
            brakes = cls(**value)
        else:
            raise LifecycleError(f"brakes must be Brakes or dict: {value!r}")
        if isinstance(brakes.continuous, str):  # brake.py uses on/off
            if brakes.continuous not in ("on", "off"):
                raise LifecycleError(f"continuous must be on/off: {brakes.continuous!r}")
            brakes = Brakes(brakes.continuous == "on", brakes.generation,
                            brakes.max_generations, brakes.daily_used,
                            brakes.daily_budget, brakes.backoff_active)
        for name in ("generation", "max_generations", "daily_used", "daily_budget"):
            _check_count(getattr(brakes, name), f"brakes.{name}")
        if not isinstance(brakes.continuous, bool) or not isinstance(brakes.backoff_active, bool):
            raise LifecycleError("brakes.continuous/backoff_active must be bool")
        return brakes

    def reasons(self):
        """Blocking reasons; empty list means brakes are clear."""
        out = []
        if not self.continuous:
            out.append("brakes: kill-switch CONTINUOUS != on")
        if self.generation >= self.max_generations:
            out.append(f"brakes: max-generations {self.max_generations} reached")
        if self.daily_used >= self.daily_budget:
            out.append(f"brakes: daily budget {self.daily_budget} cycles/24h reached")
        if self.backoff_active:
            out.append("brakes: failure backoff active")
        return out


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reasons: tuple                 # blocking reasons; empty iff allowed
    parent_score: float
    child_score: float
    margin: float
    regressions: tuple             # regression ids (or ("count:N",))

    @property
    def delta(self):
        return self.child_score - self.parent_score

    def to_dict(self):
        return {"allowed": self.allowed, "reasons": list(self.reasons),
                "parent_score": self.parent_score, "child_score": self.child_score,
                "margin": self.margin, "delta": self.delta,
                "regressions": list(self.regressions)}


def promotion_gate(parent_score, child_score, regressions=0, brakes=None,
                   margin=DEFAULT_MARGIN):
    """Pure gate: margin + zero regressions + brakes. No state touched."""
    parent_score = _check_score(parent_score, "parent_score")
    child_score = _check_score(child_score, "child_score")
    if isinstance(margin, bool) or not isinstance(margin, (int, float)) \
            or not math.isfinite(float(margin)) or not 0 < float(margin) <= 1:
        raise LifecycleError(f"margin must be in (0, 1]: {margin!r}")
    margin = float(margin)
    if isinstance(regressions, int) and not isinstance(regressions, bool):
        _check_count(regressions, "regressions")
        regression_ids = (f"count:{regressions}",) if regressions else ()
        regression_count = regressions
    else:
        try:
            regression_ids = tuple(str(r) for r in regressions)
        except TypeError:
            raise LifecycleError(f"regressions must be int or iterable of ids: {regressions!r}") from None
        regression_count = len(regression_ids)
    reasons = []
    if child_score < parent_score + margin - 1e-12:
        reasons.append(f"margin: child {child_score} < parent {parent_score} + {margin}")
    if regression_count:
        reasons.append(f"regressions: {regression_count} != 0 ({', '.join(regression_ids)})")
    parsed = Brakes.parse(brakes)
    if parsed is None:
        reasons.append("brakes: not provided (fail-closed)")
    else:
        reasons.extend(parsed.reasons())
    return GateDecision(not reasons, tuple(reasons), parent_score,
                        child_score, margin, regression_ids)


def _node_items(nodes):
    """Normalise lineage input to [(id, parent_id)] preserving duplicates.

    Accepts a mapping id->parent_id, or an iterable of Generation / dicts
    with id + parent_id (or parent). A parent given as a list/tuple/set is
    kept as-is so validation can flag multiple parents.
    """
    if isinstance(nodes, dict):
        return list(nodes.items())
    items = []
    for node in nodes:
        if isinstance(node, Generation):
            items.append((node.id, node.parent_id))
        elif isinstance(node, dict):
            if "id" not in node:
                raise LifecycleError(f"lineage node missing id: {node!r}")
            parent = node.get("parent_id", node.get("parent"))
            items.append((node["id"], parent))
        else:
            raise LifecycleError(f"invalid lineage node: {node!r}")
    return items


def validate_lineage(nodes, allow_multiple_roots=False):
    """Return a list of lineage errors; empty means a valid single-parent DAG.

    Checks: valid unique ids, single parent per generation (a list/tuple/set
    parent or duplicate entries naming different parents are errors), parent
    exists, no self-parent, no cycles, exactly one root (unless
    allow_multiple_roots, i.e. a forest).
    """
    errors = []
    parents = {}
    for gen_id, parent in _node_items(nodes):
        if not isinstance(gen_id, str) or not _ID_RE.match(gen_id):
            errors.append(f"invalid generation id: {gen_id!r}")
            continue
        if isinstance(parent, (list, tuple, set)):
            if len(parent) > 1:
                errors.append(f"{gen_id}: multiple parents {sorted(map(str, parent))}")
                continue
            parent = next(iter(parent)) if parent else None
        if gen_id in parents:
            if parents[gen_id] != parent:
                errors.append(f"{gen_id}: multiple parents {parents[gen_id]!r} and {parent!r}")
            else:
                errors.append(f"{gen_id}: duplicate generation")
            continue
        parents[gen_id] = parent
    roots = []
    for gen_id, parent in parents.items():
        if parent is None:
            roots.append(gen_id)
        elif parent == gen_id:
            errors.append(f"{gen_id}: self-parent")
        elif parent not in parents:
            errors.append(f"{gen_id}: missing parent {parent!r}")
    if not parents:
        errors.append("lineage is empty")
    elif not roots:
        errors.append("lineage has no root")
    elif len(roots) > 1 and not allow_multiple_roots:
        errors.append(f"lineage has {len(roots)} roots: {sorted(roots)}")
    # Cycle check: walk each ancestor chain; a repeat is a cycle. Chains
    # ending at a missing parent / root terminate (already reported above).
    for gen_id in parents:
        seen, node = set(), gen_id
        while node is not None and node in parents:
            if node in seen:
                errors.append(f"cycle detected at {node} (from {gen_id})")
                break
            seen.add(node)
            node = parents[node]
    return errors


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_canonical(body).encode()).hexdigest()


def verify_audit(entries):
    """True iff seq is contiguous from 0, prev links, hashes recompute,
    and timestamps are ints, positive and non-decreasing."""
    if not isinstance(entries, list):
        return False
    prev, last_ts = GENESIS, 0
    for seq, entry in enumerate(entries):
        if not isinstance(entry, dict):
            return False
        if entry.get("seq") != seq or entry.get("prev") != prev:
            return False
        ts = entry.get("ts")
        if isinstance(ts, bool) or not isinstance(ts, int) or ts <= 0 or ts < last_ts:
            return False
        if entry.get("entry_hash") != _entry_hash(entry):
            return False
        prev, last_ts = entry["entry_hash"], ts
    return True


class Lifecycle:
    """Registry of generations + current head + hash-chained audit log."""

    def __init__(self, clock=None):
        self._clock = clock or (lambda: int(time.time()))
        self._generations = {}
        self._current_id = None
        self._audit = []

    # -- audit -----------------------------------------------------------
    def _log(self, event, gen_id, from_state, to_state, detail):
        detail = json.loads(_canonical(detail or {}))  # must be JSON-safe; deep copy
        ts = int(self._clock())
        if self._audit:
            ts = max(ts, self._audit[-1]["ts"])
        if ts <= 0:
            raise LifecycleError(f"clock returned non-positive ts: {ts}")
        entry = {"seq": len(self._audit), "ts": ts, "event": event,
                 "generation_id": gen_id,
                 "from_state": from_state.value if from_state else None,
                 "to_state": to_state.value if to_state else None,
                 "detail": detail,
                 "prev": self._audit[-1]["entry_hash"] if self._audit else GENESIS}
        entry["entry_hash"] = _entry_hash(entry)
        self._audit.append(entry)
        return entry

    @property
    def audit(self):
        return json.loads(_canonical(self._audit))  # deep copy

    @property
    def audit_head(self):
        return self._audit[-1]["entry_hash"] if self._audit else GENESIS

    def verify_audit(self):
        return verify_audit(self._audit)

    # -- registry --------------------------------------------------------
    @property
    def current_id(self):
        return self._current_id

    def get(self, gen_id):
        try:
            gen = self._generations[gen_id]
        except KeyError:
            raise LifecycleError(f"unknown generation: {gen_id!r}") from None
        return Generation(gen.id, gen.parent_id, gen.state, gen.artefact_hash)

    def generations(self):
        return [self.get(g) for g in self._generations]

    def register(self, gen_id, parent_id=None, artefact_hash=None,
                 state=State.CANDIDATE):
        """Add a generation. First must be the root; later ones need an
        existing single parent. state=promoted is bootstrap-only: the root,
        becoming the initial current head."""
        gen_id = _check_id(gen_id)
        state = State.parse(state)
        artefact_hash = _check_hash(artefact_hash)
        if isinstance(parent_id, (list, tuple, set, dict)):
            raise LifecycleError(f"{gen_id}: single parent required, got {parent_id!r}")
        if gen_id in self._generations:
            raise LifecycleError(f"duplicate generation: {gen_id}")
        if not self._generations:
            if parent_id is not None:
                raise LifecycleError("first generation must be the root (parent_id=None)")
        else:
            if parent_id is None:
                raise LifecycleError(f"{gen_id}: second root refused (single lineage)")
            _check_id(parent_id, "parent id")
            if parent_id == gen_id:
                raise LifecycleError(f"{gen_id}: self-parent")
            if parent_id not in self._generations:
                raise LifecycleError(f"{gen_id}: missing parent {parent_id!r}")
        if state is State.PROMOTED and (parent_id is not None or self._current_id is not None):
            raise LifecycleError("only the root may register as promoted (bootstrap)")
        if state is State.ROLLED_BACK:
            raise LifecycleError("cannot register as rolled-back")
        gen = Generation(gen_id, parent_id, state, artefact_hash)
        self._generations[gen_id] = gen
        if state is State.PROMOTED:
            self._current_id = gen_id
        self._log("register", gen_id, None, state,
                  {"parent_id": parent_id, "artefact_hash": artefact_hash})
        return self.get(gen_id)

    def children(self, gen_id):
        self.get(gen_id)
        return [g.id for g in self._generations.values() if g.parent_id == gen_id]

    def lineage(self, gen_id):
        """[root, ..., gen_id] following single-parent links."""
        self.get(gen_id)
        chain, node = [], gen_id
        while node is not None:
            chain.append(node)
            node = self._generations[node].parent_id
        return list(reversed(chain))

    def validate_lineage(self):
        errors = validate_lineage(list(self._generations.values()))
        if errors:
            raise LifecycleError("invalid lineage: " + "; ".join(errors))
        return True

    # -- transitions -----------------------------------------------------
    def transition(self, gen_id, to_state, reason=""):
        """candidate/evaluating/held moves only. Promotion and rollback
        have their own methods and are refused here."""
        gen = self._generations.get(gen_id)
        if gen is None:
            raise LifecycleError(f"unknown generation: {gen_id!r}")
        to_state = State.parse(to_state)
        if to_state is State.PROMOTED:
            raise LifecycleError("promotion only via attempt_promotion() (gate)")
        if to_state is State.ROLLED_BACK:
            raise LifecycleError("rollback only via rollback()")
        if to_state not in _TRANSITIONS[gen.state]:
            raise LifecycleError(f"{gen_id}: {gen.state.value} -> {to_state.value} illegal")
        from_state, gen.state = gen.state, to_state
        self._log("transition", gen_id, from_state, to_state, {"reason": str(reason)})
        return self.get(gen_id)

    def attempt_promotion(self, gen_id, parent_score, child_score,
                          regressions=0, brakes=None, margin=DEFAULT_MARGIN):
        """Gate an evaluating generation. Pass: promoted + becomes current
        head. Fail: held (HOLD_PARENT), head unchanged. Either way the
        decision is audit-logged and returned."""
        gen = self._generations.get(gen_id)
        if gen is None:
            raise LifecycleError(f"unknown generation: {gen_id!r}")
        if gen.state is not State.EVALUATING:
            raise LifecycleError(f"{gen_id}: promotion requires evaluating, is {gen.state.value}")
        if gen.parent_id is None:
            raise LifecycleError(f"{gen_id}: root has no parent to promote over")
        decision = promotion_gate(parent_score, child_score, regressions, brakes, margin)
        from_state = gen.state
        gen.state = State.PROMOTED if decision.allowed else State.HELD
        if decision.allowed:
            self._current_id = gen_id
        self._log("promote" if decision.allowed else "hold", gen_id,
                  from_state, gen.state, {"gate": decision.to_dict(),
                                         "current_id": self._current_id})
        return decision

    def rollback(self, gen_id=None, reason=""):
        """Roll a generation back to its parent.

        Current promoted head: becomes rolled-back, head moves to parent
        (which must still be promoted). Candidate/evaluating/held: discarded
        to rolled-back, head unchanged. Promoted non-head: refused (roll
        back the descendant head first). Returns the parent id."""
        gen_id = self._current_id if gen_id is None else gen_id
        gen = self._generations.get(gen_id) if gen_id else None
        if gen is None:
            raise LifecycleError(f"rollback: unknown generation {gen_id!r}")
        if gen.parent_id is None:
            raise LifecycleError(f"{gen_id}: root has no parent to roll back to")
        if gen.state is State.ROLLED_BACK:
            raise LifecycleError(f"{gen_id}: already rolled-back (terminal)")
        if gen.state is State.PROMOTED:
            if gen_id != self._current_id:
                raise LifecycleError(
                    f"{gen_id}: promoted but not current head {self._current_id!r}; "
                    "roll back the head first")
            parent = self._generations[gen.parent_id]
            if parent.state is not State.PROMOTED:
                raise LifecycleError(
                    f"{gen_id}: parent {parent.id} is {parent.state.value}, "
                    "not promoted; no safe rollback target")
        from_state, gen.state = gen.state, State.ROLLED_BACK
        if gen_id == self._current_id:
            self._current_id = gen.parent_id
        self._log("rollback", gen_id, from_state, State.ROLLED_BACK,
                  {"reason": str(reason), "rolled_back_to": gen.parent_id,
                   "current_id": self._current_id})
        return gen.parent_id

    # -- snapshot --------------------------------------------------------
    def snapshot(self):
        return {"generations": [g.to_dict() for g in self._generations.values()],
                "current_id": self._current_id, "audit": self.audit}

    @classmethod
    def from_snapshot(cls, snap, clock=None):
        """Restore, validating lineage, states, head and the audit chain.
        A recomputed-but-rewritten chain still passes verify_audit(); anchor
        audit_head externally to detect that."""
        if not isinstance(snap, dict):
            raise LifecycleError("snapshot must be a dict")
        errors = validate_lineage(snap.get("generations") or [])
        if errors:
            raise LifecycleError("invalid lineage: " + "; ".join(errors))
        if not verify_audit(snap.get("audit")):
            raise LifecycleError("audit chain verification failed")
        life = cls(clock=clock)
        for node in snap["generations"]:
            gen = Generation(_check_id(node["id"]), node.get("parent_id"),
                             State.parse(node.get("state", "candidate")),
                             _check_hash(node.get("artefact_hash")))
            life._generations[gen.id] = gen
        current = snap.get("current_id")
        if current is not None:
            head = life._generations.get(current)
            if head is None or head.state is not State.PROMOTED:
                raise LifecycleError(f"current_id {current!r} is not a promoted generation")
        life._current_id = current
        life._audit = json.loads(_canonical(snap["audit"]))
        return life


def _self_test():
    ticks = iter(range(1_700_000_000, 1_700_000_100))
    life = Lifecycle(clock=lambda: next(ticks))
    checks = []

    def check(name, cond):
        checks.append(name)
        if not cond:
            raise AssertionError(name)

    life.register("gen0", state=State.PROMOTED)
    life.register("gen1", parent_id="gen0", artefact_hash="a" * 64)
    life.transition("gen1", State.EVALUATING)
    brakes = Brakes(continuous=True, generation=1)
    held = life.attempt_promotion("gen1", 0.60, 0.90, regressions=["task-7"], brakes=brakes)
    check("regression holds", not held.allowed and life.get("gen1").state is State.HELD
          and life.current_id == "gen0")
    life.transition("gen1", State.EVALUATING)
    blocked = life.attempt_promotion("gen1", 0.60, 0.90, brakes=Brakes(generation=1))
    check("brakes fail closed", not blocked.allowed and life.current_id == "gen0")
    life.transition("gen1", State.EVALUATING)
    ok = life.attempt_promotion("gen1", 0.60, 0.61, brakes=brakes)
    check("margin promotes", ok.allowed and life.current_id == "gen1")
    check("lineage", life.lineage("gen1") == ["gen0", "gen1"] and life.validate_lineage())
    check("rollback to parent", life.rollback(reason="self-test") == "gen0"
          and life.current_id == "gen0"
          and life.get("gen1").state is State.ROLLED_BACK)
    check("cycle detected", any("cycle" in e for e in
          validate_lineage({"a": "b", "b": "a"})))
    check("multi-parent detected", any("multiple parents" in e for e in
          validate_lineage([{"id": "a", "parent_id": None},
                            {"id": "b", "parent_id": ["a", "a2"]}])) )
    check("audit verifies", life.verify_audit())
    tampered = life.audit
    tampered[0]["detail"]["parent_id"] = "evil"
    check("audit tamper detected", not verify_audit(tampered))
    restored = Lifecycle.from_snapshot(life.snapshot())
    check("snapshot round-trip", restored.current_id == "gen0"
          and restored.audit_head == life.audit_head)
    return {"self_test": "PASS", "checks": len(checks), "check_names": checks,
            "current_id": life.current_id, "audit_entries": len(life.audit),
            "audit_head": life.audit_head}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true",
                        help="run deterministic lifecycle scenario, print JSON")
    args = parser.parse_args(argv)
    if not args.self_test:
        parser.print_help()
        return 2
    try:
        print(json.dumps(_self_test(), indent=1, sort_keys=True))
    except AssertionError as exc:
        print(json.dumps({"self_test": "FAIL", "check": str(exc)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
