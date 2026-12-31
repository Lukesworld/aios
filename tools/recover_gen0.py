#!/usr/bin/env python3
"""One bounded recovery: verified original generation-zero shards, no new generation,
no remote writes. Original ZIPs remain byte-identical, transformed rows carry exact
raw/clean hashes, and only verified real-model curator verdicts permit assembly."""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

from ledger import load

REPO = "Lukesworld/aios"
RUN = 52919033685
COMMIT = "eee48b629d63b13eead10a12cb108df0e5bb9f18"
RESERVATION = "e8f9a6f26d664e40faf27ea1de7893559d2084516eea7302449d54f485aece41"
PARENT = "c1e659736d89ac1065fb495330fb824d94001974a4bfa78e7270e43476a8d940"
COMBO = "a9ba66d21e2ee355abeb8bd108f8c6245c546c8758ddea30a5106114767b203d"
PINNED = {
    0: (18311181885, "9ca418d06d95d033a6059edb1df6167d8bf2d89c87cdf6669417b9509f29da11"),
    1: (18311328238, "6be668f1fdfa4082d696f844117e93d5495700383b4a7b5f88d7833683413bd4"),
    2: (18311348771, "e7beb99b9afc8e05533a1534bfa88f28cb1dbab444e084ed3e9ed8d060f58362"),
    3: (18311478109, "abfa253a1a3e949960cebdcd4d6f1f9bd16a80ecab59c137e8198df880dbc5ac"),
    4: (18311735595, "5e1c1c42c18329f44a135b5e9ff9e78eedb583806fca4ba78e3421bd160f8ee9"),
    5: (18310802506, "9d79a3a6a41b298a3e400bfc3a6e3492d61a112bf0ab1e2daa644f249bba3d96"),
    6: (18310369235, "09e119d95f94d86bb9917a484c22b9b73f24c625378515f4336bf1df222ac932"),
    7: (18310448647, "fc44da8117f60f0153df322e8762291f205ee2d13db1bb2076cbb22d8b21b761"),
    8: (18310914218, "f51691f3eb5610fa5789e4f0b3bf04ce7c5de67aa5eb299237a5711617e4ef3d"),
    9: (18310917957, "561932ed11befc3eaf4f956d7a6ec23f9eb7dd34029e61bb86a628a6cdd2753a"),
    14: (18312705531, "d61ec559868a0a501e1b4d65fdad912c82b8acbd3fa5ed4668a46627944ba0ec"),
    15: (18310984936, "5aaa81a2780f4843f542d858b4cfad7adcbd1e699e8dd17bfa3a3ed6b05dd578"),
    16: (18312102866, "2542c8de73ff6d5f8c61d1ec776fe31f6a005ae08a7d0b6e97898c54278c7cce"),
    17: (18311806356, "b50b796c776ea0982776eb90b2685b8aee6ee95af6db8500cae2e7b79c6b3295"),
    18: (18311876272, "a71f55b4918810a2905858af826b77a71b6caa80c06da170b45752a06555c254"),
    19: (18311680304, "ee200cee9225b1adf84a73ac9797de5ee41bc36babeda75301daf511ca547b02"),
}
ROLES = ["generate"] * 10 + ["curate"] * 4 + ["eval"] * 3 + ["quantize", "admin", "orchestrate"]
SECRET = re.compile(r"gh[pousr]_|github_pa[t]_|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY")
FOOTER = re.compile(r"\n\n\[ Prompt: [0-9.]+ t/s \| Generation: [0-9.]+ t/s \]\n\n\nExiting\.\.\.$")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, "duplicate JSON field")
        result[k] = v
    return result


def parse(data):
    def bad_constant(value):
        raise ValueError("non-finite JSON")
    return json.loads(data, object_pairs_hook=unique, parse_constant=bad_constant)


def jsonl(data):
    require(data.endswith(b"\n"), "truncated JSONL")
    return [parse(l) for l in data.splitlines()]


