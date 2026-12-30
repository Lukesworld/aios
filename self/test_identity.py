#!/usr/bin/env python3
"""Tests for identity.py: manifest, chain continuity, refusal, restore plan.

Run: python3 -m unittest test_identity -v   (from this directory)
 or: python3 test_identity.py
"""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

_spec = importlib.util.spec_from_file_location(
    "identity", Path(__file__).resolve().with_name("identity.py"))
identity = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(identity)
E = identity.IdentityError


class Identity(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.dir = Path(self.td.name)

    def write(self, name, data):
        p = self.dir / name
        p.write_bytes(data)
        return str(p)

    def gen0_paths(self):
        return {"weights": self.write("parent.gguf", b"W" * 4096),
                "data": self.write("data0.jsonl", b'{"row":0}\n'),
                "config": self.write("config0.json", b'{"lr":0.0002}'),
                "ledger": self.write("ledger0.jsonl", b'{"generation":0}\n')}

    def gen1_paths(self, base):
        return dict(base,
                    adapter=self.write("adapter-gen1.gguf", b"A" * 1024),
                    data=self.write("data1.jsonl", b'{"row":1}\n'),
                    ledger=self.write("ledger1.jsonl",
                                      b'{"generation":0}\n{"generation":1}\n'))

    def two_generations(self):
        base = self.gen0_paths()
        gen0 = identity.create_checkpoint(0, base)
        child = self.gen1_paths(base)
        gen1 = identity.create_checkpoint(1, child, gen0)
        return base, gen0, child, gen1

    # --- manifest shape / determinism / combo alignment -------------------
    def test_genesis_manifest_binds_all_components(self):
        base, gen0, _, _ = self.two_generations()
        self.assertEqual(set(gen0["components"]), set(identity.COMPONENTS))
        self.assertIsNone(gen0["parent"])
        self.assertIsNone(gen0["components"]["adapter"])
        for name in identity.REQUIRED:
            comp = gen0["components"][name]
            self.assertEqual(comp["sha256"],
                             hashlib.sha256(Path(base[name]).read_bytes()).hexdigest())
            self.assertEqual(comp["size"], os.path.getsize(base[name]))
            self.assertEqual(comp["name"], os.path.basename(base[name]))
        self.assertEqual(gen0, identity.create_checkpoint(0, base))  # deterministic

    def test_combo_hash_matches_model_shard_formula(self):
        _, gen0, _, gen1 = self.two_generations()
        w = gen1["components"]["weights"]["sha256"]
        a = gen1["components"]["adapter"]["sha256"]
        self.assertEqual(gen1["combo_hash"],
                         hashlib.sha256(f"{w}+{a}".encode()).hexdigest())
        self.assertEqual(gen0["combo_hash"],
                         hashlib.sha256(f"{w}+none".encode()).hexdigest())
        self.assertNotEqual(gen0["identity_hash"], gen1["identity_hash"])

    def test_manifest_tamper_and_shape_refusals(self):
        _, _, _, gen1 = self.two_generations()
        for mutate in (
                lambda m: m.update(extra=1),
                lambda m: m.update(schema="aios.identity.checkpoint/v2"),
                lambda m: m.update(generation=True),
                lambda m: m["components"]["weights"].update(sha256="A" * 64),
                lambda m: m["components"]["weights"].update(size=0),
                lambda m: m["components"]["weights"].update(name="../escape.gguf"),
                lambda m: m["components"].pop("ledger"),
                lambda m: m.update(combo_hash="0" * 64),
                lambda m: m["parent"].update(identity_hash="0" * 64),
                lambda m: m["components"]["data"].update(sha256="f" * 64),
        ):
            forged = copy.deepcopy(gen1)
            mutate(forged)
            with self.assertRaises(E, msg=str(forged)):
                identity.verify_manifest(forged)

    def test_create_refusals(self):
        base = self.gen0_paths()
        with self.assertRaises(E):  # missing required component
            identity.create_checkpoint(0, {k: v for k, v in base.items()
                                           if k != "ledger"})
        with self.assertRaises(E):  # unknown component
            identity.create_checkpoint(0, dict(base, optimizer=base["data"]))
        with self.assertRaises(E):  # empty artefact
            identity.create_checkpoint(
                0, dict(base, data=self.write("empty.jsonl", b"")))
        with self.assertRaises(E):  # genesis with a parent
            identity.create_checkpoint(0, base, identity.create_checkpoint(0, base))
        with self.assertRaises(E):  # gen>0 without parent manifest
            identity.create_checkpoint(1, self.gen1_paths(base))
        link = self.dir / "link.gguf"
        link.symlink_to(base["weights"])
        with self.assertRaises(E):  # symlink component
            identity.create_checkpoint(0, dict(base, weights=str(link)))

    # --- lineage / hash-chain continuity ----------------------------------
    def test_chain_across_generations(self):
        base, gen0, child, gen1 = self.two_generations()
        gen2_paths = dict(child,
                          adapter=self.write("adapter-gen2.gguf", b"B" * 1024),
                          ledger=self.write("ledger2.jsonl",
                                            b'{"generation":2}\n'))
        gen2 = identity.create_checkpoint(2, gen2_paths, gen1)
        report = identity.verify_chain([gen0, gen1, gen2])
        self.assertEqual(report["generations"], [0, 1, 2])
        self.assertEqual(report["head"], gen2["identity_hash"])
        # Sub-chain above genesis needs the trusted anchor.
        with self.assertRaises(E):
            identity.verify_chain([gen1, gen2])
        with self.assertRaises(E):
            identity.verify_chain([gen1, gen2], trusted_anchor="0" * 64)
        self.assertEqual(
            identity.verify_chain([gen1, gen2],
                                  trusted_anchor=gen0["identity_hash"])["verify"],
            "OK")
        with self.assertRaises(E):  # fork / reorder / duplicate generation
            identity.verify_chain([gen0, gen2, gen1])
        with self.assertRaises(E):
            identity.verify_chain([gen0, gen0])
        with self.assertRaises(E):  # gap: gen2 cannot parent gen0
            identity.create_checkpoint(2, gen2_paths, gen0)

    def test_continuity_invariants(self):
        base, gen0, child, _ = self.two_generations()
        with self.assertRaises(E):  # base weights swap = new genesis
            identity.create_checkpoint(
                1, dict(child, weights=self.write("new.gguf", b"X" * 4096)), gen0)
        rebased = identity.create_checkpoint(  # explicit human-approved only
            1, dict(child, weights=self.write("new2.gguf", b"Y" * 4096)),
            gen0, allow_rebase=True)
        self.assertEqual(rebased["parent"]["identity_hash"], gen0["identity_hash"])
        with self.assertRaises(E):  # ledger must advance
            identity.create_checkpoint(1, dict(child, ledger=base["ledger"]), gen0)
        # A forged child pointing at gen0 but with swapped weights fails chain.
        forged = identity.build_manifest(
            1, {**{c: copy.deepcopy(gen0["components"][c])
                   for c in identity.COMPONENTS},
                "weights": {"sha256": "1" * 64, "size": 4096, "name": "x.gguf"},
                "ledger": {"sha256": "2" * 64, "size": 10, "name": "l.jsonl"}},
            gen0, allow_rebase=True)
        with self.assertRaises(E):
            identity.verify_chain([gen0, forged])

    def test_build_manifest_from_remote_hashes(self):
        comps = {c: {"sha256": hashlib.sha256(c.encode()).hexdigest(),
                     "size": 100, "name": f"{c}.bin"}
                 for c in identity.COMPONENTS}
        comps["adapter"] = None
        gen0 = identity.build_manifest(0, comps)
        identity.verify_manifest(gen0)
        with self.assertRaises(E):  # duplicate restore names collide
            dup = copy.deepcopy(comps)
            dup["data"]["name"] = dup["weights"]["name"]
            identity.build_manifest(0, dup)

    # --- checkpoint file verification --------------------------------------
    def test_verify_checkpoint_mismatch_refusal(self):
        _, gen0, child, gen1 = self.two_generations()
        self.assertEqual(identity.verify_checkpoint(gen1, child)["verify"], "OK")
        Path(child["adapter"]).write_bytes(b"A" * 1023 + b"Z")  # same size
        with self.assertRaises(E):
            identity.verify_checkpoint(gen1, child)
        Path(child["adapter"]).write_bytes(b"A" * 1024)
        with self.assertRaises(E):  # adapter supplied for adapterless genesis
            identity.verify_checkpoint(gen0, dict(child))
        with self.assertRaises(E):  # missing adapter file
            identity.verify_checkpoint(
                gen1, {k: v for k, v in child.items() if k != "adapter"})
        with self.assertRaises(E):  # missing file on disk
            identity.verify_checkpoint(
                gen1, dict(child, data=str(self.dir / "gone.jsonl")))

    # --- restore plan -------------------------------------------------------
    def test_restore_plan(self):
        _, gen0, child, gen1 = self.two_generations()
        dest = self.dir / "restore"
        with self.assertRaises(E):  # unanchored generation 1
            identity.restore_plan(gen1, child, str(dest))
        with self.assertRaises(E):  # wrong anchor
            identity.restore_plan(gen1, child, str(dest), trusted_anchor="0" * 64)
        plan = identity.restore_plan(gen1, child, str(dest),
                                     trusted_anchor=gen0["identity_hash"])
        self.assertFalse(dest.exists())  # plan only: nothing written
        self.assertEqual([s["component"] for s in plan["steps"]],
                         list(identity.COMPONENTS))
        self.assertEqual(plan["steps"][-1]["component"], "ledger")  # commit last
        self.assertTrue(all(s["action"] == "copy" for s in plan["steps"]))
        body = {k: v for k, v in plan.items() if k != "plan_hash"}
        self.assertEqual(plan["plan_hash"], hashlib.sha256(json.dumps(
            body, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        # Parent-manifest route agrees; wrong parent refuses.
        self.assertEqual(identity.restore_plan(
            gen1, child, str(dest), parent_manifest=gen0)["plan_hash"],
            plan["plan_hash"])
        with self.assertRaises(E):
            identity.restore_plan(gen1, child, str(dest), parent_manifest=gen1)

    def test_restore_plan_destination_states(self):
        base, gen0, child, gen1 = self.two_generations()
        dest = self.dir / "restore"
        dest.mkdir()
        # Already-correct bytes: keep. Different bytes: refuse by default.
        (dest / "parent.gguf").write_bytes(Path(child["weights"]).read_bytes())
        (dest / "ledger1.jsonl").write_bytes(b"a different self\n")
        with self.assertRaises(E):
            identity.restore_plan(gen1, child, str(dest), parent_manifest=gen0)
        plan = identity.restore_plan(gen1, child, str(dest),
                                     parent_manifest=gen0, allow_replace=True)
        actions = {s["component"]: s["action"] for s in plan["steps"]}
        self.assertEqual(actions["weights"], "keep")
        self.assertEqual(actions["ledger"], "replace")
        self.assertEqual(actions["adapter"], "copy")
        # Genesis plan marks the adapter absent, takes no anchor.
        plan0 = identity.restore_plan(gen0, base, str(self.dir / "r0"))
        self.assertEqual({s["component"]: s["action"] for s in plan0["steps"]}
                         ["adapter"], "absent")
        with self.assertRaises(E):
            identity.restore_plan(gen0, base, str(self.dir / "r0"),
                                  trusted_anchor=gen0["identity_hash"])
        # Tampered source never gets a plan.
        Path(child["data"]).write_bytes(b'{"row":"forged"}\n')
        with self.assertRaises(E):
            identity.restore_plan(gen1, child, str(dest), parent_manifest=gen0)

    # --- CLI -----------------------------------------------------------------
    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, str(Path(__file__).resolve().with_name("identity.py")),
             *argv], capture_output=True, text=True)

    def test_cli_self_test(self):
        out = self.run_cli("--self-test")
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertEqual(report["self_test"], "OK")
        self.assertGreaterEqual(report["checks"], 10)

    def test_cli_create_verify_plan_roundtrip(self):
        base, _, child, _ = self.two_generations()
        m0, m1 = self.dir / "gen0.json", self.dir / "gen1.json"
        def comp_args(paths):
            return [x for c, p in paths.items() for x in (f"--{c}", p)]
        out = self.run_cli("create", "--generation", "0", "--out", str(m0),
                           *comp_args(base))
        self.assertEqual(out.returncode, 0, out.stderr)
        out = self.run_cli("create", "--generation", "0", "--out", str(m0),
                           *comp_args(base))
        self.assertEqual(out.returncode, 1)  # refuses overwrite
        out = self.run_cli("create", "--generation", "1",
                           "--parent-manifest", str(m0), "--out", str(m1),
                           *comp_args(child))
        self.assertEqual(out.returncode, 0, out.stderr)
        out = self.run_cli("verify", "--manifest", str(m0),
                           "--manifest", str(m1))
        self.assertEqual(json.loads(out.stdout)["verify"], "OK")
        out = self.run_cli("verify", "--manifest", str(m1), *comp_args(child))
        self.assertEqual(json.loads(out.stdout)["verify"], "OK")
        dest = self.dir / "cli-restore"
        out = self.run_cli("plan", "--manifest", str(m1), "--dest-dir", str(dest),
                           "--parent-manifest", str(m0), *comp_args(child))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(dest.exists())
        # Mismatch through the CLI is exit 1 with a refusal, not a traceback.
        Path(child["config"]).write_bytes(b'{"lr":9}')
        out = self.run_cli("verify", "--manifest", str(m1), *comp_args(child))
        self.assertEqual(out.returncode, 1)
        self.assertTrue(json.loads(out.stderr)["refused"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
