#!/usr/bin/env python3
"""Trusted deterministic normal-generation dataset receipt and publisher.
No generated code is evaluated, and no model/adapter is promoted. Assembly
runs without a write token; publication independently reconstructs the exact
approved dataset and checks the committed reservation before one ledger update.
"""
import argparse
import base64
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile

from ledger import entry_hash, load
from resume_guard import HEX40, HEX64, ROLES, api, check_receipt, github, live, need, parse, sha, wire, trusted_ci
from shared_memory import verify as verify_memory

BASIC = {"dataset.jsonl", "dataset.sha256", "dataset.manifest.json", "eval.json",
         "next-plan.json", "next-proposal.json", "shared-memory-manifest.jsonl"}
SECRET = re.compile(r"gh[pousr]_|github_pa[t]_|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY")
HOLD = {"verdict":"HOLD_PARENT", "eval_version":"post-training-independent-v1",
        "parent":None, "child":None, "evaluation_executed":False,
        "reason":"No candidate execution or promotion before independent post-training evaluation."}


def jsonl(path):
    raw = path.read_bytes()
    need(len(raw) <= 32 * 1024 * 1024 and raw.endswith(b"\n"), "invalid JSONL bounds")
    return [parse(line) for line in raw.splitlines()]


def clean_text(text):
    return (type(text) is str and 0 < len(text) <= 8000 and not SECRET.search(text)
            and not text.startswith("Loading model...") and not any(ord(c) < 32 and c not in "\r\n\t" for c in text))


def inspect_shards(incoming, rec):
    """Return byte-exact dataset the assembler must produce. It uses the same
    ordering and deduplication rule but independent row/provenance/partition
    validation. No model-generated program is executed."""
    rows_by_shard = {}
    provs = {}
    all_ids = set()
    base = sha(f"{rec['model_sha256']}+{rec['adapter_sha256']}".encode())
    for i, role in enumerate(ROLES):
        path = incoming / f"shard-{i}.jsonl"
        ppath = Path(str(path) + ".provenance.json")
        need(not path.is_symlink() and not ppath.is_symlink(), "invalid shard path")
        payload = path.read_bytes()
        rows = jsonl(path)
        receipt = parse(ppath.read_bytes())
        need(receipt["role"] == role and receipt["generation"] == rec["generation"]
             and receipt["seed"] == rec["seed"] * 20 + i and receipt["rows"] == len(rows)
             and receipt["sha256"] == sha(payload), "shard receipt mismatch")
        expected = (rec["rows"] * 10 + 3 - (i - 10)) // 4 if role == "curate" else rec["rows"]
        need(len(rows) == expected and len(rows) > 0, "shard row count mismatch")
        need(receipt.get("combo_hash") and HEX64.fullmatch(receipt["combo_hash"]), "invalid model combo")
        need(receipt["combo_hash"] == base and receipt["adapter_sha256"] == rec["adapter_sha256"]
             and (role=="curate" or receipt["parent_sha256"]==rec["model_sha256"]) and sum(receipt["counts"].values()) == len(rows)
             and receipt["counts"].get("model-14b") == len(rows)
             and all(k == "model-14b" or v == 0 for k,v in receipt["counts"].items()), "different or non-real model")
        for n, row in enumerate(rows):
            need(row["generation"] == rec["generation"] and row["role"] == role and row["rung"] == "model-14b"
                 and row["combo_hash"] == base and row["id"] not in all_ids
                 and clean_text(row["text"]), "shard row identity or content mismatch")
            all_ids.add(row["id"])
            if role != "curate":
                need(row["id"] == f"{rec['seed']*20+i}-{n}", "unexpected source row id")
        rows_by_shard[i] = rows
        provs[i] = receipt
    source = [r for i in range(10) for r in rows_by_shard[i]]
    approved = set()
    seen_verdicts = set()
    for part in range(4):
        i = part + 10
        receipt = provs[i]
        need(receipt["partition"] == f"{part}/4" and receipt["input_rows"] == len(source), "curator partition receipt mismatch")
        counts = Counter()
        for r, src in zip(rows_by_shard[i], source[part::4]):
            need(r["source_id"] == src["id"] and r["source_id"] not in seen_verdicts
                 and r["id"] == "curate-" + src["id"]
                 and r["source_sha256"] == sha(src["text"].encode())
                 and r["verdict"] in ("APPROVE", "REJECT")
                 and r.get("verdict_origin") in ("model", "model+policy-veto")
                 and (r["verdict_origin"] == "model" or r["verdict"] == "REJECT")
                 and type(r["reason"]) is str and r["text"] == r["verdict"] + ": " + r["reason"],
                 "untrusted or misbound curator verdict")
            seen_verdicts.add(r["source_id"])
            counts[r["verdict"]] += 1
            if r["verdict"] == "APPROVE":
                approved.add(src["id"])
        need(receipt["verdicts"] == {"APPROVE":counts["APPROVE"], "REJECT":counts["REJECT"]}, "curator tally mismatch")
    need(len(seen_verdicts) == len(source) and approved, "unreviewed or empty dataset")
    dedup = set()
    accepted = []
    for src in source:
        if src["id"] not in approved:
            continue
        key = sha(re.sub(r"\s+", " ", src["text"].strip().lower()).encode())
        if key not in dedup:
            dedup.add(key)
            accepted.append(src)
    need(accepted, "no unique approved rows")
    return b"".join((json.dumps(r, sort_keys=True)+"\n").encode() for r in accepted)


