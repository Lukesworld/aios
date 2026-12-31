#!/usr/bin/env python3
"""Plan-only recovery of the exact legacy gen-0 reservation.

Never dispatch, retry, change budget, reset ledger, or append remote state.
Official metadata must be complete and fresh. Legacy RESERVED has no run ID;
only this one pinned reservation/head can be reconciled, and then only after
the owner pauses admissions and approves the append with a fresh branch CAS.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import time
import urllib.request

from ledger import entry_hash, load
from brake import decide

REPO = "Lukesworld/aios"
REF = "main"
WORKFLOW_ID = 474358318
HEAD = "870f3cd38391d0aa8c8bf010f21c27cba01aeda2"
RESERVATION = "e8f9a6f26d664e40faf27ea1de7893559d2084516eea7302449d54f485aece41"
GEN = 0
RUNS_PATH = f"/actions/workflows/{WORKFLOW_ID}/runs?branch={REF}&per_page=100"
FLEET_NAMES = {f"fleet ({i}, generate)" for i in range(10)} | {
    "fleet (14, eval)", "fleet (15, eval)", "fleet (16, eval)",
    "fleet (17, quantize)", "fleet (18, admin)", "fleet (19, orchestrate)"
}
TERMINAL_FAILURES = {"cancelled", "failure", "timed_out"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *unused): return None


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError("duplicate metadata field")
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError("nonstandard metadata constant")


def get(path):
    if not (path == RUNS_PATH or path == "/git/ref/heads/main"
            or re.fullmatch(r"/actions/runs/[1-9][0-9]{0,19}(/jobs\?per_page=100)?", path)):
        raise ValueError("unexpected metadata endpoint")
    request = urllib.request.Request("https://api.github.com/repos/" + REPO + path,
        headers={"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28",
                 "User-Agent":"AIOS-reservation-recovery/1"})
    with urllib.request.build_opener(NoRedirect()).open(request,timeout=15) as response:
        if response.headers.get("Link"): raise ValueError("paginated metadata incomplete")
        raw=response.read(4_000_001)
    if len(raw)>4_000_000: raise ValueError("metadata size exceeds bound")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)


def rows(packet,key):
    if type(packet) is not dict: raise ValueError("invalid metadata listing")
    result,total=packet.get(key),packet.get("total_count")
    if type(result) is not list or type(total) is not int or not 0<=total==len(result)<=100:
        raise ValueError("incomplete metadata listing")
    return result


def timestamp(value):
    if type(value) is not str: raise ValueError("missing timestamp")
    return datetime.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()


def validate_run(run):
    if (type(run) is not dict or type(run.get("id")) is not int or run["id"]<=0
            or type(run.get("run_number")) is not int or run["run_number"]<=0
            or run.get("workflow_id")!=WORKFLOW_ID or run.get("name")!="evolve"
            or run.get("path")!=".github/workflows/evolve.yml"
            or run.get("head_branch")!=REF
            or type(run.get("repository")) is not dict or run["repository"].get("full_name")!=REPO
            or type(run.get("head_repository")) is not dict or run["head_repository"].get("full_name")!=REPO):
        raise ValueError("wrong workflow/repository/ref")
    timestamp(run["created_at"])
    return run


def exact_ref(packet):
    if (type(packet) is not dict or packet.get("ref")!="refs/heads/main"
            or type(packet.get("object")) is not dict or packet["object"].get("type")!="commit"
            or packet["object"].get("sha")!=HEAD):
        raise ValueError("legacy reservation head is no longer current")


def select_run(listing, reservation):
    valid=[validate_run(row) for row in rows(listing,"workflow_runs")]
    if len({r["id"] for r in valid})!=len(valid) or len({r["run_number"] for r in valid})!=len(valid):
        raise ValueError("ambiguous workflow run history")
    newer=[r for r in valid if timestamp(r["created_at"])>=reservation["ts"]]
    if not newer: raise ValueError("no authoritative run after reservation")
    if any(r.get("status")!="completed" for r in valid):
        raise ValueError("active or queued evolve run: do not reconcile")
    selected=max(newer,key=lambda r:r["run_number"])
    if (selected.get("head_sha")!=HEAD or selected.get("event")!="workflow_dispatch"
            or type(selected.get("run_attempt")) is not int or selected["run_attempt"]!=1
            or selected.get("conclusion") not in TERMINAL_FAILURES):
        raise ValueError("newest evolve run does not prove this legacy reservation failed")
    return selected


def validate_jobs(packet, run_id):
    listing=rows(packet,"jobs")
    names={}
    ids=set()
    for job in listing:
        if (type(job) is not dict or type(job.get("id")) is not int or job["id"]<=0
                or job["id"] in ids or type(job.get("name")) is not str or job["name"] in names
                or job.get("run_id")!=run_id or job.get("status")!="completed"):
            raise ValueError("ambiguous/incomplete job metadata")
        ids.add(job["id"]); names[job["name"]]=job.get("conclusion")
    # Successful reserve plus started fleet proves generation 0 passed this
    # immutable workflow's expected-generation brake. No input guessing.
    if names.get("reserve")!="success" or not FLEET_NAMES.issubset(names):
        raise ValueError("cannot bind successful reserve and fleet jobs")
    if not any(names[n] in TERMINAL_FAILURES for n in FLEET_NAMES):
        raise ValueError("no observed fleet failure/cancellation")
    if any(n not in FLEET_NAMES|{"reserve","curate","assemble"} and not n.startswith("curate (") for n in names):
        raise ValueError("unexpected job name")
    if names.get("assemble") not in ("skipped","cancelled","failure","timed_out"):
        raise ValueError("assembly state does not prove failed generation")
    if any(c not in ("success","failure","cancelled","timed_out","skipped") for c in names.values()):
        raise ValueError("unexpected job conclusion")
    return names


def plan(entries, getter=get, now=None):
    now=int(time.time()) if now is None else now
    if (len(entries)!=1 or entries[0]["entry_hash"]!=RESERVATION
            or entries[0]["generation"]!=GEN or entries[0]["eval"]!={"pending":True,"verdict":"RESERVED"}
            or entry_hash(entries[0])!=RESERVATION or entries[0]["prev"]!="GENESIS"):
        raise ValueError("only exact legacy reservation is eligible")
    reservation=entries[0]
    exact_ref(getter("/git/ref/heads/main"))
    selected=select_run(getter(RUNS_PATH),reservation)
    rid=selected["id"]
    detail=validate_run(getter(f"/actions/runs/{rid}"))
    fields=("id","run_number","head_sha","status","conclusion","run_attempt","event","created_at")
    if any(detail.get(k)!=selected.get(k) for k in fields):
        raise ValueError("run metadata drift")
    if timestamp(detail["updated_at"])>now or timestamp(detail["updated_at"])<reservation["ts"]:
        raise ValueError("invalid terminal timestamp")
    jobs=validate_jobs(getter(f"/actions/runs/{rid}/jobs?per_page=100"),rid)
    # Repeat observations to detect visible drift. Separate public metadata
    # reads cannot prove atomic absence of a concurrent manual dispatch.
    again=select_run(getter(RUNS_PATH),reservation)
    if any(again.get(k)!=selected.get(k) for k in fields):
        raise ValueError("newer run or changing metadata")
    exact_ref(getter("/git/ref/heads/main"))
    evidence={"run_id":rid,"run_attempt":1,"run_conclusion":detail["conclusion"],
        "run_head_sha":HEAD,"reservation_entry_hash":RESERVATION,
        "job_conclusions":jobs,"checked_at":now}
    digest=hashlib.sha256(json.dumps(evidence,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    entry={"generation":GEN,"parent_hash":None,"data_hash":None,"artefact_hash":None,
        "eval":{"verdict":"CYCLE_FAIL","pending":False,"recovery":evidence,
                "recovery_evidence_sha256":digest},"prev":RESERVATION,"ts":now}
    entry["entry_hash"]=entry_hash(entry)
    allowed,reason=decide(entries+[entry],GEN+1,100,8,"on","dispatch",now)
    if allowed: raise ValueError("recovery must not bypass failure backoff")
    return {"mode":"plan-only","append_proposal":entry,"next_dispatch":{"allow":allowed,"reason":reason},
        "needs_owner_pause_and_fresh_cas":True,"remote_write_authorized":False,
        "warning":"Do not append while a manual dispatch can start. Confirm CONTINUOUS=off, no active evolve, current ref and unchanged ledger immediately before owner-approved append. Original reservation and daily spend remain."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger",default="ledger/ledger.jsonl")
    args=parser.parse_args()
    try:
        result=plan(load(Path(args.ledger)))
        print(json.dumps(result,sort_keys=True))
        return 0
    except (ValueError,OSError,KeyError,TypeError,RecursionError) as exc:
        print(json.dumps({"mode":"plan-only","blocked":True,"reason":str(exc)[:300],
                          "remote_write_authorized":False},sort_keys=True))
        return 1


if __name__=="__main__":
    raise SystemExit(main())