def wire(row):
    return (json.dumps(row, sort_keys=True) + "\n").encode()


def reservation(path):
    entries = load(str(path))
    require(len(entries) == 1 and entries[0]["generation"] == 0
            and entries[0]["entry_hash"] == RESERVATION
            and entries[0]["eval"]["verdict"] == "RESERVED"
            and entries[0]["eval"]["pending"] is True, "reservation changed; refuse recovery")


def api(endpoint):
    return subprocess.check_output(["gh", "api", endpoint], timeout=90)


def live_reservation(path):
    reservation(path)
    ref = parse(api(f"repos/{REPO}/git/ref/heads/main"))
    require(ref["ref"] == "refs/heads/main" and ref["object"]["sha"] == COMMIT, "main differs from source commit; refuse recovery")
    response = parse(api(f"repos/{REPO}/contents/ledger/ledger.jsonl?ref={COMMIT}"))
    require(response["encoding"] == "base64", "unexpected ledger encoding")
    data = base64.b64decode(response["content"].replace("\n", ""), validate=True)
    require(data == path.read_bytes(), "live main reservation changed; refuse recovery")


def fetch(raw):
    """Explicit endpoint and pinned IDs only; token is not passed to model processes."""
    meta = parse(api(f"repos/{REPO}/actions/runs/{RUN}"))
    require(meta["id"] == RUN and meta["run_attempt"] == 1
            and meta["status"] == "completed" and meta["conclusion"] == "failure"
            and meta["head_sha"] == COMMIT and meta["head_branch"] == "main"
            and meta["path"] == ".github/workflows/evolve.yml"
            and meta["event"] == "workflow_dispatch"
            and meta["repository"]["full_name"].lower() == REPO.lower(), "source run identity mismatch")
    listing = parse(api(f"repos/{REPO}/actions/runs/{RUN}/artifacts?per_page=100"))
    require(listing["total_count"] == len(PINNED) == len(listing["artifacts"]), "source artifact count changed")
    by_name = {a["name"]: a for a in listing["artifacts"]}
    require(set(by_name) == {f"shard-{i}" for i in PINNED}, "source artifact names changed")
    raw.mkdir(parents=True, exist_ok=False)
    for i, (artifact_id, digest) in PINNED.items():
        artifact = by_name[f"shard-{i}"]
        require(artifact["id"] == artifact_id and artifact["digest"] == "sha256:" + digest
                and artifact["expired"] is False and artifact["workflow_run"]["id"] == RUN
                and artifact["workflow_run"]["head_sha"] == COMMIT
                and 0 < artifact["size_in_bytes"] <= 100000, "source artifact metadata mismatch")
        data = api(f"repos/{REPO}/actions/artifacts/{artifact_id}/zip")
        require(len(data) == artifact["size_in_bytes"] and sha(data) == digest, "source ZIP digest mismatch")
        (raw / f"shard-{i}.zip").write_bytes(data)


def clean(row):
    """Strip only the observed, exactly bounded llama-cli conversation framing."""
    source = row["text"]
    prompt = "> Write one concise, correct training example about " + row["topic"] + ". Code or precise technical prose only.\n"
    require(type(source) is str and source.count(prompt) == 1, "unexpected prompt frame")
    prefix, body = source.split(prompt)
    require(prefix.startswith("Loading model...") and "available commands:" in prefix, "unexpected CLI header")
    match = FOOTER.search(body)
    require(match is not None, "unexpected CLI footer")
    text = body[:match.start()].strip()
    require(20 <= len(text) <= 8000 and not SECRET.search(text)
            and not any(ord(c) < 32 and c not in "\n\r\t" for c in text), "unsafe or empty clean completion")
    return text


