#!/usr/bin/env python3
"""Same-generation, same-run recovery. Only attested transport failures may
be retried automatically, once. A receipt is evidence, not write authority."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import zipfile

from ledger import load

ROLES = ["generate"] * 10 + ["curate"] * 4 + ["eval"] * 3 + ["quantize", "admin", "orchestrate"]
FLEET = list(range(10)) + list(range(14, 20))
CURATE = list(range(10, 14))
HEX64 = re.compile(r"[a-f0-9]{64}\Z")
HEX40 = re.compile(r"[a-f0-9]{40}\Z")
TRANSIENT_CODES = {6, 7, 18, 28, 52, 55, 56}
TRANSIENT_HTTP = {500, 502, 503, 504}
MAX_RETRY = 2
MAX_SHARD_RETRIES = 20  # standard-runner fleet only; exactly one attempt per missing shard
MAX_ARTIFACT_BYTES = 65536


class Stop(ValueError):
    pass


def need(v, reason):
    if not v:
        raise Stop(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode()


def pairs(xs):
    out = {}
    for k, v in xs:
        need(k not in out, "duplicate JSON key")
        out[k] = v
    return out


def parse(data):
    def bad(_):
        raise Stop("non-finite JSON")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=bad)


def transient(rc, http):
    """No retries on auth, billing/quota, TLS verification, 429, HTTP 4xx,
    integrity errors or arbitrary subprocess exits. Even timeouts must arise
    in the verified model download subprocess, not model inference."""
    return (type(rc) is int and type(http) is int
            and ((rc in TRANSIENT_CODES and (http == 0 or 200 <= http < 300))
                 or (rc == 22 and http in TRANSIENT_HTTP)))


def api(path, *, post=False):
    args = ["gh", "api", path]
    if post:
        args += ["--method", "POST"]
    return subprocess.check_output(args, timeout=60)


def github(path):
    return parse(api(path))


def checkout_sha():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def reserved(path, gen):
    entries = load(str(path))
    need(entries and entries[-1]["generation"] == gen, "ledger head is not this generation")
    active = {}
    for entry in entries:
        active[entry["generation"]] = entry
    pending = [i for i, e in active.items() if e.get("eval", {}).get("verdict") == "RESERVED"]
    entry = entries[-1]
    need(pending == [gen] and entry["eval"] == {"verdict": "RESERVED", "pending": True}
         and entry.get("data_hash") is None, "reservation no longer unique and pending")
    return entry["entry_hash"]


def make_receipt(ledger, *, repo, source, head, run, gen, seed, rows, strict, model_sha256, adapter_sha256):
    need(HEX40.fullmatch(source) and HEX40.fullmatch(head) and type(run) is int and run > 0
         and type(gen) is int and 0 <= gen < 10**9 and type(seed) is int and 0 <= seed <= 2147483647
         and type(rows) is int and 1 <= rows <= 200 and type(strict) is bool
         and HEX64.fullmatch(model_sha256) and (adapter_sha256=="none" or HEX64.fullmatch(adapter_sha256)),
         "invalid reservation configuration")
    return {"schema": "aios-reservation-receipt-v1", "repository": repo, "source_commit": source,
            "ledger_commit": head, "run_id": run, "generation": gen, "seed": seed,
            "rows": rows, "strict": strict, "model_sha256":model_sha256,"adapter_sha256":adapter_sha256, "ledger_sha256": sha(ledger.read_bytes()),
            "reservation": reserved(ledger, gen)}


def check_receipt(rec, repo, source, run):
    need(set(rec) == {"schema", "repository", "source_commit", "ledger_commit", "run_id", "generation",
                      "seed", "rows", "strict", "model_sha256", "adapter_sha256", "ledger_sha256", "reservation"}
         and rec["schema"] == "aios-reservation-receipt-v1" and rec["repository"].lower() == repo.lower()
         and rec["source_commit"] == source and rec["run_id"] == run and HEX40.fullmatch(source)
         and HEX40.fullmatch(rec["ledger_commit"]) and HEX64.fullmatch(rec["ledger_sha256"])
         and HEX64.fullmatch(rec["reservation"]) and type(rec["generation"]) is int
         and type(rec["seed"]) is int and type(rec["rows"]) is int and 1 <= rec["rows"] <= 200
         and 0 <= rec["generation"] < 10**9 and 0 <= rec["seed"] <= 2147483647
         and type(rec["strict"]) is bool and HEX64.fullmatch(rec["model_sha256"])
         and (rec["adapter_sha256"]=="none" or HEX64.fullmatch(rec["adapter_sha256"])), "invalid reservation receipt")


def live(rec, repo, source, run, get=github):
    """Check the exact current default-branch head and committed reservation.
    Only one ledger-only commit may follow workflow source."""
    check_receipt(rec, repo, source, run)
    root = f"repos/{repo}"
    meta = get(root)
    need(meta["fork"] is False and meta["default_branch"] == "main", "unsupported repository/default branch")
    ref = get(root + "/git/ref/heads/main")
    need(ref["ref"] == "refs/heads/main" and ref["object"]["sha"] == rec["ledger_commit"],
         "main head changed since reservation")
    if rec["ledger_commit"] != source:
        comparison = get(root + f"/compare/{source}...{rec['ledger_commit']}")
        need(comparison["status"] == "ahead" and comparison["ahead_by"] == 1
             and comparison["behind_by"] == 0 and comparison["base_commit"]["sha"] == source
             and len(comparison["files"]) == 1
             and comparison["files"][0]["filename"] == "ledger/ledger.jsonl"
             and comparison["files"][0]["status"] in ("modified", "added"), "non-ledger change since workflow source")
    result = get(root + "/contents/ledger/ledger.jsonl?ref=" + rec["ledger_commit"])
    need(result["encoding"] == "base64", "unexpected ledger encoding")
    data = base64.b64decode(result["content"].replace("\n", ""), validate=True)
    need(sha(data) == rec["ledger_sha256"], "committed ledger bytes mismatch")
    with tempfile.TemporaryDirectory() as d:
        ledger = Path(d) / "ledger.jsonl"
        ledger.write_bytes(data)
        need(reserved(ledger, rec["generation"]) == rec["reservation"], "reservation changed")
    # Second ref check narrows read races. It is not a write or atomic lock.
    need(get(root + "/git/ref/heads/main")["object"]["sha"] == rec["ledger_commit"], "main moved during checks")


def trusted_ci(repo, source, get=github):
    """Require a successful CI on exact code. Ledger-only first-parent commits
    may skip CI because GITHUB_TOKEN pushes do not trigger workflows."""
    root=f"repos/{repo}"
    current=source
    for _ in range(32):
        result=get(root+f"/actions/workflows/ci.yml/runs?head_sha={current}&per_page=100")
        runs=result["workflow_runs"]
        need(result["total_count"]==len(runs)<=100,"CI listing incomplete")
        if runs:
            newest=max(runs,key=lambda r:r["run_number"])
            need(sum(r["run_number"]==newest["run_number"] for r in runs)==1
                 and newest["head_sha"]==current and newest["head_branch"]=="main"
                 and newest["path"]==".github/workflows/ci.yml" and newest["status"]=="completed"
                 and newest["conclusion"]=="success","exact source CI not successful")
            return current
        commit=get(root+f"/commits/{current}")
        need(commit["sha"]==current and len(commit["parents"])==1 and len(commit["files"])==1
             and commit["files"][0]["filename"]=="ledger/ledger.jsonl"
             and commit["files"][0]["status"] in ("modified","added"),"unverified source changes; require CI")
        current=commit["parents"][0]["sha"]
        need(HEX40.fullmatch(current),"invalid CI ancestor")
    raise Stop("source CI ancestry limit exceeded")


def assert_run(run, repo, run_id):
    need(run["id"] == run_id and run["repository"]["full_name"].lower() == repo.lower()
         and run["head_repository"]["full_name"].lower() == repo.lower()
         and run["head_branch"] == "main" and run["path"] == ".github/workflows/evolve.yml"
         and run["event"] in ("workflow_dispatch", "schedule") and run["status"] == "completed"
         and run["conclusion"] == "failure" and run["run_attempt"] == 1
         and HEX40.fullmatch(run["head_sha"]), "run is not an eligible first-attempt failed evolve run")


def shard_name(i):
    return f"fleet ({i}, {ROLES[i]})" if i in FLEET else f"curate ({i}, {i-10}/4)"


def marker_name(i, attempt):
    return f"transient-shard-{i}-attempt-{attempt}"


def validate_marker(marker, rec, receipt_bytes, i):
    need(set(marker) == {"schema", "run_id", "attempt", "source_commit", "shard", "receipt_sha256",
                         "operation", "errors"}
         and marker["schema"] == "aios-transient-acquire-v1" and marker["run_id"] == rec["run_id"]
         and marker["attempt"] == 1 and marker["source_commit"] == rec["source_commit"]
         and marker["shard"] == i and marker["receipt_sha256"] == sha(receipt_bytes)
         and marker["operation"] == "fetch-parent-gguf"
         and type(marker["errors"]) is list and len(marker["errors"]) == 2
         and all(set(e) == {"curl_exit", "http"} and transient(e["curl_exit"], e["http"]) for e in marker["errors"]),
         "failure is not provably transient model acquisition")


def zip_json(meta, member, root, run_id, source, get_bytes=api):
    need(meta["expired"] is False and meta["workflow_run"]["id"] == run_id
         and meta["workflow_run"]["head_sha"] == source
         and 0 < meta["size_in_bytes"] <= MAX_ARTIFACT_BYTES
         and type(meta["id"]) is int and meta["id"] > 0
         and meta["digest"].startswith("sha256:") and HEX64.fullmatch(meta["digest"][7:]), "invalid receipt artifact")
    data = get_bytes(root + f"/actions/artifacts/{meta['id']}/zip")
    need(len(data) == meta["size_in_bytes"] and sha(data) == meta["digest"][7:], "artifact ZIP digest mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        need(z.namelist() == [member] and z.getinfo(member).file_size <= MAX_ARTIFACT_BYTES, "unexpected artifact contents")
        raw = z.read(member)
    return parse(raw), raw


def plan(*, repo, run_id, get=github, get_bytes=api):
    root = f"repos/{repo}"
    run = get(root + f"/actions/runs/{run_id}")
    assert_run(run, repo, run_id)
    source = run["head_sha"]
    jobs_meta = get(root + f"/actions/runs/{run_id}/attempts/1/jobs?per_page=100")
    jobs = jobs_meta["jobs"]
    need(len(jobs) == jobs_meta["total_count"] and len(jobs) <= 24, "incomplete or unexpected job set")
    by_name = {j["name"]: j for j in jobs}
    need(len(by_name) == len(jobs) and all(j["status"] == "completed" for j in jobs), "ambiguous or unfinished jobs")
    expected = {"reserve", "assemble", "publish"} | {shard_name(i) for i in FLEET + CURATE}
    # GitHub may collapse skipped downstream matrix to a single skipped job.
    collapsed=expected-{shard_name(i) for i in CURATE}|{"curate"}
    # Unified workflow adds one recovery-only job. Normal runs must skip it.
    if "recover" in by_name:
        need(by_name["recover"]["conclusion"] == "skipped", "normal run executed recovery controller")
        del by_name["recover"]
    else:
        need(run["event"] == "workflow_dispatch", "scheduled source lacks recovery isolation")
    need(set(by_name) in (expected,collapsed) and by_name["reserve"]["conclusion"] == "success"
         and by_name["assemble"]["conclusion"] == "skipped" and by_name["publish"]["conclusion"]=="skipped", "reserve/assemble/publish or job topology mismatch")
    if set(by_name)==collapsed:
        need(by_name["curate"]["conclusion"]=="skipped","collapsed curator not skipped")
        for i in CURATE:
            by_name[shard_name(i)]={"conclusion":"skipped"}
    failed = [i for i in FLEET + CURATE if by_name[shard_name(i)]["conclusion"] == "failure"]
    good = [i for i in FLEET + CURATE if by_name[shard_name(i)]["conclusion"] == "success"]
    skipped = [i for i in FLEET + CURATE if by_name[shard_name(i)]["conclusion"] == "skipped"]
    need(1 <= len(failed) <= MAX_SHARD_RETRIES and len(failed) + len(good) + len(skipped) == 20,
         "unsupported job conclusion")
    if any(i in FLEET for i in failed):
        need(set(skipped) == set(CURATE) and all(i in FLEET for i in good+failed), "unexpected downstream activity")
    else:
        need(all(i in good for i in FLEET) and not skipped, "fleet inconsistent with failed curator")
    for i in failed:
        j = by_name[shard_name(i)]
        failures = [s["name"] for s in j["steps"] if s["conclusion"] == "failure"]
        need(failures == ["Run ./.github/actions/model-setup"]
             and any(s["name"] == "Publish transient recovery marker" and s["conclusion"] == "success" for s in j["steps"]),
             "failure was not isolated to proven acquisition")
    listing = get(root + f"/actions/runs/{run_id}/artifacts?per_page=100")
    artifacts = listing["artifacts"]
    names = {a["name"]: a for a in artifacts}
    wanted = {"reservation-receipt"} | {f"shard-{i}" for i in good} | {marker_name(i, 1) for i in failed}
    need(listing["total_count"] == len(artifacts) == len(names) and set(names) == wanted,
         "artifact set includes missing or ambiguous successful/failed output")
    for i in good:
        a = names[f"shard-{i}"]
        need(a["expired"] is False and a["workflow_run"]["id"] == run_id
             and a["workflow_run"]["head_sha"] == source and a["digest"].startswith("sha256:")
             and HEX64.fullmatch(a["digest"][7:]) and a["size_in_bytes"] > 0, "successful shard is unavailable")
    rec, raw = zip_json(names["reservation-receipt"], "receipt.json", root, run_id, source, get_bytes)
    live(rec, repo, source, run_id, get)
    trusted_ci(repo,source,get)
    need(rec["strict"] is True, "automatic recovery requires strict real model mode")
    for i in failed:
        marker, _ = zip_json(names[marker_name(i, 1)], "transient.json", root, run_id, source, get_bytes)
        validate_marker(marker, rec, raw, i)
    assert_run(get(root + f"/actions/runs/{run_id}"), repo, run_id)
    need(get(root + "/git/ref/heads/main")["object"]["sha"] == rec["ledger_commit"], "head changed during recovery plan")
    return {"run_id": run_id, "attempt": 1, "next_attempt": MAX_RETRY,
            "generation": rec["generation"], "reservation": rec["reservation"],
            "preserve_shards": sorted(good), "retry_shards": sorted(failed),
            "pending_shards": sorted(skipped), "ledger_commit": rec["ledger_commit"],
            "source_commit": source, "action": "rerun-failed-jobs"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("create", "verify", "plan", "retry", "ci"))
    p.add_argument("--receipt", default="reservation/receipt.json")
    p.add_argument("--ledger", default="ledger/ledger.jsonl")
    p.add_argument("--run-id", type=int)
    p.add_argument("--generation", type=int)
    p.add_argument("--seed", type=int)
    p.add_argument("--rows", type=int)
    p.add_argument("--strict", choices=("true", "false"))
    p.add_argument("--model-sha256")
    p.add_argument("--adapter-sha256", default="none")
    a = p.parse_args()
    repo = os.environ["GITHUB_REPOSITORY"]
    source = os.environ["GITHUB_SHA"]
    run_id = a.run_id or int(os.environ["GITHUB_RUN_ID"])
    f = Path(a.receipt)
    if a.mode == "ci":
        print("verified CI source",trusted_ci(repo,source))
    elif a.mode == "create":
        rec = make_receipt(Path(a.ledger), repo=repo, source=source, head=checkout_sha(), run=run_id,
                           gen=a.generation, seed=a.seed, rows=a.rows, strict=a.strict=="true", model_sha256=a.model_sha256, adapter_sha256=a.adapter_sha256)
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f,"xb") as out:
            out.write(wire(rec))
        print("verified reservation receipt created")
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            with open(output,"a") as out:
                out.write("ledger_commit=" + rec["ledger_commit"] + "\n")
    elif a.mode == "verify":
        rec = parse(f.read_bytes())
        live(rec, repo, source, run_id)
        need((a.generation, a.seed, a.rows, a.strict=="true", a.model_sha256, a.adapter_sha256)
             == (rec["generation"], rec["seed"], rec["rows"], rec["strict"],rec["model_sha256"],rec["adapter_sha256"]), "workflow inputs differ from reservation")
        print("current reservation verified")
    else:
        # "retry" runs only in a separate workflow with trusted source and
        # actions:write, no contents write. Never retry the POST itself.
        result = plan(repo=repo, run_id=run_id)
        print(json.dumps(result, sort_keys=True))
        if a.mode == "retry":
            api(f"repos/{repo}/actions/runs/{run_id}/rerun-failed-jobs", post=True)
            print("single recovery request accepted; next attempt must be independently observed")


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        print(json.dumps({"recovery": "HOLD", "reason": str(exc)}))
        raise SystemExit(2)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile):
        print(json.dumps({"recovery": "HOLD", "reason": "metadata/receipt transport or validation error"}))
        raise SystemExit(2)
