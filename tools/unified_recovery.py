"""Single-workflow admission and recovery. Never dispatch a new generation.
A verified durable claim precedes the sole failed-job rerun POST.
"""
import argparse, json, os
from pathlib import Path
import subprocess
from ledger import load
import resume_guard as r

CLAIM=Path("recovery-claim/claim.json")
RECOVERY_CRON="37 * * * *"

def next_generation(path):
    entries=load(str(path))
    latest={e["generation"]:e for e in entries}
    return max((g for g,e in latest.items() if e["eval"]["verdict"] in
                ("CYCLE","CYCLE_FAIL","TRAINING_REVIEWED")),default=-1)+1

def context(repo, head, controller, get=r.github):
    r.need(type(controller) is int and controller>0 and r.HEX40.fullmatch(head),"invalid controller context")
    base=f"repos/{repo}"
    own=get(base+f"/actions/runs/{controller}")
    r.need(own["id"]==controller and own["path"]==".github/workflows/evolve.yml"
           and own["head_branch"]=="main" and own["head_sha"]==head
           and own["event"]=="schedule" and own["run_attempt"]==1
           and own["status"]=="in_progress"
           and own["repository"]["full_name"].lower()==repo.lower()
           and own["head_repository"]["full_name"].lower()==repo.lower(),"invalid recovery controller identity")
    r.need(get(base+"/branches/main")["protected"] is True,"main must be externally protected")
    r.need(get(base+"/git/ref/heads/main")["object"]["sha"]==head,"stale controller head")
    return base

def claims(base, target, get=r.github):
    r.need(type(target) is int and target>0,"invalid target run ID")
    name=f"recovery-claim-{target}"
    packet=get(base+"/actions/artifacts?name="+name+"&per_page=100")
    rows=packet["artifacts"]
    r.need(packet["total_count"]==len(rows)<=100 and all(a["name"]==name for a in rows),
           "ambiguous recovery claim listing")
    return rows

def recovery_only(base, run_id, get):
    packet=get(base+f"/actions/runs/{run_id}/attempts/1/jobs?per_page=100")
    rows=packet["jobs"]
    by={j["name"]:j for j in rows}
    r.need(packet["total_count"]==len(rows)==len(by)<=24
           and all(j["status"]=="completed" for j in rows),"ambiguous source job listing")
    return ("reserve" in by and "recover" in by
            and by["reserve"]["conclusion"]=="skipped"
            and by["recover"]["conclusion"] in ("failure","success","cancelled","timed_out")
            and all(j["conclusion"]=="skipped" for j in rows if j["name"]!="recover"))

def source_candidates(base,source,get):
    r.need(type(source) is str and r.HEX40.fullmatch(source),"invalid source filter")
    packet=get(base+"/actions/workflows/evolve.yml/runs?branch=main&head_sha="+source+"&per_page=100")
    rows=packet["workflow_runs"]
    repo=base.removeprefix("repos/")
    r.need(packet["total_count"]==len(rows)<=100 and len({x["id"] for x in rows})==len(rows)
           and all(type(x["id"]) is int and x["id"]>0 and x["head_sha"]==source
                   and x["head_branch"]=="main" and x["path"]==".github/workflows/evolve.yml"
                   and x["repository"]["full_name"].lower()==repo.lower()
                   and x["head_repository"]["full_name"].lower()==repo.lower() for x in rows),
           "incomplete or ambiguous source run listing")
    # Fail closed if competing work from the exact source is still active.
    if any(x["status"]!="completed" for x in rows): return []
    candidates=[x for x in rows if x["head_sha"]==source and x["head_branch"]=="main"
                and x["run_attempt"]==1 and x["conclusion"]=="failure"
                and x["event"] in ("workflow_dispatch","schedule")]
    candidates=[x for x in candidates if not recovery_only(base,x["id"],get)]
    r.need(len(candidates)<=1,"multiple failed source runs")
    return candidates


