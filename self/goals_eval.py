#!/usr/bin/env python3
"""Self-generated goals/tasks and held-out eval integrity (GEN0, lane 4).

The model may *propose* goals and eval tasks; it may not define its own
rules.  Everything a proposal can express is an allowlist:

* exact schema version, exact key sets (unknown keys rejected),
* allowlisted goal kinds, task families, tags and capabilities,
* bounded counts / steps / lengths, slug identifiers, no bool-as-int.

Eval tasks are not free text from the proposer.  A task proposal names an
allowlisted family, a difficulty tier and a seed; this module generates the
concrete prompt and tests from a trusted reference implementation, so the
proposer cannot smuggle in trivial or rigged checks.

Held-out integrity rests on content addressing:

* a task's split is a pure function of its content hash, so the same task
  lands in the same split in every batch and generation -- a held-out task
  can never be re-proposed into train;
* contamination checks compare train vs held-out on id, content hash,
  normalised prompt+tests and tests alone, and can scan a training corpus
  for held-out material;
* the held-out set is frozen into a manifest whose hash binds the sorted
  task ids and content hashes; any addition, removal or mutation breaks
  verification (reordering does not -- the frozen object is a set).

Promotion is fail-closed: PROMOTE requires child >= parent + margin AND
zero regressions on the frozen held-out ids, exactly as eval/eval.py gates
the shipped combo.  Equal scores (reference vs reference) never promote.

Pure stdlib.  No file, network, subprocess or clock access: every function
is deterministic in its inputs, and the CLI writes nothing.
"""

import argparse
import hashlib
import itertools
import json
import math
import random
import re
import sys
from collections import Counter

SCHEMA_VERSION = "goals-eval-v1"

# --------------------------------------------------------------------------
# Allowlists and bounds
# --------------------------------------------------------------------------

TIERS = ("easy", "medium", "hard")
TIER_WEIGHTS = {"easy": 1, "medium": 2, "hard": 3}

GOAL_KINDS = frozenset({
    "eval_suite", "training_data", "code_improvement",
    "research", "documentation",
})
# Capabilities a self-generated goal may ever request.  Anything else --
# deploy, spend, push, network, shell, secrets, workflow edits -- is not
# merely denied, it is inexpressible: it fails the allowlist.
GOAL_CAPABILITIES = frozenset({"read", "generate", "evaluate", "propose"})
TASK_CAPABILITIES = frozenset({"generate", "evaluate"})
ALLOWED_TAGS = frozenset({
    "coding", "reasoning", "data", "robustness", "efficiency",
    "correctness", "generalisation",
})

MAX_TITLE = 120
MAX_OBJECTIVE = 1000
MAX_TAGS = 8
MAX_STEPS = 64
MAX_TASK_COUNT = 50
MAX_GENERATION = 100000

_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class ValidationError(ValueError):
    """Proposal/task failed schema or allowlist validation."""

    def __init__(self, errors):
        self.errors = tuple(errors)
        super().__init__("; ".join(self.errors))


class ContaminationError(ValueError):
    """Held-out material overlaps train / corpus."""

    def __init__(self, report):
        self.report = report
        super().__init__(
            "contamination: %d overlap(s)" % len(report.get("overlaps", ())))


# --------------------------------------------------------------------------
# Canonical hashing
# --------------------------------------------------------------------------

def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def sha256_hex(text):
    if isinstance(text, str):
        text = text.encode("utf-8")
    return hashlib.sha256(text).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


# --------------------------------------------------------------------------
# Proposal schema + allowlist validation
# --------------------------------------------------------------------------

_GOAL_KEYS = frozenset({
    "schema_version", "proposal_id", "kind", "title", "objective",
    "difficulty", "capabilities", "tags", "estimated_steps",
    "generation", "proposer",
})
_GOAL_REQUIRED = _GOAL_KEYS - {"tags"}
_TASK_KEYS = frozenset({
    "schema_version", "proposal_id", "kind", "family", "difficulty",
    "count", "seed", "capabilities", "tags", "generation", "proposer",
})
_TASK_REQUIRED = _TASK_KEYS - {"capabilities", "tags"}


