from pathlib import Path
import json,tempfile,unittest
from resume_guard import Stop,sha
import verify_auxiliary as v

class TestAuxiliary(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name)
        self.rec={"run_id":123,"seed":7,"generation":1,"model_sha256":"a"*64,"adapter_sha256":"b"*64}
        self.held=self.root/"heldout.jsonl"
        self.ids=["t0","t1"]
        self.held.write_text("".join(json.dumps({"id":i})+"\n" for i in self.ids))
        self.write("parent","none")
        self.write("child-15","b"*64)
        self.write("child-16","b"*64)
    def tearDown(self):self.t.cleanup()
    def write(self,name,adapter,*,ids=None,code="def answer():\n    return 1",rung="model-14b"):
        ids=self.ids if ids is None else ids
        combo=sha(f"{self.rec['model_sha256']}+{adapter}".encode())
        shard={"parent":14,"child-15":15,"child-16":16}[name]
        origin={"shard":shard,"run_id":123,"attempt":1,"heldout_sha256":sha(self.held.read_bytes())}
        folder=self.root/f"shard-{shard}"
        folder.mkdir(exist_ok=True)
        p=folder/f"eval-candidates-{name}.jsonl"
        raw="".join(json.dumps({**origin,"id":i,"code":code,"generation":1,"rung":rung,
                               "combo_hash":combo,"adapter_sha256":adapter})+"\n" for i in ids).encode()
        p.write_bytes(raw)
        Path(str(p)+".provenance.json").write_text(json.dumps({**origin,"role":"eval","seed":7,"generation":1,
             "rows":len(ids),"sha256":sha(raw),"combo_hash":combo,"adapter_sha256":adapter,
             "counts":{rung:len(ids)}}))
        return p
    def run_check(self):return v.inspect(self.root,self.held,self.rec,123,1)
    def test_three_distinct_evidence_sets_hold_parent(self):
        r=self.run_check();self.assertFalse(r["evaluation_executed"]);self.assertEqual(r["verdict"],"HOLD_PARENT")
        self.assertEqual([x["shard"] for x in r["evidence"]],["parent","child-15","child-16"])
    def test_real_producer_consumer_contract_with_mock_model(self):
        # Exercise the actual eval producer, not synthetic provenance alone.
        # Model response is deliberately identical for all three shards.
        from types import SimpleNamespace
        from unittest.mock import patch
        import importlib.util
        spec=importlib.util.spec_from_file_location("aux_model_shard",Path(__file__).resolve().parents[1]/"data/model_shard.py")
        ms=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ms)
        self.held.write_text("".join(json.dumps({"id":i,"prompt":"return one"})+"\n" for i in self.ids))
        for name,shard,adapter,attempt in (("parent",14,"none",1),("child-15",15,"b"*64,1),("child-16",16,"b"*64,2)):
            out=self.root/f"shard-{shard}"/f"eval-candidates-{name}.jsonl"
            a=SimpleNamespace(eval_candidates=str(self.held),out=str(out),seed=7,generation=1,require_model=True)
            combo=sha(f"{self.rec['model_sha256']}+{adapter}".encode())
            with patch.dict("os.environ",{"EVAL_SHARD":str(shard),"GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":str(attempt)}), patch.object(ms,"_try_rungs",return_value=("def answer(): return 1","model-14b")):
                self.assertEqual(ms.eval_candidates(a,[("model-14b","test","unused")],None,combo,adapter,1,0),0)
        result=v.inspect(self.root,self.held,self.rec,123,2)
        self.assertEqual([x["attempt"] for x in result["evidence"]],[1,1,2])
        self.assertFalse(result["evaluation_executed"])
        with self.assertRaises(Stop):v.inspect(self.root,self.held,self.rec,123,1)
    def test_copy(self):
        src=self.root/"shard-15"/"eval-candidates-child-15.jsonl"
        dst=self.root/"shard-16"/"eval-candidates-child-16.jsonl"
        dst.write_bytes(src.read_bytes())
        side=Path(str(dst)+".provenance.json")
        meta=json.loads(side.read_bytes())
        meta["sha256"]=sha(dst.read_bytes())
        side.write_text(json.dumps(meta))
        with self.assertRaises(Stop):self.run_check()
        side.write_bytes(Path(str(src)+".provenance.json").read_bytes())
        with self.assertRaises(Stop):self.run_check()
    def test_context(self):
        with self.assertRaises(Stop):v.inspect(self.root,self.held,self.rec,124,1)
        v.inspect(self.root,self.held,self.rec,123,2)
        self.held.write_bytes(b" "+self.held.read_bytes())
        with self.assertRaises(Stop):self.run_check()
    def test_missing_shard16(self):
        (self.root/"shard-16"/"eval-candidates-child-16.jsonl").unlink()
        with self.assertRaises(Stop):self.run_check()
    def test_duplicate_ids_in_child(self):
        self.write("child-16","b"*64,ids=["t0","t0"])
        with self.assertRaises(Stop):self.run_check()
    def test_wrong_adapter(self):
        self.write("child-16","none")
        with self.assertRaises(Stop):self.run_check()
    def test_fallback_refused(self):
        self.write("child-16","b"*64,rung="deterministic-fallback")
        with self.assertRaises(Stop):self.run_check()
    def test_tamper(self):
        p=self.root/"shard-16"/"eval-candidates-child-16.jsonl"
        p.write_bytes(p.read_bytes().replace(b"return 1",b"return 2"))
        with self.assertRaises(Stop):self.run_check()
    def test_secret_pattern_withheld(self):
        self.write("child-16","b"*64,code="ghp_"+"X"*36)
        with self.assertRaises(Stop):self.run_check()
    def test_secret_pattern_in_other_field_withheld(self):
        p=self.root/"scan.jsonl"
        p.write_text(json.dumps({"text":"APPROVE: valid","topic":"ghp_"+"X"*36,"generation":1})+"\n")
        with self.assertRaises(Stop):v.scan(p,"text")
    def test_never_execute_candidate(self):
        marker=self.root/"executed"
        self.write("child-16","b"*64,code=f"open({str(marker)!r},'w').write('bad')")
        self.assertEqual(self.run_check()["verdict"],"HOLD_PARENT")
        self.assertFalse(marker.exists())
if __name__=="__main__": unittest.main()
