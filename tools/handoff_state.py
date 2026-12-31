"""Deterministic generation handoff status. No model, network, writes or dispatch."""
from pathlib import Path
import hashlib, json, re
from ledger import load
from training_receipt import verify_receipt

def state(ledger_path, generation, *, handoff_dir=None, adapter_dir=None,
          return_path=None, expected_context=None):
    if type(generation) is not int or generation < 0:
        raise ValueError("invalid generation")
    entries=load(str(ledger_path))
    current=[e for e in entries if type(e.get("generation")) is int and e["generation"]==generation]
    if not current:
        return {"generation":generation,"state":"NOT_RESERVED","next":"wait_for_controller"}
    last=current[-1]
    verdict=last.get("eval",{}).get("verdict")
    if verdict=="CYCLE_FAIL":
        return {"generation":generation,"state":"FLEET_FAILED","next":"reconcile_and_backoff"}
    if verdict=="RESERVED":
        return {"generation":generation,"state":"FLEET_ACTIVE_OR_PENDING","next":"check_official_run"}
    if verdict!="CYCLE":
        raise ValueError("unknown generation state")
    if handoff_dir is None:
        return {"generation":generation,"state":"DATASET_READY","next":"verify_handoff"}
    root=Path(handoff_dir)
    manifest=json.loads((root/"handoff.json").read_text())
    if (manifest.get("schema")!="aios-colab-handoff-v1"
        or type(manifest.get("generation")) is not int or manifest["generation"]!=generation
        or manifest.get("dataset_sha256")!=last.get("data_hash")
        or manifest.get("cycle_receipt")!=last.get("entry_hash")
        or not re.fullmatch(r"[0-9a-f]{40}",manifest.get("source_commit",""))):
        raise ValueError("handoff does not bind the current cycle")
    if set(manifest.get("files",{}))!={"dataset.jsonl","dataset.sha256","ledger.jsonl","colab-complete.ipynb","SUPERVISED.md","TRAINING_RETURN.md"}:
        raise ValueError("unexpected handoff file set")
    for name,digest in manifest["files"].items():
        file=root/name
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 64*1024*1024:
            raise ValueError("missing, linked or oversize handoff file")
        if hashlib.sha256(file.read_bytes()).hexdigest()!=digest:
            raise ValueError("handoff hash mismatch")
    if manifest["files"]["dataset.jsonl"]!=last["data_hash"]:
        raise ValueError("dataset hash does not match receipt")
    selected=[]
    for line in (root/"dataset.jsonl").read_bytes().splitlines():
        row=json.loads(line)
        if row["role"] in ("generate","curate") and row["rung"]=="model-14b":
            if any(type(row[k]) is not str or not row[k].strip() for k in ("topic","text")):
                raise ValueError("invalid training row")
            selected.append({"prompt":row["topic"],"completion":row["text"]})
    selected_sha=hashlib.sha256(json.dumps(selected,sort_keys=True).encode()).hexdigest()
    if not selected or manifest.get("selected_dataset_sha256")!=selected_sha:
        raise ValueError("selected dataset hash mismatch")
    if return_path is None and adapter_dir is None and expected_context is None:
        return {"generation":generation,"state":"READY_FOR_SUPERVISED_TRAINING","next":"run_notebook_with_retained_context"}
    if return_path is None or adapter_dir is None or expected_context is None:
        raise ValueError("incomplete training return")
    if (expected_context.get("generation")!=generation or expected_context.get("source_commit")!=manifest["source_commit"]
        or expected_context.get("source_dataset_sha256")!=manifest["dataset_sha256"]
        or expected_context.get("dataset_sha256")!=selected_sha
        or expected_context.get("run_id")!=manifest.get("training_run_id")
        or expected_context.get("dataset_source")!="fleet-dataset"):
        raise ValueError("training context differs from current handoff")
    receipt=verify_receipt(return_path,adapter_dir,expected_context)
    return {"generation":generation,"state":"TRAINING_RETURNED_HOLD_PARENT",
            "next":"independent_execution_evaluation","steps":receipt["steps"],
            "training_loss":receipt["training_loss"]}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--ledger",required=True)
    p.add_argument("--generation",type=int,required=True);p.add_argument("--handoff")
    p.add_argument("--adapter");p.add_argument("--return-receipt");p.add_argument("--expected-context")
    a=p.parse_args()
    expected=json.loads(Path(a.expected_context).read_text()) if a.expected_context else None
    print(json.dumps(state(a.ledger,a.generation,handoff_dir=a.handoff,
                           adapter_dir=a.adapter,return_path=a.return_receipt,expected_context=expected),sort_keys=True))