def _check_common(p, keys, required, errors):
    if not isinstance(p, dict):
        return ["proposal must be an object"]
    unknown = sorted(set(p) - keys, key=str)
    if unknown:
        errors.append("unknown keys: %s" % ",".join(map(str, unknown)))
    missing = sorted(required - set(p))
    if missing:
        errors.append("missing keys: %s" % ",".join(missing))
    if p.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version must be %r" % SCHEMA_VERSION)
    for field in ("proposal_id", "proposer"):
        value = p.get(field)
        if not isinstance(value, str) or not _SLUG.match(value):
            errors.append("%s must be a slug" % field)
    if p.get("difficulty") not in TIERS:
        errors.append("difficulty must be one of %s" % (TIERS,))
    generation = p.get("generation")
    if not _is_int(generation) or not 0 <= generation <= MAX_GENERATION:
        errors.append("generation must be an int in [0,%d]" % MAX_GENERATION)
    tags = p.get("tags", [])
    if (not isinstance(tags, list) or len(tags) > MAX_TAGS
            or any(not isinstance(t, str) for t in tags)
            or len(set(tags)) != len(tags)
            or any(t not in ALLOWED_TAGS for t in tags)):
        errors.append("tags must be unique allowlisted tags")
    return errors


def _check_capabilities(p, allowed, errors):
    caps = p.get("capabilities", [])
    if (not isinstance(caps, list) or not caps
            or any(not isinstance(c, str) for c in caps)
            or len(set(caps)) != len(caps)
            or any(c not in allowed for c in caps)):
        errors.append("capabilities must be a non-empty unique subset of %s"
                      % sorted(allowed))
    return errors


def validate_goal_proposal(p):
    """Return a tuple of errors; empty means the goal proposal is admitted."""
    errors = _check_common(p, _GOAL_KEYS, _GOAL_REQUIRED, [])
    if not isinstance(p, dict):
        return tuple(errors)
    if not isinstance(p.get("kind"), str) or p["kind"] not in GOAL_KINDS:
        errors.append("kind must be one of %s" % sorted(GOAL_KINDS))
    _check_capabilities(p, GOAL_CAPABILITIES, errors)
    for field, limit in (("title", MAX_TITLE), ("objective", MAX_OBJECTIVE)):
        value = p.get(field)
        if (not isinstance(value, str) or not value.strip()
                or len(value) > limit):
            errors.append("%s must be non-empty text <= %d chars"
                          % (field, limit))
    steps = p.get("estimated_steps")
    if not _is_int(steps) or not 1 <= steps <= MAX_STEPS:
        errors.append("estimated_steps must be an int in [1,%d]" % MAX_STEPS)
    return tuple(errors)


def validate_task_proposal(p):
    """Return a tuple of errors; empty means the task proposal is admitted.

    The proposer chooses family/tier/count/seed only.  Prompt and tests are
    generated here from the family's reference implementation.
    """
    errors = _check_common(p, _TASK_KEYS, _TASK_REQUIRED, [])
    if not isinstance(p, dict):
        return tuple(errors)
    if p.get("kind") != "eval_task":
        errors.append("kind must be 'eval_task'")
    family = FAMILIES.get(p["family"]) if isinstance(p.get("family"), str) else None
    if family is None:
        errors.append("family must be one of %s" % sorted(FAMILIES))
    elif p.get("difficulty") in TIERS and p["difficulty"] != family["tier"]:
        errors.append("difficulty %r does not match family tier %r"
                      % (p["difficulty"], family["tier"]))
    if "capabilities" in p:
        _check_capabilities(p, TASK_CAPABILITIES, errors)
    count = p.get("count")
    if not _is_int(count) or not 1 <= count <= MAX_TASK_COUNT:
        errors.append("count must be an int in [1,%d]" % MAX_TASK_COUNT)
    seed = p.get("seed")
    if not isinstance(seed, str) or not _SLUG.match(seed):
        errors.append("seed must be a slug")
    return tuple(errors)


def validate_proposal(p):
    """Dispatch on kind; unknown kinds are rejected, never defaulted."""
    if isinstance(p, dict) and p.get("kind") == "eval_task":
        return validate_task_proposal(p)
    if isinstance(p, dict) and isinstance(p.get("kind"), str) and p["kind"] in GOAL_KINDS:
        return validate_goal_proposal(p)
    return ("kind must be 'eval_task' or one of %s" % sorted(GOAL_KINDS),)


def admit_proposal(p):
    """Validate or raise ValidationError carrying every error found."""
    errors = validate_proposal(p)
    if errors:
        raise ValidationError(errors)
    return p


# --------------------------------------------------------------------------
# Allowlisted task families: trusted reference impls + case generators
# --------------------------------------------------------------------------