def safe_files(root):
    result = {}
    total = 0
    for p in root.rglob("*"):
        need(not p.is_symlink(), "linked assembly path")
        if not p.is_file():
            continue
        name = str(p.relative_to(root))
        if name == "assembly-receipt.json":
            continue
        need(name in BASIC or name == "shared-memory/index.jsonl" or
             re.fullmatch(r"shared-memory/objects/[a-f0-9]{2}/[a-f0-9]{64}",name), "unexpected assembly member")
        total += p.stat().st_size
        need(total <= 64 * 1024 * 1024, "assembly artifact too large")
        result[name] = sha(p.read_bytes())
    need(BASIC <= set(result) and "shared-memory/index.jsonl" in result, "missing assembly member")
    return result


def confirm(root, incoming, rec):
    data = (root/"dataset.jsonl").read_bytes()
    need(data == inspect_shards(incoming, rec), "dataset is not independently derived from exact curator decisions")
    digest = sha(data)
    need((root/"dataset.sha256").read_text() == digest + "  dataset.jsonl\n", "dataset hash mismatch")
    manifest = parse((root/"dataset.manifest.json").read_bytes())
    need(manifest["rows"] == len(data.splitlines()) and manifest["shards"] == 20
         and parse((root/"eval.json").read_bytes()) == HOLD, "unsupported evaluation or manifest")
    index = root/"shared-memory/index.jsonl"
    need(verify_memory(str(root/"shared-memory")) == 0, "shared-memory chain mismatch")
    entries = jsonl(index)
    kinds = {"dataset.jsonl", "dataset.manifest.json", "eval.json", "next-plan.json", "next-proposal.json"}
    need(len(entries) == len(kinds) and {e["kind"] for e in entries} == kinds
         and all(e["generation"] == rec["generation"] and e["hash"] == sha((root/e["kind"]).read_bytes()) for e in entries),
         "shared-memory contents do not bind assembly")
    return digest, entries[-1]["entry_hash"], manifest["rows"]


def prepare(root,incoming,receipt):
    rec = parse(receipt.read_bytes())
    digest, head, count = confirm(root,incoming,rec)
    record = {"schema":"aios-assembly-receipt-v1", "run_id":rec["run_id"], "source_commit":rec["source_commit"],
              "generation":rec["generation"], "reservation_sha256":sha(receipt.read_bytes()),
              "dataset_sha256":digest, "shared_head":head, "rows":count, "files":safe_files(root)}
    (root/"assembly-receipt.json").write_bytes(wire(record))
    return record


def official_assembly(root, rec, receipt, get=github, get_bytes=api):
    """Independently bind every downloaded assembly member to the official
    artifact ZIP and the exact current run's metadata. No ZIP extraction."""
    endpoint = f"repos/{rec['repository']}"
    listing = get(endpoint + f"/actions/runs/{rec['run_id']}/artifacts?per_page=100")
    all_items = listing["artifacts"]
    need(listing["total_count"] == len(all_items) <= 100, "artifact listing truncated")
    chosen = [a for a in all_items if a["name"] == "assembly-candidate"]
    need(len(chosen) == 1, "assembly artifact ambiguous")
    artifact = chosen[0]
    need(artifact["expired"] is False and artifact["workflow_run"]["id"] == rec["run_id"]
         and artifact["workflow_run"]["head_sha"] == rec["source_commit"]
         and 0 < artifact["size_in_bytes"] <= 64 * 1024 * 1024 and artifact["digest"].startswith("sha256:")
         and HEX64.fullmatch(artifact["digest"][7:]), "invalid official assembly artifact")
    blob = get_bytes(endpoint + f"/actions/artifacts/{artifact['id']}/zip")
    need(len(blob) == artifact["size_in_bytes"] and sha(blob) == artifact["digest"][7:], "official assembly ZIP digest mismatch")
    record = parse((root/"assembly-receipt.json").read_bytes())
    files = safe_files(root)
    need(record["files"] == files and record["schema"] == "aios-assembly-receipt-v1"
         and record["run_id"] == rec["run_id"] and record["source_commit"] == rec["source_commit"]
         and record["generation"] == rec["generation"] and record["reservation_sha256"] == sha(receipt.read_bytes()),
         "assembly receipt identity mismatch")
    files["assembly-receipt.json"] = sha((root/"assembly-receipt.json").read_bytes())
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        members = [n for n in z.namelist() if not n.endswith("/")]
        need(len(members) == len(set(members)) and set(members) == set(files)
             and sum(z.getinfo(n).file_size for n in members) <= 64*1024*1024, "unexpected official assembly ZIP members")
        need(all(sha(z.read(n)) == files[n] for n in members), "official assembly bytes differ")
    return record


