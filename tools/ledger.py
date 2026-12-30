#!/usr/bin/env python3
"""Hash-chained generation ledger. Append is fsync'd; --verify re-walks the
chain and fails on any gap/tamper (restore integrity, lane3 finding 14)."""
import fcntl
import argparse, hashlib, json, os, sys, time
def entry_hash(e):
    body={k:v for k,v in e.items() if k!="entry_hash"}
    return hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
def load(path):
    if os.path.realpath(path)!=os.path.abspath(path): raise ValueError("ledger symlink")
    if not os.path.exists(path): return []
    entries=[]
    prev="GENESIS"
    with open(path) as f:
        for line in f:
            e=json.loads(line)
            if not line.endswith("\n") or e["prev"]!=prev or entry_hash(e)!=e["entry_hash"] or type(e["ts"])!=int or e["ts"]<=0:
                raise ValueError("invalid ledger")
            prev=e["entry_hash"]
            entries.append(e)
    return entries

def main():
    p=argparse.ArgumentParser(); p.add_argument("--ledger",required=True)
    p.add_argument("--generation",type=int); p.add_argument("--parent-hash")
    p.add_argument("--data-hash"); p.add_argument("--eval"); p.add_argument("--artefact-hash")
    p.add_argument("--verify",action="store_true"); a=p.parse_args()
    parent=os.path.dirname(os.path.abspath(a.ledger))
    if not a.verify: os.makedirs(parent,exist_ok=True)
    if not os.path.isdir(parent): return 1
    fd=os.open(parent,os.O_DIRECTORY|os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        return process(a)
    finally:
        os.close(fd)

def process(a):
    entries=load(a.ledger)
    if a.verify and not entries: return 1
    if not a.verify and (a.generation is None or a.generation<0): raise ValueError("invalid generation")
    if a.verify:
        prev=entries[-1]["entry_hash"]
        print(json.dumps({"verify":"OK","entries":len(entries),"head":prev})); return 0
    prev=entries[-1]["entry_hash"] if entries else "GENESIS"
    entry={"generation":a.generation,"parent_hash":a.parent_hash,"data_hash":a.data_hash,
           "eval":json.loads(a.eval),"artefact_hash":a.artefact_hash,"prev":prev,"ts":int(time.time())}
    entry["entry_hash"]=entry_hash(entry)
    os.makedirs(os.path.dirname(os.path.abspath(a.ledger)),exist_ok=True)
    with open(a.ledger,"a") as f:
        f.write(json.dumps(entry,sort_keys=True)+"\n"); f.flush(); os.fsync(f.fileno())
    print(json.dumps(entry)); return 0
if __name__=="__main__": sys.exit(main())