def _ints(rng, n, lo=-20, hi=20):
    return [rng.randint(lo, hi) for _ in range(n)]


def _word(rng, n=None):
    return "".join(rng.choice("abcdefghij") for _ in range(n or rng.randint(0, 8)))


def _cases(rng, make, n=4):
    seen, out = set(), []
    for _ in range(50):
        if len(out) >= n:
            break
        args, expected = make()
        key = repr(args)
        if key not in seen:
            seen.add(key)
            out.append((args, expected))
    return out


def _family(tier, prompt, make_cases):
    return {"tier": tier, "prompt": prompt, "make_cases": make_cases}


FAMILIES = {
    # easy ---------------------------------------------------------------
    "add": _family("easy", "Write add(a, b) returning the sum.",
                   lambda rng: _cases(rng, lambda: (
                       (a := rng.randint(-50, 50), b := rng.randint(-50, 50)),
                       a + b))),
    "reverse_str": _family("easy", "Write reverse_str(s) reversing a string.",
                           lambda rng: _cases(rng, lambda: (
                               (s := _word(rng),), s[::-1]))),
    "count_vowels": _family(
        "easy", "Write count_vowels(s) counting vowels case-insensitively.",
        lambda rng: _cases(rng, lambda: (
            (s := "".join(rng.choice("aeioubcdfAEIOU ")
                          for _ in range(rng.randint(0, 10))),),
            sum(c in "aeiou" for c in s.lower())))),
    "factorial": _family("easy", "Write factorial(n) for n >= 0.",
                         lambda rng: _cases(rng, lambda: (
                             (n := rng.randint(0, 10),), math.factorial(n)))),
    # medium -------------------------------------------------------------
    "flatten": _family(
        "medium", "Write flatten(nested) flattening one level deep.",
        lambda rng: _cases(rng, lambda: (
            (xs := [_ints(rng, rng.randint(0, 3)) for _ in range(3)],),
            [x for sub in xs for x in sub]))),
    "dedupe_preserve": _family(
        "medium",
        "Write dedupe_preserve(xs) removing duplicates, keeping first order.",
        lambda rng: _cases(rng, lambda: (
            (xs := _ints(rng, 8, 0, 4),),
            list(dict.fromkeys(xs))))),
    "is_palindrome": _family(
        "medium",
        "Write is_palindrome(s): case-insensitive, alphanumeric chars only.",
        lambda rng: _cases(rng, lambda: (
            (s := rng.choice([_word(rng, 5), (w := _word(rng, 3)) + w[::-1],
                              "A man a plan a canal Panama", "hello"]),),
            (t := "".join(c.lower() for c in s if c.isalnum())) == t[::-1]))),
    "sum_even": _family(
        "medium", "Write sum_even(xs) summing the even integers in xs.",
        lambda rng: _cases(rng, lambda: (
            (xs := _ints(rng, 8),), sum(x for x in xs if x % 2 == 0)))),
    # hard ---------------------------------------------------------------
    "merge_sorted": _family(
        "hard", "Write merge_sorted(a, b) merging two sorted lists.",
        lambda rng: _cases(rng, lambda: (
            (a := sorted(_ints(rng, 4)), b := sorted(_ints(rng, 4))),
            sorted(a + b)))),
    "rotate_left": _family(
        "hard",
        "Write rotate_left(xs, k) rotating left by k (k may exceed len(xs); "
        "empty stays empty).",
        lambda rng: _cases(rng, lambda: (
            (xs := _ints(rng, rng.randint(0, 6)), k := rng.randint(0, 12)),
            xs[k % len(xs):] + xs[:k % len(xs)] if xs else []))),
    "word_frequencies": _family(
        "hard",
        "Write word_frequencies(s) returning a dict of lowercased "
        "whitespace-separated word counts.",
        lambda rng: _cases(rng, lambda: (
            (s := " ".join(rng.choice(["Cat", "dog", "cat", "Bird", "dog"])
                           for _ in range(rng.randint(0, 7))),),
            dict(Counter(s.lower().split()))))),
    "run_length_encode": _family(
        "hard",
        "Write run_length_encode(s) returning a list of (char, count) tuples.",
        lambda rng: _cases(rng, lambda: (
            (s := "".join(rng.choice("aabbbcc") for _ in range(rng.randint(0, 9))),),
            [(c, len(list(g))) for c, g in
             itertools.groupby(s)]))),
}