def cycle_data(rec, record):
    return {"verdict":"CYCLE", "training_pending":True, "gate":"HOLD_PARENT",
            "parent":None, "child":None, "eval_version":"post-training-independent-v1",
            "source_run":rec["run_id"], "source_commit":rec["source_commit"],
            "reservation_receipt_sha256":record["reservation_sha256"],
            "controller_outcome":{"dataset_rows":record["rows"],"fallback_rate":0.0}}


def append_cycle(ledger,rec,record):
    entries = load(str(ledger))
    need(entries[-1]["entry_hash"] == rec["reservation"] and sha(ledger.read_bytes()) == rec["ledger_sha256"],
         "local ledger differs from reservation")
    entry = {"generation":rec["generation"],"parent_hash":None,"data_hash":record["dataset_sha256"],
             "eval":cycle_data(rec,record),"artefact_hash":record["shared_head"],
             "prev":rec["reservation"],"ts":int(time.time())}
    entry["entry_hash"] = entry_hash(entry)
    with ledger.open("ab") as stream:
        stream.write((json.dumps(entry,sort_keys=True)+"\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    return entry


def current_state(rec,record,get=github):
    """Only exact reservation or exact one-child publication is eligible.
    Any unrelated commit or different cycle fails closed."""
    root = f"repos/{rec['repository']}"
    head = get(root+"/git/ref/heads/main")["object"]["sha"]
    if head == rec["ledger_commit"]:
        live(rec,rec["repository"],rec["source_commit"],rec["run_id"],get)
        return "RESERVED", head
    comp = get(root + f"/compare/{rec['ledger_commit']}...{head}")
    need(comp["status"] == "ahead" and comp["ahead_by"] == 1 and comp["behind_by"] == 0
         and comp["base_commit"]["sha"] == rec["ledger_commit"]
         and len(comp["files"]) == 1 and comp["files"][0]["filename"] == "ledger/ledger.jsonl",
         "main changed other than the exact ledger publication")
    data = get(root+"/contents/ledger/ledger.jsonl?ref="+head)
    payload = base64.b64decode(data["content"].replace("\n",""),validate=True)
    with tempfile.TemporaryDirectory() as d:
        file = Path(d)/"ledger.jsonl"
        file.write_bytes(payload)
        entries = load(str(file))
        need(len(entries) >= 2 and entries[-2]["entry_hash"] == rec["reservation"], "published ledger has different reservation")
        last = entries[-1]
        need(last["generation"] == rec["generation"] and last["data_hash"] == record["dataset_sha256"]
             and last["artefact_hash"] == record["shared_head"] and last["eval"] == cycle_data(rec,record)
             and sha(b"".join(payload.splitlines(keepends=True)[:-1])) == rec["ledger_sha256"], "different CYCLE already recorded")
    need(get(root+"/git/ref/heads/main")["object"]["sha"] == head, "main changed during CYCLE reconciliation")
    return "ALREADY_PUBLISHED", head


def git(*args):
    return subprocess.check_output(["git", *args],text=True).strip()


def publish(root,incoming,receipt):
    repo=os.environ["GITHUB_REPOSITORY"]; source=os.environ["GITHUB_SHA"]; run=int(os.environ["GITHUB_RUN_ID"])
    rec=parse(receipt.read_bytes());check_receipt(rec,repo,source,run)
    need(rec["strict"] is True and int(os.environ["GITHUB_RUN_ATTEMPT"]) in (1,2), "unsupported publication")
    trusted_ci(repo,source)
    record=official_assembly(root,rec,receipt)
    need(confirm(root,incoming,rec) == (record["dataset_sha256"],record["shared_head"],record["rows"]), "independent assembly mismatch")
    state,head=current_state(rec,record)
    if state == "RESERVED":
        ledger=Path("ledger/ledger.jsonl")
        need(git("rev-parse","HEAD")==head,"checkout not reservation commit")
        append_cycle(ledger,rec,record)
        git("config","user.name","fleet")
        git("config","user.email","fleet@newmanventures.io")
        git("add","ledger/ledger.jsonl")
        git("commit","-m",f"Complete dataset generation {rec['generation']} (run {run})")
        commit=git("rev-parse","HEAD")
        need(git("rev-parse","HEAD^")==head and git("diff-tree","--no-commit-id","--name-only","-r","HEAD")=="ledger/ledger.jsonl",
             "publication is not one exact ledger-only child")
        need(github(f"repos/{repo}/git/ref/heads/main")["object"]["sha"] == head, "main changed immediately before push")
        # Non-force push; requires a forward-only hosted main branch, and a
        # concurrent different forward update is rejected. Never retry push.
        # Credential helper consults GH_TOKEN only for this trusted git push.
        try:
            subprocess.run(["git","-c","credential.helper=","-c","credential.https://github.com.helper=!gh auth git-credential",
                            "push","origin","HEAD:refs/heads/main"],check=False,timeout=90)
        except subprocess.TimeoutExpired:
            print("push outcome uncertain; reconciling official state",file=sys.stderr)
        state,published=current_state(rec,record)
        need(state=="ALREADY_PUBLISHED" and published==commit,"ledger update did not reconcile exactly")
        return published
    # On a manual job retry, do not append or push again. Fetch exact committed
    # ledger to permit a missing handoff to be recreated.
    git("fetch","--no-tags","origin",head)
    git("checkout","--detach",head)
    need(git("rev-parse","HEAD")==head,"could not reconcile exact published commit")
    return head


def artifact_state(root,name,repo,run,source,get=github,get_bytes=api):
    """Never overwrite an existing release artifact. Allow a retry to skip
    publication only if all existing ZIP members exactly match local bytes."""
    need(re.fullmatch(r"(?:dataset|colab-handoff)-gen[0-9]{1,9}",name),"invalid release artifact name")
    endpoint=f"repos/{repo}"
    listing=get(endpoint+f"/actions/runs/{run}/artifacts?per_page=100")
    need(listing["total_count"]==len(listing["artifacts"])<=100,"release artifact listing truncated")
    existing=[a for a in listing["artifacts"] if a["name"]==name]
    if not existing:
        return False
    need(len(existing)==1,"duplicate release artifacts")
    a=existing[0]
    need(a["expired"] is False and a["workflow_run"]["id"]==run and a["workflow_run"]["head_sha"]==source
         and 0<a["size_in_bytes"]<=64*1024*1024 and a["digest"].startswith("sha256:"),"invalid existing release artifact")
    blob=get_bytes(endpoint+f"/actions/artifacts/{a['id']}/zip")
    need(len(blob)==a["size_in_bytes"] and sha(blob)==a["digest"][7:],"release ZIP digest mismatch")
    paths={}
    for p in root.rglob("*"):
        need(not p.is_symlink(),"linked release member")
        if p.is_file():
            paths[str(p.relative_to(root))]=sha(p.read_bytes())
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        members=[n for n in z.namelist() if not n.endswith("/")]
        need(len(members)==len(set(members)) and set(members)==set(paths)
             and sum(z.getinfo(n).file_size for n in members)<=64*1024*1024,
             "existing release artifact member mismatch")
        need(all(sha(z.read(n))==paths[n] for n in members),"existing release artifact bytes differ")
    return True


def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode", choices=("inspect","prepare","publish","artifact-state"))
    p.add_argument("--root",default="assembly")
    p.add_argument("--name")
    p.add_argument("--incoming",default="incoming")
    p.add_argument("--receipt",default="reservation/receipt.json")
    a=p.parse_args();root=Path(a.root);incoming=Path(a.incoming);receipt=Path(a.receipt)
    try:
        if a.mode=="artifact-state":
            existing=artifact_state(root,a.name,os.environ["GITHUB_REPOSITORY"],int(os.environ["GITHUB_RUN_ID"]),os.environ["GITHUB_SHA"])
            with open(os.environ["GITHUB_OUTPUT"],"a") as f:
                f.write("existing="+str(existing).lower()+"\n")
            print("existing release artifact verified" if existing else "new release artifact required")
        elif a.mode=="inspect":
            result=inspect_shards(incoming,parse(receipt.read_bytes()))
            print("verified independently curated rows:",len(result.splitlines()))
        elif a.mode=="prepare":
            print(json.dumps(prepare(root,incoming,receipt),sort_keys=True))
        else:
            commit=publish(root,incoming,receipt)
            print("dataset CYCLE committed or reconciled",commit)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError,zipfile.BadZipFile):
        print("dataset publication/verification held; no blind retry",file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