def files_for(i):
    main = {f"shard-{i}.jsonl", f"shard-{i}.jsonl.provenance.json"}
    if 14 <= i <= 16:
        name = "eval-candidates-parent" if i == 14 else f"eval-candidates-child-{i}"
        main |= {name + ".jsonl", name + ".jsonl.provenance.json", f"eval-shard-{i}.json"}
    if i == 17:
        main |= {"quantize-source.sha256", "quantize-parts.sha256"}
    return main


def prepare(raw, incoming, report):
    require(set(p.name for p in raw.iterdir()) == {f"shard-{i}.zip" for i in PINNED}, "source ZIP set mismatch")
    incoming.mkdir(parents=True, exist_ok=False)
    mapping = []
    for i, (artifact_id, digest) in PINNED.items():
        path = raw / f"shard-{i}.zip"
        require(not path.is_symlink() and 0 < path.stat().st_size < 100000
                and sha(path.read_bytes()) == digest, f"archive identity mismatch shard-{i}")
        with zipfile.ZipFile(path) as archive:
            require(len(archive.namelist()) == len(set(archive.namelist()))
                    and set(archive.namelist()) == files_for(i)
                    and all(0 <= m.file_size <= 200000 for m in archive.infolist()), "archive member mismatch")
            files = {n: archive.read(n) for n in archive.namelist()}
        name = f"shard-{i}.jsonl"
        receipt_name = name + ".provenance.json"
        receipt = parse(files[receipt_name])
        rows = jsonl(files[name])
        require(receipt["sha256"] == sha(files[name]) and receipt["seed"] == i
                and receipt["role"] == ROLES[i] and receipt["generation"] == 0
                and receipt["rows"] == len(rows) == 6
                and receipt["parent_sha256"] == PARENT and receipt["adapter_sha256"] == "none"
                and receipt["combo_hash"] == COMBO and receipt["counts"] == {"deterministic-fallback": 0, "model-14b": 6, "model-7b-fallback": 0},
                "source shard receipt mismatch")
        for n, row in enumerate(rows):
            require(row["id"] == f"{i}-{n}" and row["generation"] == 0
                    and row["rung"] == "model-14b" and row["combo_hash"] == COMBO
                    and row["role"] == ROLES[i], "source row identity mismatch")
            if i < 10:
                old = row["text"]
                text = clean(row)
                row["text"] = text
                mapping.append({"source_id": row["id"], "artifact_id": artifact_id,
                                "raw_text_sha256": sha(old.encode()), "clean_text_sha256": sha(text.encode())})
        if i < 10:
            raw_sha = receipt["sha256"]
            files[name] = b"".join(wire(r) for r in rows)
            receipt["sha256"] = sha(files[name])
            receipt["recovery"] = {"source_artifact_id": artifact_id, "source_zip_sha256": digest,
                                   "raw_shard_sha256": raw_sha, "normalizer": "exact-cli-frame-v1"}
            files[receipt_name] = wire(receipt)
        for n, val in files.items():
            require(not (incoming / n).exists(), "archive member collision")
            (incoming / n).write_bytes(val)
    require(len(mapping) == len({r["source_id"] for r in mapping}) == 60, "generator row coverage")
    manifest = {"schema": "aios-gen0-recovery-source-v1", "source_run": RUN, "source_commit": COMMIT,
                "reservation": RESERVATION, "parent_sha256": PARENT, "adapter_sha256": "none",
                "raw_archives": {f"shard-{i}.zip": {"artifact_id": aid, "sha256": d} for i, (aid, d) in PINNED.items()},
                "files": {p.name: sha(p.read_bytes()) for p in sorted(incoming.iterdir())}, "rows": mapping}
    report.write_bytes(wire(manifest))
    return manifest