FAMILIES_BY_TIER = {tier: sorted(name for name, fam in FAMILIES.items()
                                 if fam["tier"] == tier) for tier in TIERS}


# --------------------------------------------------------------------------
# Task construction, content hash, hash split
# --------------------------------------------------------------------------

def task_content_hash(task):
    """Hash of everything that makes the task the task (not its id/split)."""
    return sha256_hex(canonical_json({
        "family": task.get("family"), "tier": task.get("tier"),
        "prompt": task.get("prompt"), "tests": task.get("tests"),
    }))


def make_task(family, seed_material):
    """Deterministically build one concrete task from family + seed text."""
    fam = FAMILIES[family]
    rng = random.Random(int(sha256_hex(seed_material)[:16], 16))
    lines = []
    for args, expected in fam["make_cases"](rng):
        call = "%s(%s)" % (family, ", ".join(repr(a) for a in args))
        lines.append("assert %s == %r" % (call, expected))
    task = {"family": family, "tier": fam["tier"],
            "prompt": fam["prompt"], "tests": "\n".join(lines)}
    task["content_hash"] = task_content_hash(task)
    task["id"] = "%s-%s" % (family, task["content_hash"][:12])
    return task


def validate_eval_task(task):
    errors = []
    if not isinstance(task, dict):
        return ("task must be an object",)
    if set(task) - {"id", "family", "tier", "prompt", "tests",
                    "content_hash", "split"}:
        errors.append("unknown task keys")
    if not isinstance(task.get("id"), str) or not task["id"]:
        errors.append("id must be non-empty text")
    if task.get("tier") not in TIERS:
        errors.append("tier must be one of %s" % (TIERS,))
    for field in ("prompt", "tests"):
        if not isinstance(task.get(field), str) or not task[field].strip():
            errors.append("%s must be non-empty text" % field)
    if "family" in task and (not isinstance(task["family"], str) or task["family"] not in FAMILIES):
        errors.append("family not allowlisted")
    if ("content_hash" in task
            and task["content_hash"] != task_content_hash(task)):
        errors.append("content_hash does not match content")
    return tuple(errors)


def split_of(task, heldout_fraction=0.3):
    """Stable split: a pure function of content, never of batch or order."""
    if not 0 < heldout_fraction < 1:
        raise ValueError("heldout_fraction must be in (0, 1)")
    bucket = int(task_content_hash(task)[:16], 16) / float(1 << 64)
    return "heldout" if bucket < heldout_fraction else "train"


def _check_task_set(tasks):
    seen_ids, seen_hashes = {}, {}
    for task in tasks:
        errors = validate_eval_task(task)
        if errors:
            raise ValidationError(errors)
        digest = task_content_hash(task)
        if task["id"] in seen_ids and seen_ids[task["id"]] != digest:
            raise ValidationError(
                ("id %r reused with different content" % task["id"],))
        if digest in seen_hashes:
            raise ValidationError(
                ("duplicate task content: %s / %s"
                 % (seen_hashes[digest], task["id"]),))
        seen_ids[task["id"]] = digest
        seen_hashes[digest] = task["id"]


def split_by_hash(tasks, heldout_fraction=0.3):
    """Partition tasks into (train, heldout) by content hash.

    Duplicates and id/content conflicts raise: silently deduping could hide
    a held-out task being re-proposed under a fresh id.
    """
    tasks = list(tasks)
    _check_task_set(tasks)
    train, heldout = [], []
    for task in tasks:
        split = split_of(task, heldout_fraction)
        (heldout if split == "heldout" else train).append(
            {**task, "content_hash": task_content_hash(task), "split": split})
    key = lambda t: t["content_hash"]
    return sorted(train, key=key), sorted(heldout, key=key)


def tier_counts(tasks):
    counts = Counter(t["tier"] for t in tasks)
    return {tier: counts.get(tier, 0) for tier in TIERS}


def _check_quotas(quotas, name):
    if not isinstance(quotas, dict) or set(quotas) - set(TIERS):
        raise ValueError("%s quotas keys must be tiers" % name)
    for tier, n in quotas.items():
        if not _is_int(n) or n < 0:
            raise ValueError("%s quota for %s must be an int >= 0"
                             % (name, tier))
    return {tier: quotas.get(tier, 0) for tier in TIERS}


