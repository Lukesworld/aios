from pathlib import Path
import json,tempfile,unittest
from resume_guard import Stop,sha
import verify_auxiliary as v

class TestAuxiliary(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name)
        self.rec={"seed":7,"generation":1,"model_sha256":"a"*64,"adapter_sha256":"b"*64}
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
        p=self.root/f"eval-candidates-{name}.jsonl"
        raw="".join(json.dumps({"id":i,"code":code,"generation":1,"rung":rung,
                               "combo_hash":combo,"adapter_sha256":adapter})+"\n" for i in ids).encode()
        p.write_bytes(raw)
        Path(str(p)+".provenance.json").write_text(json.dumps({"role":"eval","seed":7,"generation":1,
             "rows":len(ids),"sha256":sha(raw),"combo_hash":combo,"adapter_sha256":adapter,
             "counts":{rung:len(ids)}}))
        return p
    def run_check(self):return v.inspect(self.root,self.held,self.rec)
    def test_three_distinct_evidence_sets_hold_parent(self):
        r=self.run_check();self.assertFalse(r["evaluation_executed"]);self.assertEqual(r["verdict"],"HOLD_PARENT")
        self.assertEqual([x["shard"] for x in r["evidence"]],["parent","child-15","child-16"])
    def test_missing_shard16(self):
        (self.root/"eval-candidates-child-16.jsonl").unlink()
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
        p=self.root/"eval-candidates-child-16.jsonl"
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
