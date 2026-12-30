#!/usr/bin/env python3
"""Memory consolidation: episodic -> semantic -> training rows (for weights).

Pipeline, plainly:

  episodic log   append-only JSONL, hash-chained (each entry links the
                 previous entry_hash; GENESIS for seq 0), fsync'd append,
                 re-verified before every append/read/consolidation.
  semantic       deterministic rule-based extraction (sentence split,
                 length filter) -- no LLM, no embeddings, no claim of
                 understanding. Candidates dedupe by normalized hash
                 (NFKC, casefold, whitespace collapse, trailing
                 sentence punctuation stripped; internal punctuation is
                 kept so code-like text is not conflated). Duplicates
                 merge provenance instead of multiplying rows.
  salience       bounded [0,1] score from importance, novelty,
                 confidence, |valence|, kind weight and capped support,
                 then exponential decay by age (half-life policy).
  consolidation  one deterministic batch: facts above threshold become
                 training rows (``text`` + sample ``weight`` +
                 provenance + row_hash) under a manifest whose batch_id
                 binds chain head, policy, time and row hashes. This
                 module does NOT train weights; the downstream trainer
                 consumes rows and must verify_batch() first.
  forgetting     logical, not erasure: decayed/expired facts leave the
                 semantic/training set with a recorded reason. The
                 episodic log is never mutated by consolidation --
                 deleting history is a separate human-gated operation
                 that this module deliberately does not implement.

Integrity limits, stated honestly: a hash chain detects edits, gaps,
reordering and truncation of a line, but a wholesale rewrite (or
truncation to an earlier valid prefix) produces a self-consistent
chain. That is detected only against an externally anchored head/length
(expected_head / expected_len), e.g. the head recorded in the generation
ledger -- same caveat as tools/ledger.py and the README.

Pure stdlib. Episode text is data: never executed, never fetched.
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import time
import unicodedata
from dataclasses import dataclass, field

try:
    import fcntl
except ImportError:  # non-Unix: appends still fsync, just unlocked
    fcntl = None

SCHEMA = 1
GENESIS = "GENESIS"
MAX_TEXT = 20_000
MAX_TAGS = 32
_ENTRY_FIELDS = {"schema", "seq", "ts", "kind", "text", "source", "tags",
                 "signals", "prev", "entry_hash"}
_EVENT_FIELDS = {"ts", "kind", "text", "source", "tags", "signals"}
_SIGNAL_RANGES = {"importance": (0.0, 1.0), "novelty": (0.0, 1.0),
                  "confidence": (0.0, 1.0), "valence": (-1.0, 1.0)}
_SIGNAL_DEFAULTS = {"importance": 0.5, "novelty": 0.5,
                    "confidence": 0.5, "valence": 0.0}
_KIND_RE = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")
_TAG_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_HEX64_RE = re.compile(r"[a-f0-9]{64}\Z")
# Corrections/decisions/errors carry more consolidation weight than raw
# observations; unknown kinds get the neutral default, never zero.
KIND_WEIGHTS = {"correction": 1.0, "decision": 0.9, "error": 0.9,
                "outcome": 0.8, "action": 0.6, "observation": 0.4}
_DEFAULT_KIND_WEIGHT = 0.4


class IntegrityError(ValueError):
    """Chain/batch verification failed; caller must refuse the data."""


# ---------------------------------------------------------------- hashing
def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha256(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def normalize_text(text):
    """Conservative normalization for dedupe (see module docstring)."""
    if not isinstance(text, str):
        raise ValueError("text must be str")
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"\s+", " ", text).strip()
    return text.rstrip(".!?;:").strip()


def normalized_hash(text):
    return _sha256(normalize_text(text))


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return _sha256(_canonical(body))


# ------------------------------------------------------------- validation
def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _validate_signals(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or set(raw) - set(_SIGNAL_RANGES):
        raise ValueError(f"signals must be a dict over {sorted(_SIGNAL_RANGES)}")
    out = {}
    for name, (lo, hi) in _SIGNAL_RANGES.items():
        v = raw.get(name, _SIGNAL_DEFAULTS[name])
        if not _is_number(v) or not lo <= v <= hi:
            raise ValueError(f"signal {name} must be in [{lo}, {hi}]")
        out[name] = round(float(v), 6)
    return out


def _validate_event(event):
    """Return the normalized event dict, or raise ValueError."""
    if not isinstance(event, dict) or set(event) - _EVENT_FIELDS:
        raise ValueError(f"event fields must be within {sorted(_EVENT_FIELDS)}")
    ts = event.get("ts")
    if ts is None:
        ts = int(time.time())
    if not _is_int(ts) or ts <= 0:
        raise ValueError("ts must be a positive int (epoch seconds)")
    kind = event.get("kind")
    if not isinstance(kind, str) or not _KIND_RE.match(kind.strip().lower()):
        raise ValueError("kind must be a short lowercase slug")
    text = event.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT \
            or "\x00" in text:
        raise ValueError(f"text must be non-empty, <= {MAX_TEXT} chars, no NUL")
    source = event.get("source")
    if not isinstance(source, str) or not source.strip() \
            or len(source.strip()) > 128 \
            or any(unicodedata.category(c) == "Cc" for c in source):
        raise ValueError("source must be a non-empty string <= 128 chars")
    tags = event.get("tags")
    if tags is None:
        tags = []
    if not isinstance(tags, (list, tuple)) or len(tags) > MAX_TAGS:
        raise ValueError(f"tags must be a list of <= {MAX_TAGS}")
    norm_tags = set()
    for tag in tags:
        if not isinstance(tag, str) or not _TAG_RE.match(tag.strip().lower()):
            raise ValueError(f"invalid tag {tag!r}")
        norm_tags.add(tag.strip().lower())
    return {"ts": ts, "kind": kind.strip().lower(), "text": text.strip(),
            "source": source.strip(), "tags": sorted(norm_tags),
            "signals": _validate_signals(event.get("signals"))}


def verify_entries(entries, expected_head=None, expected_len=None):
    """Verify a full chain from GENESIS; return its head hash.

    Raises IntegrityError on any edit, gap, reorder, non-canonical field,
    ts regression, or anchor mismatch. An empty list verifies to GENESIS
    (in-memory only; an empty *file* is refused by EpisodicLog.load).
    """
    if not isinstance(entries, list):
        raise IntegrityError("entries must be a list")
    prev, prev_ts = GENESIS, 0
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != _ENTRY_FIELDS:
            raise IntegrityError(f"entry {i}: fields must be {sorted(_ENTRY_FIELDS)}")
        if not _is_int(entry["schema"]) or entry["schema"] != SCHEMA \
                or not _is_int(entry["seq"]) or entry["seq"] != i \
                or entry["prev"] != prev:
            raise IntegrityError(f"entry {i}: schema/seq/prev mismatch")
        try:
            norm = _validate_event({k: entry[k] for k in _EVENT_FIELDS})
        except ValueError as exc:
            raise IntegrityError(f"entry {i}: {exc}") from exc
        # Non-canonical stored values (untrimmed text, unsorted tags, ...)
        # are refused even if an attacker recomputed the hash over them.
        if any(entry[k] != norm[k] for k in _EVENT_FIELDS):
            raise IntegrityError(f"entry {i}: non-canonical field values")
        if entry["ts"] < prev_ts:
            raise IntegrityError(f"entry {i}: ts regression")
        if not isinstance(entry["entry_hash"], str) \
                or not _HEX64_RE.match(entry["entry_hash"]) \
                or _entry_hash(entry) != entry["entry_hash"]:
            raise IntegrityError(f"entry {i}: entry_hash mismatch (tamper?)")
        prev, prev_ts = entry["entry_hash"], entry["ts"]
    if expected_len is not None and len(entries) != expected_len:
        raise IntegrityError(
            f"length {len(entries)} != anchored {expected_len} (truncation?)")
    if expected_head is not None and prev != expected_head:
        raise IntegrityError("head != anchored head (rewrite/truncation?)")
    return prev


# ------------------------------------------------------------ episodic log
class EpisodicLog:
    """Append-only hash-chained JSONL log at ``path``."""

    def __init__(self, path):
        self.path = os.fspath(path)

    def load(self, expected_head=None, expected_len=None):
        """Return verified entries; refuse tampered/truncated files."""
        if os.path.islink(self.path):
            raise IntegrityError("episodic log is a symlink; refusing")
        if not os.path.exists(self.path):
            if expected_len not in (None, 0) or \
                    expected_head not in (None, GENESIS):
                raise IntegrityError("log missing but anchor expects entries")
            return []
        with open(self.path, "rb") as fh:
            raw = fh.read()
        if not raw:
            raise IntegrityError("episodic log is empty (truncated?); refusing")
        if not raw.endswith(b"\n"):
            raise IntegrityError("episodic log lacks final newline (truncated?)")
        entries = []
        for n, line in enumerate(raw.decode("utf-8").splitlines(), 1):
            if not line.strip():
                raise IntegrityError(f"line {n}: blank line in log")
            try:
                entries.append(json.loads(line, object_pairs_hook=_no_dupes))
            except ValueError as exc:
                raise IntegrityError(f"line {n}: {exc}") from exc
        verify_entries(entries, expected_head, expected_len)
        return entries

    def verify(self, expected_head=None, expected_len=None):
        entries = self.load(expected_head, expected_len)
        head = entries[-1]["entry_hash"] if entries else GENESIS
        return {"ok": True, "entries": len(entries), "head": head}

    def append(self, event):
        """Validate, chain and fsync one episode; return the stored entry.

        Refuses to append onto a tampered chain or with a ts earlier than
        the current head (backdating would rewrite apparent history).
        """
        norm = _validate_event(event)
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        lock_fd = os.open(parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            if fcntl is not None:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
            entries = self.load()  # tamper refusal before extending chain
            if entries and norm["ts"] < entries[-1]["ts"]:
                raise ValueError("ts earlier than chain head; refusing backdate")
            entry = {"schema": SCHEMA, "seq": len(entries), **norm,
                     "prev": entries[-1]["entry_hash"] if entries else GENESIS}
            entry["entry_hash"] = _entry_hash(entry)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True,
                                    ensure_ascii=False) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            return dict(entry)
        finally:
            os.close(lock_fd)


def _no_dupes(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


# -------------------------------------------------------- semantic layer
@dataclass
class SemanticFact:
    text: str
    normalized_hash: str
    support_count: int
    sources: list
    kinds: list
    tags: list
    first_ts: int
    last_ts: int
    episode_hashes: list
    episode_seqs: list
    importance: float
    novelty: float
    confidence: float
    valence: float

    def to_dict(self):
        return {"text": self.text, "normalized_hash": self.normalized_hash,
                "support_count": self.support_count, "sources": self.sources,
                "kinds": self.kinds, "tags": self.tags,
                "first_ts": self.first_ts, "last_ts": self.last_ts,
                "episode_hashes": self.episode_hashes,
                "episode_seqs": self.episode_seqs,
                "importance": self.importance, "novelty": self.novelty,
                "confidence": self.confidence, "valence": self.valence}


def _sentences(text):
    out = []
    for line in text.splitlines():
        for part in re.split(r"(?<=[.!?])\s+", line.strip()):
            part = part.strip()
            norm = normalize_text(part)
            if len(norm) >= 12 and len(norm.split()) >= 3:
                out.append(part.rstrip(".!?;:").strip())
    return out


def _extract(entries):
    """Return (facts, candidate_count). Entries must already be verified."""
    acc, candidates = {}, 0
    for entry in entries:
        for sentence in _sentences(entry["text"]):
            candidates += 1
            key = normalized_hash(sentence)
            sig = entry["signals"]
            slot = acc.get(key)
            if slot is None:
                slot = acc[key] = {
                    "text": sentence, "rep_key": None, "support": 0,
                    "sources": set(), "kinds": set(), "tags": set(),
                    "first_ts": entry["ts"], "last_ts": entry["ts"],
                    "hashes": [], "seqs": [], "importance": 0.0,
                    "novelty": 0.0, "confidence_sum": 0.0, "valence": 0.0}
            slot["support"] += 1
            slot["sources"].add(entry["source"])
            slot["kinds"].add(entry["kind"])
            slot["tags"].update(entry["tags"])
            slot["first_ts"] = min(slot["first_ts"], entry["ts"])
            slot["last_ts"] = max(slot["last_ts"], entry["ts"])
            if entry["entry_hash"] not in slot["hashes"]:
                slot["hashes"].append(entry["entry_hash"])
                slot["seqs"].append(entry["seq"])
            # Representative wording: most important/confident occurrence,
            # earliest seq wins ties -- deterministic across runs.
            rep_key = (sig["importance"], sig["confidence"], -entry["seq"])
            if slot["rep_key"] is None or rep_key > slot["rep_key"]:
                slot["rep_key"], slot["text"] = rep_key, sentence
            slot["importance"] = max(slot["importance"], sig["importance"])
            slot["novelty"] = max(slot["novelty"], sig["novelty"])
            slot["confidence_sum"] += sig["confidence"]
            # Strongest valence wins: a mean would cancel a strong
            # negative correction against a later positive outcome.
            if abs(sig["valence"]) > abs(slot["valence"]):
                slot["valence"] = sig["valence"]
    facts = [SemanticFact(
        text=s["text"], normalized_hash=key, support_count=s["support"],
        sources=sorted(s["sources"]), kinds=sorted(s["kinds"]),
        tags=sorted(s["tags"]), first_ts=s["first_ts"], last_ts=s["last_ts"],
        episode_hashes=s["hashes"], episode_seqs=s["seqs"],
        importance=round(s["importance"], 6), novelty=round(s["novelty"], 6),
        confidence=round(s["confidence_sum"] / s["support"], 6),
        valence=round(s["valence"], 6))
        for key, s in acc.items()]
    facts.sort(key=lambda f: f.normalized_hash)
    return facts, candidates


def extract_semantics(entries, expected_head=None, expected_len=None):
    """Verify the chain, then extract deduped semantic facts."""
    verify_entries(entries, expected_head, expected_len)
    return _extract(entries)[0]


def decay_factor(age_seconds, half_life_seconds):
    if half_life_seconds <= 0:
        raise ValueError("half_life_seconds must be > 0")
    return 0.5 ** (max(0, age_seconds) / half_life_seconds)


def score_fact(fact, now, half_life_seconds):
    """Return (decayed_salience, base_salience, breakdown), all in [0,1].

    base = .30 importance + .15 novelty + .15 confidence
         + .15 |valence| + .10 kind + .15 support (log-capped at 8)
    decayed = base * 0.5 ** (age / half_life), age from last support.
    """
    support = min(1.0, math.log1p(fact.support_count) / math.log1p(8))
    kind = max((KIND_WEIGHTS.get(k, _DEFAULT_KIND_WEIGHT)
                for k in fact.kinds), default=_DEFAULT_KIND_WEIGHT)
    parts = {"importance": 0.30 * fact.importance,
             "novelty": 0.15 * fact.novelty,
             "confidence": 0.15 * fact.confidence,
             "valence": 0.15 * abs(fact.valence),
             "kind": 0.10 * kind, "support": 0.15 * support}
    base = min(1.0, max(0.0, sum(parts.values())))
    age = max(0, now - fact.last_ts)
    factor = decay_factor(age, half_life_seconds)
    breakdown = {k: round(v, 6) for k, v in parts.items()}
    breakdown.update({"age_seconds": age, "decay_factor": round(factor, 6)})
    return base * factor, base, breakdown


# ---------------------------------------------------------- consolidation
@dataclass(frozen=True)
class ConsolidationPolicy:
    min_salience: float = 0.35        # decayed salience to enter training
    forget_below: float = 0.15        # decayed salience to forget (logical)
    half_life_seconds: int = 30 * 86_400
    max_rows: int = 1000              # batch cap; overflow is deferred
    min_support: int = 1
    max_age_seconds: int = None       # hard expiry regardless of salience
    pinned_tags: tuple = ("critical", "pinned")
    pinned_importance: float = 0.95   # >= this is never forgotten

    def __post_init__(self):
        for name in ("min_salience", "forget_below", "pinned_importance"):
            v = getattr(self, name)
            if not _is_number(v) or not 0.0 <= v <= 1.0:
                raise ValueError(f"{name} must be in [0, 1]")
        if self.forget_below > self.min_salience:
            raise ValueError("forget_below must be <= min_salience")
        if not _is_int(self.half_life_seconds) or self.half_life_seconds <= 0:
            raise ValueError("half_life_seconds must be a positive int")
        if not _is_int(self.max_rows) or self.max_rows <= 0:
            raise ValueError("max_rows must be a positive int")
        if not _is_int(self.min_support) or self.min_support <= 0:
            raise ValueError("min_support must be a positive int")
        if self.max_age_seconds is not None and (
                not _is_int(self.max_age_seconds) or self.max_age_seconds <= 0):
            raise ValueError("max_age_seconds must be a positive int or None")
        tags = tuple(sorted({t.strip().lower() for t in self.pinned_tags}))
        if any(not _TAG_RE.match(t) for t in tags):
            raise ValueError("pinned_tags must be valid tags")
        object.__setattr__(self, "pinned_tags", tags)

    def to_dict(self):
        return {"min_salience": self.min_salience,
                "forget_below": self.forget_below,
                "half_life_seconds": self.half_life_seconds,
                "max_rows": self.max_rows, "min_support": self.min_support,
                "max_age_seconds": self.max_age_seconds,
                "pinned_tags": list(self.pinned_tags),
                "pinned_importance": self.pinned_importance}


@dataclass
class ConsolidationResult:
    rows: list
    manifest: dict
    retained: list = field(default_factory=list)    # kept, not trained
    forgotten: list = field(default_factory=list)   # logically forgotten

    def to_dict(self):
        return {"manifest": self.manifest, "rows": self.rows,
                "retained": self.retained, "forgotten": self.forgotten}


def _fact_record(fact, decayed, base, breakdown, reason):
    rec = fact.to_dict()
    rec.update({"salience": round(decayed, 6), "base_salience": round(base, 6),
                "score_breakdown": breakdown, "reason": reason})
    return rec


def consolidate(entries, now, policy=None, expected_head=None,
                expected_len=None):
    """Verify chain, extract/dedupe/score, emit one training batch.

    Deterministic for identical (entries, now, policy). Refuses tampered
    input (IntegrityError) rather than training on it. Pinned facts
    (pinned tag or importance >= pinned_importance) are never forgotten
    and bypass min_salience/min_support; everything else partitions into
    training rows / retained (below threshold, unsupported, or over the
    batch cap) / forgotten (expired or decayed below forget_below).
    """
    policy = policy or ConsolidationPolicy()
    if not _is_int(now) or now <= 0:
        raise ValueError("now must be a positive int (epoch seconds)")
    head = verify_entries(entries, expected_head, expected_len)
    if entries and now < entries[-1]["ts"]:
        raise ValueError("now is earlier than chain head ts")
    facts, candidates = _extract(entries)
    pinned_tags = set(policy.pinned_tags)
    scored, retained, forgotten = [], [], []
    for fact in facts:
        decayed, base, breakdown = score_fact(fact, now,
                                              policy.half_life_seconds)
        pinned = bool(pinned_tags & set(fact.tags)) \
            or fact.importance >= policy.pinned_importance
        age = now - fact.last_ts
        if not pinned and policy.max_age_seconds is not None \
                and age > policy.max_age_seconds:
            forgotten.append((decayed, fact,
                              _fact_record(fact, decayed, base, breakdown,
                                           "expired_max_age")))
        elif not pinned and decayed < policy.forget_below:
            forgotten.append((decayed, fact,
                              _fact_record(fact, decayed, base, breakdown,
                                           "decayed_below_forget_threshold")))
        elif not pinned and fact.support_count < policy.min_support:
            retained.append((decayed, fact,
                             _fact_record(fact, decayed, base, breakdown,
                                          "insufficient_support")))
        elif not pinned and decayed < policy.min_salience:
            retained.append((decayed, fact,
                             _fact_record(fact, decayed, base, breakdown,
                                          "below_min_salience")))
        else:
            scored.append((decayed, base, breakdown, fact))
    scored.sort(key=lambda t: (-t[0], t[3].normalized_hash))
    rows = []
    for decayed, base, breakdown, fact in scored[:policy.max_rows]:
        row = {"id": f"mem-{fact.normalized_hash[:16]}", "text": fact.text,
               "normalized_hash": fact.normalized_hash,
               "salience": round(decayed, 6),
               "base_salience": round(base, 6),
               "weight": round(0.25 + 0.75 * decayed, 6),
               "support_count": fact.support_count,
               "provenance": {
                   "chain_head": head, "episode_hashes": fact.episode_hashes,
                   "episode_seqs": fact.episode_seqs, "sources": fact.sources,
                   "kinds": fact.kinds, "tags": fact.tags,
                   "first_ts": fact.first_ts, "last_ts": fact.last_ts,
                   "score_breakdown": breakdown}}
        row["row_hash"] = _sha256(_canonical(row))
        rows.append(row)
    for decayed, base, breakdown, fact in scored[policy.max_rows:]:
        retained.append((decayed, fact,
                         _fact_record(fact, decayed, base, breakdown,
                                      "batch_cap_deferred")))
    retained = [r for _, _, r in sorted(
        retained, key=lambda t: (-t[0], t[1].normalized_hash))]
    forgotten = [r for _, _, r in sorted(
        forgotten, key=lambda t: (-t[0], t[1].normalized_hash))]
    policy_dict = policy.to_dict()
    manifest = {"schema": SCHEMA, "created_ts": now, "chain_head": head,
                "chain_entries": len(entries), "policy": policy_dict,
                "policy_hash": _sha256(_canonical(policy_dict)),
                "counts": {"episodes": len(entries),
                           "semantic_candidates": candidates,
                           "semantic_facts": len(facts),
                           "duplicates_merged": candidates - len(facts),
                           "training_rows": len(rows),
                           "retained": len(retained),
                           "forgotten": len(forgotten)},
                "row_hashes": [r["row_hash"] for r in rows]}
    manifest["batch_id"] = _sha256(_canonical({
        "chain_head": head, "created_ts": now, "policy": policy_dict,
        "row_hashes": manifest["row_hashes"]}))
    return ConsolidationResult(rows=rows, manifest=manifest,
                               retained=retained, forgotten=forgotten)


_ROW_FIELDS = {"id", "text", "normalized_hash", "salience", "base_salience",
               "weight", "support_count", "provenance", "row_hash"}


def verify_training_rows(rows):
    """Refuse (IntegrityError) any tampered/duplicated training row."""
    if not isinstance(rows, list):
        raise IntegrityError("rows must be a list")
    seen = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != _ROW_FIELDS:
            raise IntegrityError(f"row {i}: fields must be {sorted(_ROW_FIELDS)}")
        body = {k: v for k, v in row.items() if k != "row_hash"}
        if row["row_hash"] != _sha256(_canonical(body)):
            raise IntegrityError(f"row {i}: row_hash mismatch (tamper?)")
        if not isinstance(row["text"], str) \
                or row["normalized_hash"] != normalized_hash(row["text"]) \
                or row["id"] != f"mem-{row['normalized_hash'][:16]}":
            raise IntegrityError(f"row {i}: id/normalized_hash mismatch")
        if row["normalized_hash"] in seen:
            raise IntegrityError(f"row {i}: duplicate normalized_hash")
        seen.add(row["normalized_hash"])
        if not _is_number(row["salience"]) or not 0.0 <= row["salience"] <= 1.0 \
                or not _is_number(row["weight"]) \
                or abs(row["weight"] - (0.25 + 0.75 * row["salience"])) > 1e-6:
            raise IntegrityError(f"row {i}: salience/weight inconsistent")
        prov = row["provenance"]
        if not isinstance(prov, dict) \
                or not isinstance(prov.get("episode_hashes"), list) \
                or not prov["episode_hashes"] \
                or len(set(prov["episode_hashes"])) != len(prov["episode_hashes"]) \
                or any(not isinstance(h, str) or not _HEX64_RE.match(h)
                       for h in prov["episode_hashes"]):
            raise IntegrityError(f"row {i}: provenance episode_hashes invalid")
    return True


def verify_batch(batch):
    """Verify a ConsolidationResult.to_dict() before it reaches training."""
    if not isinstance(batch, dict) or set(batch) != {
            "manifest", "rows", "retained", "forgotten"}:
        raise IntegrityError("batch must have manifest/rows/retained/forgotten")
    manifest, rows = batch["manifest"], batch["rows"]
    verify_training_rows(rows)
    if manifest.get("row_hashes") != [r["row_hash"] for r in rows] \
            or manifest.get("counts", {}).get("training_rows") != len(rows):
        raise IntegrityError("manifest row_hashes/count mismatch")
    if manifest.get("policy_hash") != _sha256(_canonical(manifest["policy"])):
        raise IntegrityError("manifest policy_hash mismatch")
    expect = _sha256(_canonical({
        "chain_head": manifest["chain_head"],
        "created_ts": manifest["created_ts"], "policy": manifest["policy"],
        "row_hashes": manifest["row_hashes"]}))
    if manifest.get("batch_id") != expect:
        raise IntegrityError("manifest batch_id mismatch (tamper?)")
    if any(r["provenance"]["chain_head"] != manifest["chain_head"]
           for r in rows):
        raise IntegrityError("row provenance chain_head != manifest head")
    return True


# -------------------------------------------------------------------- CLI
def self_test():
    base = 1_700_000_000
    with tempfile.TemporaryDirectory() as td:
        log = EpisodicLog(os.path.join(td, "episodic.jsonl"))
        log.append({"ts": base, "kind": "observation", "source": "self-test",
                    "text": "A transient scratch note about nothing durable.",
                    "signals": {"importance": 0.05, "novelty": 0.1,
                                "confidence": 0.4, "valence": 0.0}})
        log.append({"ts": base + 10, "kind": "correction", "source": "self-test",
                    "text": "The ledger head must be anchored outside the chain.",
                    "tags": ["ledger"],
                    "signals": {"importance": 0.9, "novelty": 0.8,
                                "confidence": 0.95, "valence": -0.6}})
        log.append({"ts": base + 20, "kind": "outcome", "source": "self-test",
                    "text": "the  ledger head must be anchored outside the chain",
                    "signals": {"importance": 0.85, "novelty": 0.3,
                                "confidence": 0.9, "valence": 0.5}})
        log.append({"ts": base + 30, "kind": "decision", "source": "self-test",
                    "text": "Adapter GGUF ships instead of a merged base model.",
                    "tags": ["pinned"],
                    "signals": {"importance": 0.8, "novelty": 0.7,
                                "confidence": 0.9, "valence": 0.4}})
        now = base + 20 * 86_400  # decayed, inside the 30-day half-life
        entries = log.load()
        assert log.verify()["entries"] == 4
        result = consolidate(entries, now=now)
        assert verify_batch(result.to_dict())
        # Repeated fact deduped to one row with both episodes as provenance.
        merged = [r for r in result.rows if r["support_count"] == 2]
        assert len(merged) == 1, result.rows
        assert merged[0]["provenance"]["episode_seqs"] == [1, 2]
        assert result.manifest["counts"]["duplicates_merged"] == 1
        # Pinned decision is trained; stale low-value note is forgotten.
        assert any("Adapter GGUF" in r["text"] for r in result.rows)
        assert any("transient scratch" in f["text"]
                   for f in result.forgotten), result.forgotten
        # Determinism: same inputs -> identical batch.
        again = consolidate(entries, now=now)
        assert again.manifest["batch_id"] == result.manifest["batch_id"]
        # Tamper refusal: edited text breaks the chain everywhere.
        raw = open(log.path).read().replace("anchored", "trusted ")
        open(log.path, "w").write(raw)
        for fn in (log.load, lambda: log.append(
                {"ts": now, "kind": "observation", "source": "self-test",
                 "text": "Appending onto a tampered chain must refuse."})):
            try:
                fn()
            except IntegrityError:
                pass
            else:
                raise AssertionError("tampered chain was not refused")
    print(json.dumps({"self_test": "PASS", "episodes": 4,
                      "training_rows": len(result.rows),
                      "forgotten": len(result.forgotten),
                      "batch_id": result.manifest["batch_id"]},
                     sort_keys=True))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    for name in ("append", "verify", "consolidate"):
        p = sub.add_parser(name)
        p.add_argument("--log", required=True)
        if name == "append":
            p.add_argument("--kind", required=True)
            p.add_argument("--text", required=True)
            p.add_argument("--source", required=True)
            p.add_argument("--ts", type=int)
            p.add_argument("--tag", action="append", default=[])
            for sig in _SIGNAL_RANGES:
                p.add_argument(f"--{sig}", type=float)
        elif name == "verify":
            p.add_argument("--expected-head")
            p.add_argument("--expected-len", type=int)
        else:
            p.add_argument("--now", type=int)
            p.add_argument("--min-salience", type=float, default=0.35)
            p.add_argument("--half-life-days", type=float, default=30.0)
            p.add_argument("--max-rows", type=int, default=1000)
            p.add_argument("--expected-head")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.cmd:
        parser.print_help()
        return 2
    log = EpisodicLog(args.log)
    try:
        if args.cmd == "append":
            signals = {s: getattr(args, s) for s in _SIGNAL_RANGES
                       if getattr(args, s) is not None}
            entry = log.append({"ts": args.ts, "kind": args.kind,
                                "text": args.text, "source": args.source,
                                "tags": args.tag, "signals": signals})
            print(json.dumps(entry, sort_keys=True))
        elif args.cmd == "verify":
            print(json.dumps(log.verify(args.expected_head,
                                        args.expected_len), sort_keys=True))
        else:
            policy = ConsolidationPolicy(
                min_salience=args.min_salience,
                half_life_seconds=int(args.half_life_days * 86_400),
                max_rows=args.max_rows)
            result = consolidate(log.load(args.expected_head),
                                 now=args.now or int(time.time()),
                                 policy=policy)
            print(json.dumps(result.to_dict(), sort_keys=True))
    except (IntegrityError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