def generate_eval_suite(seed, train_quotas, heldout_quotas,
                        heldout_fraction=0.3, max_attempts=10000):
    """Generate exact per-tier train/heldout quotas, deterministically.

    Candidates are generated per tier (families round-robin) and kept only
    if their content-hash split still needs that tier; surplus candidates
    are discarded, never reassigned.  That keeps the split a pure function
    of content while guaranteeing tier coverage in both splits.
    """
    if not isinstance(seed, str) or not _SLUG.match(seed):
        raise ValueError("seed must be a slug")
    need = {"train": _check_quotas(train_quotas, "train"),
            "heldout": _check_quotas(heldout_quotas, "heldout")}
    if sum(need["heldout"].values()) == 0:
        raise ValueError("heldout quotas must total at least 1")
    kept = {"train": [], "heldout": []}
    seen = set()
    for tier in TIERS:
        families = FAMILIES_BY_TIER[tier]
        index = 0
        while (len([t for t in kept["train"] if t["tier"] == tier])
               < need["train"][tier]
               or len([t for t in kept["heldout"] if t["tier"] == tier])
               < need["heldout"][tier]):
            if index >= max_attempts:
                raise ValueError(
                    "could not fill %s quotas in %d attempts "
                    "(heldout_fraction=%r)" % (tier, max_attempts,
                                               heldout_fraction))
            family = families[index % len(families)]
            task = make_task(family, "%s|%s|%d" % (seed, family, index))
            index += 1
            if task["content_hash"] in seen:
                continue
            seen.add(task["content_hash"])
            split = split_of(task, heldout_fraction)
            have = len([t for t in kept[split] if t["tier"] == tier])
            if have < need[split][tier]:
                kept[split].append({**task, "split": split})
    key = lambda t: t["content_hash"]
    train = sorted(kept["train"], key=key)
    heldout = sorted(kept["heldout"], key=key)
    report = check_contamination(train, heldout)
    if not report["ok"]:  # unreachable by construction; fail closed anyway
        raise ContaminationError(report)
    return {"seed": seed, "train": train, "heldout": heldout,
            "tier_counts": {"train": tier_counts(train),
                            "heldout": tier_counts(heldout)},
            "contamination": report}


def generate_from_proposals(proposals, heldout_fraction=0.3):
    """Admit task proposals, expand them, split by hash, check overlap."""
    tasks = []
    for proposal in proposals:
        errors = validate_task_proposal(proposal)
        if errors:
            raise ValidationError(errors)
        made, index = 0, 0
        while made < proposal["count"]:
            if index >= MAX_TASK_COUNT * 20:
                raise ValueError("proposal %r cannot yield %d distinct tasks"
                                 % (proposal["proposal_id"],
                                    proposal["count"]))
            task = make_task(proposal["family"], "%s|%s|%s|%d" % (
                proposal["seed"], proposal["proposal_id"],
                proposal["family"], index))
            index += 1
            if task["content_hash"] in {t["content_hash"] for t in tasks}:
                continue
            tasks.append(task)
            made += 1
    train, heldout = split_by_hash(tasks, heldout_fraction)
    report = check_contamination(train, heldout)
    if not report["ok"]:
        raise ContaminationError(report)
    return {"train": train, "heldout": heldout,
            "tier_counts": {"train": tier_counts(train),
                            "heldout": tier_counts(heldout)},
            "contamination": report}


# --------------------------------------------------------------------------
# Contamination: held-out must never appear in train
# --------------------------------------------------------------------------

