#!/usr/bin/env python3
"""Package the exact reviewed fleet dataset for a supervised Colab handoff.

The receipt is evidence, not authorization to run, train or publish. No API
tokens, remote calls or generated code execution are involved.
"""
import argparse, hashlib, json, re, shutil, subprocess
from pathlib import Path
from ledger import load

PIN = "870f3cd38391d0aa8c8bf010f21c27cba01aeda2"

def create(root, out, generation, commit, run_id):
    root, out = Path(root), Path(out)
    if type(generation) is not int or generation < 0 or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("generation or commit invalid")
    if not re.fullmatch(r"[1-9][0-9]{0,19}", str(run_id)):
        raise ValueError("invalid run ID")
    data = root/"dataset.jsonl"
    if data.stat().st_size > 64*1024*1024:
        raise ValueError("dataset too large")
    payload=data.read_bytes()
    digest=hashlib.sha256(payload).hexdigest()
    declared=(root/"dataset.sha256").read_text().split()
    if not payload or not declared or declared[0] != digest:
        raise ValueError("dataset hash mismatch")
    ledger=root/"ledger/ledger.jsonl"
    entries=load(str(ledger))
    matches=[e for e in entries if type(e.get("generation")) is int and e.get("generation")==generation and e.get("eval",{}).get("verdict")=="CYCLE"]
    if len(matches)!=1 or matches[0].get("data_hash")!=digest:
        raise ValueError("missing, ambiguous or mismatched CYCLE receipt")
    n=json.loads((root/"notebook/colab-complete.ipynb").read_text())
    source="".join(n["cells"][1]["source"])
    needle="pinned = '"+PIN+"'"
    if source.count(needle)!=1:
        raise ValueError("notebook template pin mismatch")
    n["cells"][1]["source"]=source.replace(needle,"pinned = '"+commit+"'").splitlines(True)
    for i, cell in enumerate(n["cells"]):
        if cell["cell_type"]=="code": compile("".join(cell["source"]),f"cell {i}","exec")
    out.mkdir(parents=True,exist_ok=False)
    (out/"dataset.jsonl").write_bytes(payload)
    (out/"dataset.sha256").write_text(digest+"  dataset.jsonl\n")
    shutil.copyfile(ledger,out/"ledger.jsonl")
    (out/"colab-complete.ipynb").write_text(json.dumps(n,indent=1,ensure_ascii=True)+"\n")
    instructions=(root/"notebook/SUPERVISED.md").read_text().replace(PIN,commit)
    (out/"SUPERVISED.md").write_text(instructions)
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir()}
    manifest={"schema":"aios-colab-handoff-v1","source_commit":commit,"run_id":str(run_id),"generation":generation,
              "dataset_sha256":digest,"cycle_receipt":matches[0]["entry_hash"],"files":hashes,
              "gpu_execution":"user-supervised","promotion":"HOLD_PARENT"}
    (out/"handoff.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    return manifest

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--generation",type=int,required=True); ap.add_argument("--run-id",required=True)
    ap.add_argument("--out",required=True)
    args=ap.parse_args()
    commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    # The ledger in the workspace must match the committed receipt exactly.
    if subprocess.check_output(["git","show","HEAD:ledger/ledger.jsonl"])!=Path("ledger/ledger.jsonl").read_bytes():
        raise ValueError("ledger differs from committed receipt")
    print(json.dumps(create(Path.cwd(),args.out,args.generation,commit,args.run_id),sort_keys=True))

if __name__=="__main__": main()
