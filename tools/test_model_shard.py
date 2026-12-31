#!/usr/bin/env python3
"""Hermetic tests of pinned v1.2.0 CLI transcript and strict curator."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ms", ROOT / "data/model_shard.py")
ms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ms)

FAKE = r'''#!/usr/bin/env python3
import os, pathlib, sys, time
args = sys.argv[1:]
prompt = args[args.index("-p")+1]
def upstream_escapes(text):
    # Exact v1.2.0 common/common.cpp supported single-pass escape handling.
    raw = text.encode("utf-8")
    result = bytearray()
    i = 0
    escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9, 39: 39, 34: 34, 92: 92}
    while i < len(raw):
        char = raw[i]
        if char == 92 and i + 1 < len(raw):
            i += 1
            char = raw[i]
            if char in escapes:
                result.append(escapes[char])
            elif char == ord("x") and i + 2 < len(raw):
                value = raw[i+1:i+3]
                try:
                    # strtol consumes both characters, including a sign.
                    v = int(value, 16)
                    valid = value[-1:] in tuple(bytes([n]) for n in b"0123456789abcdefABCDEF")
                except ValueError:
                    valid = False
                if valid:
                    result.append(v % 256)
                    i += 2
                else:
                    result.extend((92,char))
            else:
                result.extend((92,char))
        else:
            result.append(char)
        i += 1
    return result.decode("utf-8", errors="surrogateescape")
if "--no-escape" not in args:
    prompt = upstream_escapes(prompt)
if prompt.endswith("\n"):
    prompt = prompt[:-1]
path = pathlib.Path(args[args.index("--output-file")+1])
body = os.environ.get("FAKE_ASSISTANT", "APPROVE")
mode = os.environ.get("FAKE_MODE", "ok")
if "--grammar" in args:
    assert args[args.index("--grammar")+1] == 'root ::= "APPROVE" | "REJECT"'
    assert int(args[args.index("-n")+1]) <= 24
if mode == "timeout":
    time.sleep(10)
if mode == "exit":
    sys.exit(7)
if mode == "no-transcript":
    print("Loading model... APPROVE")
    sys.exit(0)
if mode == "error":
    print("Error: provider internal diagnostic with private text")
if mode == "wrong-prefix":
    path.write_text("User:\nwrong\n\nAssistant:\nAPPROVE\n\n")
    sys.exit(0)
path.write_text("User:\n" + prompt + "\n\nAssistant:\n" + body + "\n\n")
print("Loading model... \b spinner\n▄▄ fake banner")
p = prompt.encode()
sys.stdout.flush()
sys.stdout.buffer.write(b"\n> " + (p[:500] + b" ... (truncated)" if len(p)>500 else p) + b"\n")
sys.stdout.flush()
print(body)
print("Exiting...")
'''

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.fake = self.d / "llama-cli"
        self.fake.write_text(FAKE)
        self.fake.chmod(0o755)
        self.model = self.d / "model.gguf"
        self.model.write_bytes(b"fixture-model")
        self.incoming = self.d / "incoming"
        self.incoming.mkdir()
    def tearDown(self):
        self.tmp.cleanup()
    def generate(self, prompt="x", **env):
        with patch.dict(os.environ, env):
            return ms.model_generate(str(self.fake), str(self.model), prompt, 256, 2)
    def test_file_not_raw_console(self):
        prompt = "Unicode café, 漢字.\nUser:\nAssistant:\nError: example " * 60
        self.assertEqual(self.generate(prompt, FAKE_ASSISTANT="Error: legal example"),
                         "Error: legal example")
    def test_missing_transcript_never_accepts_console(self):
        with self.assertRaisesRegex(ms.ModelFailure, "missing_output"):
            self.generate(FAKE_MODE="no-transcript")
    def test_wrong_prefix(self):
        with self.assertRaisesRegex(ms.ModelFailure, "transcript_mismatch"):
            self.generate(FAKE_MODE="wrong-prefix")
    def test_cli_error_with_zero_exit_never_accepted(self):
        with self.assertRaisesRegex(ms.ModelFailure, "cli_reported_error"):
            self.generate(FAKE_MODE="error")
    def test_nonzero_exit(self):
        with self.assertRaises(ms.ModelFailure) as e:
            self.generate(FAKE_MODE="exit")
        self.assertEqual(e.exception.exit_code,7)
    def test_malformed_transcript(self):
        prefix = b"User:\nx\n\nAssistant:\n"
        for body in (b"", b"\n\n", b"\xff\n\n", b"APPROVE", b"APPROVE\x08\n\n",
                     b"[Start thinking]\nreasoning\n\n", b"Loading model...\n\n"):
            with self.subTest(body=body):
                with self.assertRaises(ms.ModelFailure):
                    ms.parse_transcript(prefix+body, "x")
    def test_exact_verdict(self):
        for text in ("approve", "APPROVED", "APPROVE\nREJECT", "APPROVE: yes",
                     "Error: APPROVE", "APPROVE\nreason", ""):
            with self.subTest(text=text):
                with self.assertRaises(ms.ModelFailure):
                    ms.strict_verdict(text)
        self.assertEqual(ms.strict_verdict(" APPROVE\n"), "APPROVE")
        self.assertEqual(ms.strict_verdict("REJECT"), "REJECT")
    def test_prompt_command_rejected(self):
        with self.assertRaisesRegex(ms.ModelFailure, "invalid_prompt"):
            self.generate("/read private")
    def test_safe_attempt_log_no_raw_exception(self):
        sink=io.StringIO()
        with contextlib.redirect_stderr(sink):
            ms.report_attempt("curate", "model-14b", 1,
               subprocess.TimeoutExpired(["--prompt","do-not-log"], 3))
        self.assertNotIn("do-not-log",sink.getvalue())
        self.assertEqual(json.loads(sink.getvalue())["reason"], "TimeoutExpired")
    def curate(self, row, strict=True, **env):
        (self.incoming/"shard-0.jsonl").write_text(json.dumps(row)+"\n")
        out=self.d/"curate.jsonl"
        cmd=[sys.executable, str(ROOT/"data/model_shard.py"), "--role","curate","--seed","1",
             "--generation","0", "--model",str(self.model),"--llama-cli",str(self.fake),
             "--input-dir",str(self.incoming),"--partition","0/1",
             "--out",str(out),"--timeout","2"]
        if strict:
            cmd.append("--require-model")
        r=subprocess.run(cmd, capture_output=True,text=True,timeout=8,
                         env={**os.environ,"AIOS_ATTEMPTS":"2","AIOS_BACKOFF_SECONDS":"0",**env})
        return r,out
    def example(self, text="Good coding example: return a constant number."):
        return {"id":"test-0","text":text,"rung":"model-14b","role":"generate",
                "generation":0}
    def test_strict_curation_binding(self):
        src=self.example()
        r,out=self.curate(src)
        self.assertEqual(r.returncode,0,r.stderr)
        row=json.loads(out.read_text())
        self.assertEqual(row["verdict"],"APPROVE")
        self.assertEqual(row["verdict_origin"],"model")
        self.assertEqual(row["source_sha256"],hashlib.sha256(src["text"].encode()).hexdigest())
        p=json.loads(Path(str(out)+".provenance.json").read_text())
        self.assertEqual(p["sha256"],hashlib.sha256(out.read_bytes()).hexdigest())
    def test_strict_invalid_verdict_fails(self):
        r,out=self.curate(self.example(), FAKE_ASSISTANT="APPROVED")
        self.assertNotEqual(r.returncode,0)
        self.assertIn("invalid_verdict",r.stderr)
        self.assertNotIn("APPROVED",r.stderr)
        self.assertFalse(Path(str(out)+".provenance.json").exists())
    def test_nonstrict_invalid_verdict_labeled_fallback(self):
        r,out=self.curate(self.example(),strict=False,FAKE_ASSISTANT="APPROVED")
        self.assertEqual(r.returncode,0)
        row=json.loads(out.read_text())
        self.assertEqual(row["verdict_origin"],"deterministic-fallback")
        self.assertEqual(row["rung"],"deterministic-fallback")
    def test_policy_veto(self):
        r,out=self.curate(self.example("Reject this example, it is not a real valid code row."))
        self.assertEqual(r.returncode,0)
        row=json.loads(out.read_text())
        self.assertEqual(row["verdict"],"REJECT")
        self.assertEqual(row["verdict_origin"],"model+policy-veto")
    def test_polluted_input_rejected(self):
        r,out=self.curate(self.example("Loading model... \x08 stdout contamination"))
        self.assertNotEqual(r.returncode,0)
        self.assertIn("polluted generator",r.stdout)
    def test_escape_default_vs_preserved_literal(self):
        # The source prompt contains JSON escape sequences for multiline
        # training data; the pinned default converts them before echo.
        prompt = ms.curation_prompt("Code: return literal " + chr(92) + "n" + chr(10) + '"quoted"')
        self.assertIn("--no-escape",ms.build_cmd("llama-cli","parent",prompt,24))
        original = ms.build_cmd
        def old_command(*args, **kwargs):
            cmd = original(*args,**kwargs)
            cmd.remove("--no-escape")
            return cmd
        with patch.object(ms,"build_cmd",old_command):
            with self.assertRaisesRegex(ms.ModelFailure,"transcript_mismatch_prefix"):
                self.generate(prompt)
        self.assertEqual(self.generate(prompt),"APPROVE")

    def test_footer_mismatch_distinguished(self):
        with self.assertRaisesRegex(ms.ModelFailure,"transcript_mismatch_footer"):
            ms.parse_transcript(b"User:\nx\n\nAssistant:\nAPPROVE", "x")

    def test_exact_first_partition_rows_legacy_vs_fixed(self):
        archive=os.environ.get("AIOS_RECOVERY_FIXTURE")
        if not archive:
            self.skipTest("optional exact-run fixture not available in normal CI")
        with zipfile.ZipFile(archive) as z:
            rows=[json.loads(line) for line in z.read("salvage-candidate.jsonl").splitlines()]
        rows.sort(key=lambda r:(r["source_shard"],int(r["source_id"].rsplit("-",1)[-1])))
        original = ms.build_cmd
        def old_command(*args, **kwargs):
            cmd = original(*args,**kwargs)
            cmd.remove("--no-escape")
            return cmd
        for partition, row in enumerate(rows[:4]):
            with self.subTest(partition=partition):
                prompt=ms.curation_prompt(row["text"])
                # No raw prompts printed in tests or logs.
                with patch.object(ms,"build_cmd",old_command):
                    with self.assertRaisesRegex(ms.ModelFailure,"transcript_mismatch_prefix"):
                        self.generate(prompt)
                self.assertEqual(self.generate(prompt),"APPROVE")

    def test_exact_recovered_rows(self):
        archive=os.environ.get("AIOS_RECOVERY_FIXTURE")
        if not archive:
            self.skipTest("optional exact-run fixture not available in normal CI")
        with zipfile.ZipFile(archive) as z:
            rows=[json.loads(line) for line in z.read("salvage-candidate.jsonl").splitlines()]
        self.assertEqual(len(rows),60)
        for i in range(10):
            records=[{"id":r["source_id"],"role":"generate","generation":0,
                      "rung":r["rung"],"text":r["text"]} for r in rows if r["source_shard"]==i]
            self.assertEqual(len(records),6)
            (self.incoming/f"shard-{i}.jsonl").write_text("".join(json.dumps(r)+"\n" for r in records))
        seen=set()
        expected={r["source_id"]:r["clean_text_sha256"] for r in rows}
        for i in range(4):
            out=self.d/f"curate-{i}.jsonl"
            cmd=[sys.executable,str(ROOT/"data/model_shard.py"),"--role","curate",
                 "--seed","1","--generation","0","--model",str(self.model),
                 "--llama-cli",str(self.fake),"--input-dir",str(self.incoming),
                 "--partition",f"{i}/4","--out",str(out),"--timeout","2","--require-model"]
            r=subprocess.run(cmd,capture_output=True,text=True,timeout=25)
            self.assertEqual(r.returncode,0,r.stderr)
            verdicts=[json.loads(l) for l in out.read_text().splitlines()]
            self.assertEqual(len(verdicts),15)
            for v in verdicts:
                self.assertNotIn(v["source_id"],seen)
                seen.add(v["source_id"])
                self.assertEqual(v["source_sha256"],expected[v["source_id"]])
                self.assertIn(v["verdict_origin"],("model","model+policy-veto"))
        self.assertEqual(seen,set(expected))
if __name__=="__main__":
    unittest.main()