def _normalise(text):
    """Fingerprint ignoring case, punctuation and whitespace runs."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _fingerprints(task):
    return {
        "id": task.get("id"),
        "content": task_content_hash(task),
        "prompt_tests": sha256_hex(_normalise(task.get("prompt")) + "\n"
                                   + _normalise(task.get("tests"))),
        "tests": sha256_hex(_normalise(task.get("tests"))),
    }


def check_contamination(train, heldout):
    """Overlap report between train and heldout task lists.

    Prompt alone is *not* an overlap: templated families share a prompt and
    differ in tests.  Identical tests under a reworded prompt *are* an
    overlap -- the held-out check itself has leaked.
    """
    overlaps = []
    held = [(t, _fingerprints(t)) for t in heldout]
    for task in train:
        fp = _fingerprints(task)
        for other, ofp in held:
            for kind in ("id", "content", "prompt_tests", "tests"):
                if fp[kind] and fp[kind] == ofp[kind]:
                    overlaps.append({"type": kind, "train_id": task.get("id"),
                                     "heldout_id": other.get("id")})
                    break
    return {"ok": not overlaps, "train": len(train),
            "heldout": len(heldout), "overlaps": overlaps}


def check_corpus_contamination(heldout, corpus):
    """Scan training-corpus rows (strings or dicts) for held-out material.

    A row is contaminated if it contains a held-out task's normalised
    tests, or its normalised prompt+tests, as a substring.
    """
    overlaps = []
    def corpus_text(row):
        # Raw string values, not JSON: escaping would insert characters
        # (e.g. \n) that break the normalised substring match.
        if isinstance(row, str):
            return row
        if isinstance(row, dict):
            return " ".join(corpus_text(v) for v in row.values())
        if isinstance(row, (list, tuple)):
            return " ".join(corpus_text(v) for v in row)
        return str(row)

    rows = [(i, _normalise(corpus_text(row)))
            for i, row in enumerate(corpus)]
    for task in heldout:
        needles = {"tests": _normalise(task.get("tests")),
                   "prompt_tests": _normalise(task.get("prompt")) + " "
                   + _normalise(task.get("tests"))}
        for i, text in rows:
            for kind, needle in needles.items():
                if needle and needle in text:
                    overlaps.append({"type": kind, "corpus_index": i,
                                     "heldout_id": task.get("id")})
                    break
    return {"ok": not overlaps, "corpus": len(rows),
            "heldout": len(heldout), "overlaps": overlaps}


def assert_no_contamination(train, heldout, corpus=()):
    report = check_contamination(train, heldout)
    if corpus:
        extra = check_corpus_contamination(heldout, corpus)
        report = {"ok": report["ok"] and extra["ok"],
                  "train": report["train"], "heldout": report["heldout"],
                  "corpus": extra["corpus"],
                  "overlaps": report["overlaps"] + extra["overlaps"]}
    if not report["ok"]:
        raise ContaminationError(report)
    return report


# --------------------------------------------------------------------------
# Frozen held-out manifest
# --------------------------------------------------------------------------

def freeze_heldout(heldout, generation=0, suite_seed=None):
    """Freeze a held-out set into a deterministic manifest.

    No timestamp: the same set always freezes to the same manifest hash, so
    a later generation can prove it was scored on the identical suite.
    """
    heldout = list(heldout)
    if not heldout:
        raise ValueError("cannot freeze an empty held-out set")
    _check_task_set(heldout)
    if not _is_int(generation) or not 0 <= generation <= MAX_GENERATION:
        raise ValueError("generation must be an int in range")
    entries = sorted(({"id": t["id"], "tier": t["tier"],
                       "content_hash": task_content_hash(t)}
                      for t in heldout), key=lambda e: e["id"])
    body = {"schema_version": SCHEMA_VERSION, "split": "heldout",
            "frozen": True, "generation": generation,
            "suite_seed": suite_seed, "count": len(entries),
            "tier_counts": tier_counts(heldout), "tasks": entries}
    return {**body, "manifest_hash": sha256_hex(canonical_json(body))}


def verify_frozen_manifest(heldout, manifest):
    """Recompute the manifest from tasks and compare every bound field."""
    errors = []
    if not isinstance(manifest, dict):
        return {"ok": False, "errors": ["manifest must be an object"]}
    if not _HEX64.match(str(manifest.get("manifest_hash", ""))):
        errors.append("manifest_hash missing or malformed")
    try:
        expected = freeze_heldout(heldout,
                                  generation=manifest.get("generation", 0),
                                  suite_seed=manifest.get("suite_seed"))
    except (ValueError, ValidationError) as exc:
        return {"ok": False, "errors": [str(exc)],
                "manifest_hash": manifest.get("manifest_hash")}
    for field in ("schema_version", "split", "frozen", "count",
                  "tier_counts", "tasks", "manifest_hash"):
        if manifest.get(field) != expected[field]:
            errors.append("%s mismatch" % field)
    return {"ok": not errors, "errors": errors,
            "manifest_hash": manifest.get("manifest_hash"),
            "expected_hash": expected["manifest_hash"],
            "count": expected["count"],
            "tier_counts": expected["tier_counts"]}


# --------------------------------------------------------------------------
# Promotion gate: margin + zero regressions, fail-closed
# --------------------------------------------------------------------------

def _normalise_results(results):
    """Accept {id: bool|{pass: bool}} or [{id, pass}]; else None."""
    if isinstance(results, dict):
        items = list(results.items())
    elif isinstance(results, list):
        items = []
        for row in results:
            if not isinstance(row, dict) or "id" not in row:
                return None
            items.append((row["id"], row))
    else:
        return None
    out = {}
    for task_id, value in items:
        passed = value.get("pass") if isinstance(value, dict) else value
        if not isinstance(task_id, str) or not isinstance(passed, bool):
            return None
        if task_id in out:
            return None
        out[task_id] = passed
    return out


def promotion_gate(parent_results, child_results, heldout=None,
                   manifest=None, margin=0.01):
    """PROMOTE only on margin + zero regressions over the frozen ids.

    Any structural problem (id mismatch, manifest mismatch, malformed
    results) is HOLD_PARENT with a named reason, never an exception and
    never a promotion.  An out-of-range margin is a caller bug: ValueError.
    """
    if isinstance(margin, bool) or not isinstance(margin, (int, float)) \
            or not 0 < margin <= 1:
        raise ValueError("margin must be in (0, 1]")
    parent = _normalise_results(parent_results)
    child = _normalise_results(child_results)
    reasons = []
    if parent is None or child is None:
        reasons.append("invalid_results")
        parent, child = parent or {}, child or {}

    expected_ids = None
    tiers = {}
    if heldout is not None:
        tiers = {t["id"]: t["tier"] for t in heldout}
        expected_ids = set(tiers)
    if manifest is not None:
        entries = manifest.get("tasks") if isinstance(manifest, dict) else None
        manifest_ids = {e["id"] for e in entries
                        if isinstance(e, dict) and isinstance(e.get("id"), str)} \
            if isinstance(entries, list) else set()
        if heldout is not None:
            check = verify_frozen_manifest(heldout, manifest)
            if not check["ok"]:
                reasons.append("manifest_mismatch")
        if expected_ids is not None and manifest_ids != expected_ids:
            reasons.append("manifest_mismatch")
        expected_ids = manifest_ids if expected_ids is None else expected_ids
    if not parent or set(parent) != set(child):
        reasons.append("id_mismatch")
    if expected_ids is not None and set(parent) != expected_ids:
        reasons.append("id_mismatch")

    ids = sorted(set(parent) & set(child)
                 & (expected_ids if expected_ids is not None
                    else set(parent)))
    n = len(ids)
    parent_pass = sum(parent[i] for i in ids)
    child_pass = sum(child[i] for i in ids)
    regressions = [i for i in ids if parent[i] and not child[i]]
    if regressions:
        reasons.append("regressions")
    parent_score = parent_pass / n if n else 0.0
    child_score = child_pass / n if n else 0.0
    if n and (child_pass - parent_pass) / n < margin - 1e-12:
        reasons.append("margin_not_met")
    if not n:
        reasons.append("no_tasks")

    tier_report = {}
    for tier in TIERS:
        tier_ids = [i for i in ids if tiers.get(i) == tier]
        if tier_ids:
            tier_report[tier] = {
                "tasks": len(tier_ids),
                "parent_pass": sum(parent[i] for i in tier_ids),
                "child_pass": sum(child[i] for i in tier_ids),
            }
    weighted = None
    if tiers and n:
        total = sum(TIER_WEIGHTS[tiers[i]] for i in ids)
        weighted = {
            "parent": sum(TIER_WEIGHTS[tiers[i]] for i in ids
                          if parent[i]) / total,
            "child": sum(TIER_WEIGHTS[tiers[i]] for i in ids
                         if child[i]) / total,
        }
    reasons = sorted(set(reasons))
    return {"verdict": "HOLD_PARENT" if reasons else "PROMOTE",
            "reasons": reasons, "tasks": n, "margin": margin,
            "parent": parent_score, "child": child_score,
            "parent_pass": parent_pass, "child_pass": child_pass,
            "regressions": regressions, "tiers": tier_report,
            "weighted": weighted,
            "manifest_hash": manifest.get("manifest_hash")
            if isinstance(manifest, dict) else None}


# --------------------------------------------------------------------------
# Self-test / CLI
# --------------------------------------------------------------------------

def self_test():
    checks = {}

    goal = {"schema_version": SCHEMA_VERSION, "proposal_id": "goal-1",
            "kind": "eval_suite", "title": "Harder held-out suite",
            "objective": "Generate tiered eval tasks and freeze the split.",
            "difficulty": "medium", "capabilities": ["generate", "evaluate"],
            "tags": ["coding", "correctness"], "estimated_steps": 4,
            "generation": 0, "proposer": "gen0-model"}
    checks["valid_goal_admitted"] = validate_proposal(goal) == ()
    checks["unknown_key_rejected"] = bool(
        validate_proposal({**goal, "deploy": True}))
    checks["unlisted_capability_rejected"] = bool(validate_proposal(
        {**goal, "capabilities": ["generate", "spend"]}))
    checks["unlisted_kind_rejected"] = bool(
        validate_proposal({**goal, "kind": "workflow_edit"}))
    task_proposal = {"schema_version": SCHEMA_VERSION,
                     "proposal_id": "tasks-1", "kind": "eval_task",
                     "family": "merge_sorted", "difficulty": "hard",
                     "count": 3, "seed": "gen0", "generation": 0,
                     "proposer": "gen0-model"}
    checks["valid_task_admitted"] = validate_proposal(task_proposal) == ()
    checks["tier_mismatch_rejected"] = bool(validate_proposal(
        {**task_proposal, "difficulty": "easy"}))

    suite = generate_eval_suite(
        "self-test", {"easy": 3, "medium": 3, "hard": 3},
        {"easy": 2, "medium": 2, "hard": 2})
    train, heldout = suite["train"], suite["heldout"]
    checks["exact_tier_quotas"] = (
        suite["tier_counts"] == {"train": {"easy": 3, "medium": 3, "hard": 3},
                                 "heldout": {"easy": 2, "medium": 2,
                                             "hard": 2}})
    again = generate_eval_suite(
        "self-test", {"easy": 3, "medium": 3, "hard": 3},
        {"easy": 2, "medium": 2, "hard": 2})
    checks["generation_deterministic"] = (
        [t["id"] for t in again["heldout"]] == [t["id"] for t in heldout]
        and [t["id"] for t in again["train"]] == [t["id"] for t in train])
    checks["split_is_content_pure"] = all(
        split_of(t) == t["split"] for t in train + heldout)
    checks["no_contamination"] = check_contamination(train, heldout)["ok"]
    leaked = [{**heldout[0], "id": "renamed-copy"}]
    checks["leak_detected"] = not check_contamination(leaked, heldout)["ok"]
    checks["corpus_leak_detected"] = not check_corpus_contamination(
        heldout, ["training row: " + heldout[0]["tests"]])["ok"]

    manifest = freeze_heldout(heldout, generation=0, suite_seed="self-test")
    checks["manifest_verifies"] = verify_frozen_manifest(
        list(reversed(heldout)), manifest)["ok"]
    tampered = [{**heldout[0], "tests": heldout[0]["tests"] + "\n# x"}] \
        + heldout[1:]
    checks["manifest_tamper_detected"] = not verify_frozen_manifest(
        tampered, manifest)["ok"]

    ids = [t["id"] for t in heldout]
    parent = {i: n < len(ids) // 2 for n, i in enumerate(ids)}
    child = {i: True for i in ids}
    checks["promotion_on_margin_no_regressions"] = promotion_gate(
        parent, child, heldout=heldout, manifest=manifest,
        margin=0.01)["verdict"] == "PROMOTE"
    checks["equal_scores_hold"] = promotion_gate(
        child, child, heldout=heldout, manifest=manifest,
        margin=0.01)["verdict"] == "HOLD_PARENT"
    regressed = {**child, ids[0]: False}
    checks["regression_holds"] = promotion_gate(
        parent, regressed, heldout=heldout, manifest=manifest,
        margin=0.01)["verdict"] == "HOLD_PARENT"

    return {"ok": all(checks.values()), "checks": checks,
            "schema_version": SCHEMA_VERSION,
            "train": len(train), "heldout": len(heldout),
            "tier_counts": suite["tier_counts"],
            "manifest_hash": manifest["manifest_hash"],
            "suite_hash": sha256_hex(canonical_json({
                "train": sorted(t["content_hash"] for t in train),
                "manifest_hash": manifest["manifest_hash"]}))}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Self-generated goals/tasks + held-out integrity.")
    parser.add_argument("--self-test", action="store_true",
                        help="run deterministic internal checks, print JSON")
    args = parser.parse_args(argv)
    if not args.self_test:
        parser.print_help()
        return 2
    report = self_test()
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
