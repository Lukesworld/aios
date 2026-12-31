"""Synthetic fixtures: verify state transitions, never claim live training."""
import hashlib,json,tempfile,unittest,shutil
from pathlib import Path
from ledger import entry_hash
from make_colab_handoff import create
from training_receipt import create_receipt
from handoff_state import state

class Test(unittest.TestCase):
    def test_pass_and_denials(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/"ledger").mkdir();(p/"notebook").mkdir()
            ledger=p/"ledger/ledger.jsonl"
            def append(verdict,data=None):
                old=ledger.read_text() if ledger.exists() else ""
                prev=json.loads(old.splitlines()[-1])["entry_hash"] if old else "GENESIS"
                r={"generation":0,"data_hash":data,"eval":{"verdict":verdict},"prev":prev,"ts":1}
                r["entry_hash"]=entry_hash(r);ledger.write_text(old+json.dumps(r)+"\n")
            self.assertEqual(state(ledger,0)["state"],"NOT_RESERVED")
            append("RESERVED")
            self.assertEqual(state(ledger,0)["state"],"FLEET_ACTIVE_OR_PENDING")
            data=b'{"role":"generate","rung":"model-14b","topic":"add","text":"a+b"}\n'
            digest=hashlib.sha256(data).hexdigest()
            (p/"dataset.jsonl").write_bytes(data);(p/"dataset.sha256").write_text(digest)
            append("CYCLE",digest)
            self.assertEqual(state(ledger,0)["state"],"DATASET_READY")
            source=Path(__file__).resolve().parents[1]/"notebook"
            for name in ("colab-complete.ipynb","SUPERVISED.md","TRAINING_RETURN.md"):
                shutil.copyfile(source/name,p/"notebook"/name)
            sha="1"*40
            handoff=create(p,p/"out",0,sha,12)
            self.assertEqual(state(ledger,0,handoff_dir=p/"out")["state"],"READY_FOR_SUPERVISED_TRAINING")
            adapter=p/"adapter";adapter.mkdir();(adapter/"adapter_config.json").write_text("{}")
            (adapter/"adapter_model.safetensors").write_bytes(b"not real weights")
            exp=dict(generation=0,dataset_sha256=hashlib.sha256(json.dumps([{"prompt":"add","completion":"a+b"}],sort_keys=True).encode()).hexdigest(),source_commit=sha,run_id=handoff["training_run_id"],
                     dataset_source="fleet-dataset",source_dataset_sha256=digest,
                     model="Qwen/Qwen2.5-Coder-14B-Instruct",rung="14B-NF4")
            create_receipt(exp,2,.5,adapter,p/"receipt")
            result=state(ledger,0,handoff_dir=p/"out",adapter_dir=adapter,return_path=p/"receipt",expected_context=exp)
            self.assertEqual(result["state"],"TRAINING_RETURNED_HOLD_PARENT")
            self.assertEqual(result["next"],"independent_execution_evaluation")
            with self.assertRaises(ValueError):
                state(ledger,0,handoff_dir=p/"out",adapter_dir=adapter,return_path=p/"receipt",expected_context={**exp,"run_id":"c"*32})
            with self.assertRaises(ValueError):
                state(ledger,0,handoff_dir=p/"out",adapter_dir=adapter,return_path=p/"receipt",expected_context={**exp,"dataset_sha256":"a"*64})
            (p/"out/dataset.jsonl").write_bytes(b"tampered")
            with self.assertRaises(ValueError):state(ledger,0,handoff_dir=p/"out")
if __name__=="__main__": unittest.main()
