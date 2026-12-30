#!/usr/bin/env python3
"""Tests for memory_consolidation. Run: python3 -m unittest -v \
    test_memory_consolidation  (from this directory, or by path)."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import memory_consolidation as mc

BASE = 1_700_000_000
DAY = 86_400
HIGH = {"importance": 0.9, "novelty": 0.8, "confidence": 0.95, "valence": -0.6}
LOW = {"importance": 0.05, "novelty": 0.1, "confidence": 0.4, "valence": 0.0}


def ev(offset, text, kind="observation", source="test", tags=None, signals=None):
    return {"ts": BASE + offset, "kind": kind, "text": text, "source": source,
            "tags": tags or [], "signals": signals or {}}


def fact(**kw):
    base = dict(text="The ledger head is anchored externally",
                normalized_hash="a" * 64, support_count=1, sources=["t"],
                kinds=["observation"], tags=[], first_ts=BASE, last_ts=BASE,
                episode_hashes=["b" * 64], episode_seqs=[0], importance=0.5,
                novelty=0.5, confidence=0.5, valence=0.0)
    base.update(kw)
    return mc.SemanticFact(**base)


class LogCase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.path = os.path.join(self.td.name, "episodic.jsonl")
        self.log = mc.EpisodicLog(self.path)

    def add(self, *events):
        return [self.log.append(e) for e in events]


class TestEpisodicLog(LogCase):
    def test_append_chain_verify_reload(self):
        a, b = self.add(ev(0, "First durable fact about the fleet ledger."),
                        ev(10, "Second durable fact about adapter weights."))
        self.assertEqual((a["seq"], a["prev"]), (0, mc.GENESIS))
        self.assertEqual((b["seq"], b["prev"]), (1, a["entry_hash"]))
        self.assertEqual(self.log.verify(),
                         {"ok": True, "entries": 2, "head": b["entry_hash"]})
        self.assertEqual(mc.EpisodicLog(self.path).load(), [a, b])
        self.assertEqual(mc.verify_entries([a, b]), b["entry_hash"])

    def test_missing_log_is_empty_but_anchored_missing_refuses(self):
        self.assertEqual(self.log.load(), [])
        self.assertEqual(self.log.verify()["head"], mc.GENESIS)
        with self.assertRaises(mc.IntegrityError):
            self.log.load(expected_len=1)

    def test_event_validation(self):
        bad = [ev(0, "   "), ev(0, "x" * (mc.MAX_TEXT + 1)),
               {**ev(0, "Valid text here now."), "ts": True},
               {**ev(0, "Valid text here now."), "ts": 0},
               ev(0, "Valid text here now.", signals={"importance": 1.5}),
               ev(0, "Valid text here now.", signals={"valence": -2}),
               ev(0, "Valid text here now.", signals={"bogus": 0.5}),
               ev(0, "Valid text here now.", tags=["bad tag!"]),
               ev(0, "Valid text here now.", kind="Bad Kind!"),
               {**ev(0, "Valid text here now."), "extra": 1}]
        for event in bad:
            with self.assertRaises(ValueError, msg=str(event)[:80]):
                self.log.append(event)
        self.assertFalse(os.path.exists(self.path))

    def test_backdating_refused(self):
        self.add(ev(100, "A fact recorded at the later timestamp."))
        with self.assertRaises(ValueError):
            self.log.append(ev(50, "A backdated fact must be refused."))

    def test_tampered_text_refused_everywhere(self):
        entries = self.add(ev(0, "The ledger head is anchored externally."),
                           ev(10, "Adapter weights ship as a small GGUF."))
        Path(self.path).write_text(
            Path(self.path).read_text().replace("anchored", "trusted "))
        with self.assertRaises(mc.IntegrityError):
            self.log.load()
        with self.assertRaises(mc.IntegrityError):
            self.log.append(ev(20, "Appending onto tamper must refuse."))
        forged = copy.deepcopy(entries)
        forged[0]["text"] = "The ledger head is trusted internally."
        with self.assertRaises(mc.IntegrityError):
            mc.consolidate(forged, now=BASE + DAY)

    def test_recomputed_hash_still_breaks_next_link(self):
        entries = self.add(ev(0, "The ledger head is anchored externally."),
                           ev(10, "Adapter weights ship as a small GGUF."))
        forged = copy.deepcopy(entries)
        forged[0]["text"] = "The ledger head is trusted internally."
        body = {k: v for k, v in forged[0].items() if k != "entry_hash"}
        forged[0]["entry_hash"] = hashlib.sha256(json.dumps(
            body, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode()).hexdigest()
        with self.assertRaises(mc.IntegrityError):  # entry 1 prev mismatch
            mc.verify_entries(forged)

    def test_recomputed_hash_with_invalid_fields_refused(self):
        (entry,) = self.add(ev(0, "The ledger head is anchored externally."))
        forged = copy.deepcopy(entry)
        forged["signals"]["importance"] = 9.0
        body = {k: v for k, v in forged.items() if k != "entry_hash"}
        forged["entry_hash"] = hashlib.sha256(json.dumps(
            body, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode()).hexdigest()
        with self.assertRaises(mc.IntegrityError):
            mc.verify_entries([forged])

    def test_truncated_empty_duplicate_and_symlink_refused(self):
        self.add(ev(0, "The ledger head is anchored externally."))
        raw = Path(self.path).read_bytes()
        for payload in (raw[:-5], b"", raw + b"\n",
                        b'{"a":1,"a":2}\n', b"not json\n"):
            Path(self.path).write_bytes(payload)
            with self.assertRaises(mc.IntegrityError, msg=repr(payload[:30])):
                self.log.load()
        Path(self.path).write_bytes(raw)
        link = os.path.join(self.td.name, "link.jsonl")
        os.symlink(self.path, link)
        with self.assertRaises(mc.IntegrityError):
            mc.EpisodicLog(link).load()

    def test_anchor_detects_truncation_to_valid_prefix(self):
        entries = self.add(ev(0, "The ledger head is anchored externally."),
                           ev(10, "Adapter weights ship as a small GGUF."))
        # Documented limit: a valid prefix verifies without an anchor...
        self.assertEqual(mc.verify_entries(entries[:1]),
                         entries[0]["entry_hash"])
        # ...and is refused against the externally anchored head/length.
        with self.assertRaises(mc.IntegrityError):
            mc.verify_entries(entries[:1],
                              expected_head=entries[1]["entry_hash"])
        with self.assertRaises(mc.IntegrityError):
            mc.verify_entries(entries[:1], expected_len=2)

    def test_slice_is_not_a_chain(self):
        entries = self.add(ev(0, "The ledger head is anchored externally."),
                           ev(10, "Adapter weights ship as a small GGUF."))
        with self.assertRaises(mc.IntegrityError):
            mc.consolidate(entries[1:], now=BASE + DAY)


class TestSemantic(LogCase):
    def test_normalization_dedupe_variants(self):
        self.assertEqual(mc.normalized_hash("The  Ledger VERIFIES."),
                         mc.normalized_hash("the ledger verifies"))
        self.assertEqual(mc.normalized_hash("Ｌedger verifies the chain!"),
                         mc.normalized_hash("ledger verifies the chain"))
        # Internal punctuation is kept: code-like text is not conflated.
        self.assertNotEqual(mc.normalized_hash("add(a, b) returns sum"),
                            mc.normalized_hash("add(a b) returns sum"))

    def test_extraction_merges_provenance_and_filters_short(self):
        entries = self.add(
            ev(0, "Ok. The ledger head is anchored externally. Short.",
               kind="correction", source="alpha", tags=["ledger"],
               signals=HIGH),
            ev(10, "the ledger head is anchored externally",
               kind="outcome", source="beta", tags=["audit"],
               signals={**HIGH, "importance": 0.7, "valence": 0.9}))
        facts = mc.extract_semantics(entries)
        self.assertEqual(len(facts), 1)
        f = facts[0]
        self.assertEqual(f.support_count, 2)
        self.assertEqual(f.sources, ["alpha", "beta"])
        self.assertEqual(f.kinds, ["correction", "outcome"])
        self.assertEqual(f.tags, ["audit", "ledger"])
        self.assertEqual(f.episode_seqs, [0, 1])
        self.assertEqual(f.episode_hashes,
                         [e["entry_hash"] for e in entries])
        self.assertEqual(f.text, "The ledger head is anchored externally")
        self.assertEqual(f.valence, 0.9)  # strongest, not cancelling mean
        self.assertEqual((f.first_ts, f.last_ts), (BASE, BASE + 10))


class TestSalience(unittest.TestCase):
    def test_ordering_support_decay_and_bounds(self):
        now = BASE
        high = fact(kinds=["correction"], importance=0.9, novelty=0.8,
                    confidence=0.95, valence=-0.6)
        low = fact(importance=0.05, novelty=0.1, confidence=0.4)
        self.assertGreater(mc.score_fact(high, now, 30 * DAY)[0],
                           mc.score_fact(low, now, 30 * DAY)[0])
        supported = fact(support_count=8)
        self.assertGreater(mc.score_fact(supported, now, 30 * DAY)[1],
                           mc.score_fact(fact(), now, 30 * DAY)[1])
        decayed, base, breakdown = mc.score_fact(
            high, BASE + 30 * DAY, 30 * DAY)
        self.assertAlmostEqual(decayed, base / 2, places=9)
        self.assertAlmostEqual(breakdown["decay_factor"], 0.5, places=9)
        ceiling = fact(kinds=["correction"], importance=1, novelty=1,
                       confidence=1, valence=1, support_count=100)
        self.assertLessEqual(mc.score_fact(ceiling, now, DAY)[1], 1.0)
        self.assertGreaterEqual(mc.score_fact(low, now + 999 * DAY, DAY)[0], 0)


class TestConsolidation(LogCase):
    def _seed(self):
        return self.add(
            ev(0, "A transient scratch note about nothing durable.",
               signals=LOW),
            ev(10, "The ledger head must be anchored outside the chain.",
               kind="correction", tags=["ledger"], signals=HIGH),
            ev(20, "the ledger head must be anchored outside the chain",
               kind="outcome", signals={**HIGH, "importance": 0.85}))

    def test_batch_rows_provenance_determinism(self):
        entries = self._seed()
        result = mc.consolidate(entries, now=BASE + 20 * DAY)
        self.assertTrue(mc.verify_batch(result.to_dict()))
        self.assertEqual(len(result.rows), 1)
        row = result.rows[0]
        self.assertEqual(row["support_count"], 2)
        self.assertEqual(row["provenance"]["episode_seqs"], [1, 2])
        self.assertEqual(row["provenance"]["chain_head"],
                         entries[-1]["entry_hash"])
        self.assertAlmostEqual(row["weight"], 0.25 + 0.75 * row["salience"],
                               places=6)
        counts = result.manifest["counts"]
        self.assertEqual((counts["episodes"], counts["semantic_facts"],
                          counts["duplicates_merged"],
                          counts["training_rows"]), (3, 2, 1, 1))
        self.assertEqual([f["reason"] for f in result.forgotten],
                         ["decayed_below_forget_threshold"])
        again = mc.consolidate(entries, now=BASE + 20 * DAY)
        self.assertEqual(again.to_dict(), result.to_dict())

    def test_empty_batch_and_now_before_head(self):
        result = mc.consolidate([], now=BASE)
        self.assertEqual(result.rows, [])
        self.assertTrue(mc.verify_batch(result.to_dict()))
        entries = self._seed()
        with self.assertRaises(ValueError):
            mc.consolidate(entries, now=BASE + 5)

    def test_partition_retained_forgotten_expired_pinned(self):
        entries = self.add(
            ev(0, "An old pinned decision that must never be forgotten.",
               kind="decision", tags=["pinned"], signals=LOW),
            ev(10, "A moderately useful fact about runner shard layout.",
               signals={"importance": 0.5, "novelty": 0.5,
                        "confidence": 0.5, "valence": 0.0}),
            ev(20, "A critical correction about anchoring the ledger head.",
               kind="correction",
               signals={**HIGH, "importance": 0.99}))
        policy = mc.ConsolidationPolicy(max_age_seconds=90 * DAY)
        result = mc.consolidate(entries, now=BASE + 365 * DAY, policy=policy)
        texts = [r["text"] for r in result.rows]
        self.assertTrue(any("pinned decision" in t for t in texts), texts)
        self.assertTrue(any("critical correction" in t for t in texts), texts)
        self.assertEqual([f["reason"] for f in result.forgotten],
                         ["expired_max_age"])
        self.assertTrue(mc.verify_batch(result.to_dict()))

    def test_below_threshold_and_insufficient_support_retained(self):
        entries = self.add(ev(
            0, "A moderately useful fact about runner shard layout.",
            signals={"importance": 0.3, "novelty": 0.3,
                     "confidence": 0.4, "valence": 0.0}))
        result = mc.consolidate(entries, now=BASE + DAY)
        self.assertEqual(result.rows, [])
        self.assertEqual([r["reason"] for r in result.retained],
                         ["below_min_salience"])
        strict = mc.ConsolidationPolicy(min_support=2, min_salience=0.0,
                                        forget_below=0.0)
        result = mc.consolidate(entries, now=BASE + DAY, policy=strict)
        self.assertEqual([r["reason"] for r in result.retained],
                         ["insufficient_support"])

    def test_batch_cap_defers_not_forgets(self):
        entries = self.add(
            ev(0, "First critical fact about anchoring the ledger head.",
               kind="correction", signals=HIGH),
            ev(10, "Second critical fact about shipping adapter weights.",
               kind="correction", signals=HIGH))
        result = mc.consolidate(
            entries, now=BASE + DAY,
            policy=mc.ConsolidationPolicy(max_rows=1))
        self.assertEqual(len(result.rows), 1)
        self.assertEqual([r["reason"] for r in result.retained],
                         ["batch_cap_deferred"])
        self.assertEqual(result.forgotten, [])

    def test_policy_validation(self):
        for kw in ({"min_salience": 1.5}, {"forget_below": 0.9},
                   {"half_life_seconds": 0}, {"max_rows": 0},
                   {"min_support": 0}, {"max_age_seconds": -1},
                   {"pinned_tags": ("bad tag!",)}):
            with self.assertRaises(ValueError, msg=str(kw)):
                mc.ConsolidationPolicy(**kw)

    def test_verify_batch_refuses_tamper_and_duplicates(self):
        result = mc.consolidate(self._seed(), now=BASE + 20 * DAY)
        batch = result.to_dict()
        for mutate in (
                lambda b: b["rows"][0].update(text="Forged training text."),
                lambda b: b["manifest"].update(batch_id="0" * 64),
                lambda b: b["rows"].append(dict(b["rows"][0])),
                lambda b: b["manifest"]["counts"].update(training_rows=9)):
            forged = copy.deepcopy(batch)
            mutate(forged)
            with self.assertRaises(mc.IntegrityError):
                mc.verify_batch(forged)


class TestCLI(LogCase):
    def run_cli(self, *args):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run(
            [sys.executable,
             str(Path(__file__).resolve().parent / "memory_consolidation.py"),
             *args], capture_output=True, text=True, cwd=self.td.name,
            env=env, timeout=60)

    def test_self_test(self):
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["self_test"], "PASS")

    def test_append_verify_consolidate_roundtrip_and_tamper_exit(self):
        proc = self.run_cli(
            "append", "--log", self.path, "--kind", "correction",
            "--source", "cli", "--ts", str(BASE), "--importance", "0.9",
            "--confidence", "0.95",
            "--text", "The ledger head must be anchored outside the chain.")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self.run_cli("verify", "--log", self.path)
        self.assertEqual(json.loads(proc.stdout)["entries"], 1)
        proc = self.run_cli("consolidate", "--log", self.path,
                            "--now", str(BASE + DAY))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        batch = json.loads(proc.stdout)
        self.assertTrue(mc.verify_batch(batch))
        self.assertEqual(len(batch["rows"]), 1)
        Path(self.path).write_text(
            Path(self.path).read_text().replace("anchored", "trusted "))
        proc = self.run_cli("verify", "--log", self.path)
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(json.loads(proc.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