def discover(repo,head,controller,ledger,get=r.github,get_bytes=r.api):
    base=context(repo,head,controller,get)
    entries=load(str(ledger))
    if not entries or entries[-1]["eval"].get("verdict")!="RESERVED":
        return None
    generation=entries[-1]["generation"]
    reservation=r.reserved(ledger,generation)
    commit=get(base+"/commits/"+head)
    r.need(commit["sha"]==head and len(commit["parents"])==1 and len(commit["files"])==1
           and commit["files"][0]["filename"]=="ledger/ledger.jsonl"
           and commit["files"][0]["status"]=="modified","not a unique ledger-only reservation")
    source=commit["parents"][0]["sha"]
    r.need(r.HEX40.fullmatch(source),"invalid reservation parent")
    candidates=source_candidates(base,source,get)
    if not candidates: return None
    target=candidates[0]["id"]
    if claims(base,target,get): return None
    plan=r.plan(repo=repo,run_id=target,get=get,get_bytes=get_bytes)
    r.need(plan["ledger_commit"]==head and plan["reservation"]==reservation
           and plan["generation"]==generation,"retry plan does not bind live reservation")
    return {"schema":"aios-unified-recovery-claim-v1","controller":controller,"head":head,"plan":plan}

def retry(claim,repo,head,controller,get=r.github,get_bytes=r.api,post=r.api,started=None):
    base=context(repo,head,controller,get)
    r.need(set(claim)=={"schema","controller","head","plan"}
           and claim["schema"]=="aios-unified-recovery-claim-v1"
           and claim["controller"]==controller and claim["head"]==head,"claim context mismatch")
    target=claim["plan"]["run_id"]
    r.need(type(target) is int and target>0 and target!=controller
           and claim["plan"]["ledger_commit"]==head,"invalid claimed target")
    rows=claims(base,target,get)
    r.need(len(rows)==1,"missing or competing durable claim")
    observed,_=r.zip_json(rows[0],"claim.json",base,controller,head,get_bytes)
    r.need(observed==claim,"claim bytes mismatch")
    source=claim["plan"]["source_commit"]
    before=source_candidates(base,source,get)
    r.need(len(before)==1 and before[0]["id"]==target,"source run selection changed before retry")
    plan=r.plan(repo=repo,run_id=target,get=get,get_bytes=get_bytes)
    r.need(plan==claim["plan"],"recovery plan changed after claim")
    r.need(source_candidates(base,source,get)==before,"source run listing changed during retry")
    r.need(claims(base,target,get)==rows,"claim list changed before retry")
    # The request is never retried. An uncertain outcome leaves the durable
    # claim in place; future recovery admissions refuse it (operator review).
    if started is not None:
        with Path(started).open("xb") as f:
            f.write(r.wire({"run_id":target,"controller":controller}))
            f.flush();os.fsync(f.fileno())
    post(base+f"/actions/runs/{target}/rerun-failed-jobs",post=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("next","discover","retry"))
    p.add_argument("--ledger",default="ledger/ledger.jsonl")
    a=p.parse_args()
    ledger=Path(a.ledger)
    if a.mode=="next": print(next_generation(ledger));return
    repo=os.environ["GITHUB_REPOSITORY"]
    head=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    r.need(head==os.environ["GITHUB_SHA"],"controller source drift")
    controller=int(os.environ["GITHUB_RUN_ID"])
    # The run's trusted event payload must be the recovery cron, not a manual event.
    event=r.parse(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    r.need(os.environ["GITHUB_EVENT_NAME"]=="schedule" and event["schedule"]==RECOVERY_CRON,"not recovery schedule")
    if a.mode=="discover":
        claim=discover(repo,head,controller,ledger)
        with open(os.environ["GITHUB_OUTPUT"],"a") as out:
            if claim is None: out.write("retry=false\n");return
            CLAIM.parent.mkdir(exist_ok=True)
            with CLAIM.open("xb") as f:f.write(r.wire(claim))
            out.write(f"retry=true\nrun_id={claim['plan']['run_id']}\n")
    else:
        retry(r.parse(CLAIM.read_bytes()),repo,head,controller,started=CLAIM.parent/"post.started")
        print("single failed-job recovery request accepted; observe same run attempt")

if __name__=="__main__":
    try:main()
    except (r.Stop, OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as e:
        print("HOLD: recovery admission or transport not verified")
        raise SystemExit(2)
