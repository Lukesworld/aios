"""Validate auxiliary evaluation evidence as data; never execute candidate code."""
import argparse
import json
import os
from pathlib import Path
from publish_dataset import SECRET
from resume_guard import need, parse, sha

LIMIT=32*1024*1024

def rows(path):
    path=Path(path)
    need(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=LIMIT,"invalid auxiliary JSONL")
    raw=path.read_bytes()
    need(raw.endswith(b"\n"),"auxiliary JSONL missing newline")
    return raw,[parse(line) for line in raw.splitlines()]

def scan(path,field):
    _,items=rows(path)
    for item in items:
        t=item[field]
        need(type(t) is str and 0<len(t)<=16384
             and not SECRET.search(json.dumps(item,ensure_ascii=False)),
             "secret-like or invalid auxiliary output withheld")
    return len(items)

def inspect(incoming,heldout,receipt,run,attempt):
    need(type(run) is int and run>0 and type(receipt["run_id"]) is int
         and receipt["run_id"]==run and type(attempt) is int and attempt in (1,2),"invalid run")
    raw,expected=rows(heldout)
    ids=[x["id"] for x in expected]
    need(len(ids)>0 and len(set(ids))==len(ids),"ambiguous held-out task IDs")
    nodes=[]
    for name,adapter in (("parent","none"),("child-15",receipt["adapter_sha256"]),
                         ("child-16",receipt["adapter_sha256"])):
        shard=14+len(nodes)
        folder=Path(incoming)/f"shard-{shard}"
        need(folder.is_dir() and not folder.is_symlink(),"missing source artifact")
        p=folder/f"eval-candidates-{name}.jsonl"
        payload,items=rows(p)
        scan(p,"code")
        provider=Path(str(p)+".provenance.json")
        # Bound the small provenance receipt independently before parsing.
        need(provider.is_file() and not provider.is_symlink() and provider.stat().st_size<=65536,
             "invalid evaluation provenance")
        prov=parse(provider.read_bytes())
        producer=prov["attempt"]
        need(type(producer) is int and 1<=producer<=attempt,"invalid producing attempt")
        origin={"shard":shard,"run_id":run,"attempt":producer,"heldout_sha256":sha(raw)}
        for record in [prov,*items]:
            need(all(type(record.get(k)) is type(v) and record[k]==v for k,v in origin.items()),
                 "evaluation source mismatch")
        combo=sha(f"{receipt['model_sha256']}+{adapter}".encode())
        need(prov["role"]=="eval" and prov["generation"]==receipt["generation"]
             and prov["seed"]==receipt["seed"] and prov["rows"]==len(ids)
             and prov["sha256"]==sha(payload) and prov["combo_hash"]==combo
             and prov["adapter_sha256"]==adapter and prov["counts"]=={"model-14b":len(ids)},
             "evaluation evidence provenance mismatch")
        need([x["id"] for x in items]==ids,"missing, duplicate or reordered evaluation IDs")
        for item in items:
            need(item["generation"]==receipt["generation"] and item["rung"]=="model-14b"
                 and item["combo_hash"]==combo and item["adapter_sha256"]==adapter,
                 "wrong evaluation candidate identity")
        nodes.append({"attempt":producer,"shard":name,"candidate_rows":len(items),"sha256":sha(payload)})
    return {"evaluation_executed":False,"verdict":"HOLD_PARENT","evidence":nodes}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="mode",required=True)
    s=sub.add_parser("scan");s.add_argument("path");s.add_argument("field",choices=("text","code"))
    i=sub.add_parser("inspect");i.add_argument("--incoming",default="incoming")
    i.add_argument("--heldout",default="eval/heldout.jsonl");i.add_argument("--receipt",default="reservation/receipt.json")
    a=p.parse_args()
    if a.mode=="scan": print("verified output rows",scan(a.path,a.field))
    else:
        print(json.dumps(inspect(a.incoming,a.heldout,parse(Path(a.receipt).read_bytes()),int(os.environ["GITHUB_RUN_ID"]),int(os.environ["GITHUB_RUN_ATTEMPT"])),sort_keys=True))
