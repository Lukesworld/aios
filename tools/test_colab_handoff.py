import hashlib,json,shutil,tempfile,unittest
from pathlib import Path
from ledger import entry_hash
from make_colab_handoff import create

class Handoff(unittest.TestCase):
    def test_bundle_and_reject_bad_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"ledger").mkdir(); (root/"notebook").mkdir()
            source=Path(__file__).resolve().parents[1]/"notebook"
            for name in ("colab-complete.ipynb","SUPERVISED.md","TRAINING_RETURN.md"):
                shutil.copyfile(source/name,root/"notebook"/name)
            data=b'{"role":"generate","rung":"model-14b","topic":"add","text":"a+b"}\n'
            digest=hashlib.sha256(data).hexdigest()
            (root/"dataset.jsonl").write_bytes(data)
            (root/"dataset.sha256").write_text(digest)
            receipt={"generation":0,"data_hash":digest,"eval":{"verdict":"CYCLE"},"prev":"GENESIS","ts":1}
            receipt["entry_hash"]=entry_hash(receipt)
            ledger=root/"ledger/ledger.jsonl"
            ledger.write_text(json.dumps(receipt)+"\n")
            sha="1"*40
            m=create(root,root/"out",0,sha,12)
            assert m["source_commit"]==sha and m["gpu_execution"]=="user-supervised"
            assert "pinned = '"+sha+"'" in "".join(json.loads((root/"out/colab-complete.ipynb").read_text())["cells"][1]["source"])
            for f,h in m["files"].items(): assert hashlib.sha256((root/"out"/f).read_bytes()).hexdigest()==h
            with self.assertRaises(ValueError): create(root,root/"badgen",1,sha,12)
            (root/"dataset.sha256").write_text("wrong")
            with self.assertRaises(ValueError): create(root,root/"badhash",0,sha,12)
            (root/"dataset.sha256").write_text(digest)
            receipt["data_hash"]="2"*64;receipt["entry_hash"]=entry_hash(receipt)
            ledger.write_text(json.dumps(receipt)+"\n")
            with self.assertRaises(ValueError): create(root,root/"badreceipt",0,sha,12)
            assert not (root/"badreceipt").exists()

if __name__=="__main__": unittest.main()