def verify_curators(incoming, verdicts, report):
    """Validate exactly one real-model verdict for every source row at its partition.
    Do not treat this receipt as permission to train or publish."""
    files = set()
    for i in range(10, 14):
        files |= {f"shard-{i}.jsonl", f"shard-{i}.jsonl.provenance.json"}
    require(set(p.name for p in verdicts.iterdir()) == files, "curator artifact set mismatch")
    source = [r for p in sorted(incoming.glob("shard-*.jsonl")) for r in jsonl(p.read_bytes()) if r["role"] == "generate"]
    require(len(source) == len({r["id"] for r in source}) == 60, "source coverage mismatch")
    checked = []
    accepted = 0
    for partition in range(4):
        i = partition + 10
        f = f"shard-{i}.jsonl"
        payload = (verdicts / f).read_bytes()
        receipt = parse((verdicts / (f + ".provenance.json")).read_bytes())
        rows = jsonl(payload)
        expected = source[partition::4]
        require(receipt["sha256"] == sha(payload) and receipt["generation"] == 0
                and receipt["role"] == "curate" and receipt["seed"] == i
                and receipt["rows"] == len(rows) == len(expected) == 15
                and receipt["input_rows"] == 60 and receipt["partition"] == f"{partition}/4"
                and receipt["combo_hash"] == COMBO and receipt["adapter_sha256"] == "none"
                and receipt["counts"] == {"model-14b": 15}, "curator receipt mismatch")
        counts = Counter()
        for row, src in zip(rows, expected):
            require(row["source_id"] == src["id"] and row["id"] == "curate-" + src["id"]
                    and row["source_sha256"] == sha(src["text"].encode()) and row["generation"] == 0
                    and row["combo_hash"] == COMBO and row["rung"] == "model-14b"
                    and row["role"] == "curate" and row["verdict"] in ("APPROVE", "REJECT")
                    and row.get("verdict_origin") in ("model", "model+policy-veto")
                    and (row["verdict_origin"] == "model" or row["verdict"] == "REJECT")
                    and type(row["reason"]) is str and not SECRET.search(row["reason"])
                    and row["text"] == row["verdict"] + ": " + row["reason"], "invalid or misbound curator row")
            counts[row["verdict"]] += 1
        require(receipt["verdicts"] == {"APPROVE": counts["APPROVE"], "REJECT": counts["REJECT"]}, "curator tally mismatch")
        accepted += counts["APPROVE"]
        for n in (f, f + ".provenance.json"):
            (incoming / n).write_bytes((verdicts / n).read_bytes())
        checked.append({"shard": i, "sha256": sha(payload), "verdicts": dict(counts)})
    require(accepted > 0, "no approved generator examples")
    summary = {"schema": "aios-gen0-recovery-curation-v1", "source_run": RUN,
               "source_rows": len(source), "verified_model_verdicts": 60,
               "approved_before_deduplication": accepted, "partitions": checked}
    report.write_bytes(wire(summary))
    return summary


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("fetch", "prepare", "verify-curators", "reservation", "live-reservation"))
    p.add_argument("--raw", default="raw-source")
    p.add_argument("--incoming", default="incoming")
    p.add_argument("--report", default="recovery-source.json")
    p.add_argument("--verdicts", default="verdicts")
    p.add_argument("--ledger", default="ledger/ledger.jsonl")
    a = p.parse_args()
    if a.mode in ("fetch", "reservation"):
        reservation(Path(a.ledger))
    if a.mode in ("fetch", "live-reservation"):
        live_reservation(Path(a.ledger))
    if a.mode == "fetch":
        fetch(Path(a.raw))
    elif a.mode == "prepare":
        result = prepare(Path(a.raw), Path(a.incoming), Path(a.report))
        print(json.dumps({"verified_source_shards": len(PINNED), "cleaned_generator_rows": len(result["rows"])}))
    elif a.mode == "verify-curators":
        print(json.dumps(verify_curators(Path(a.incoming), Path(a.verdicts), Path(a.report))))
    else:
        print("generation-zero reservation verified; no remote writes")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        # Do not print raw data/model outputs or credentials to public logs.
        print("recovery failed:", type(exc).__name__, file=sys.stderr)
        raise SystemExit(1)
