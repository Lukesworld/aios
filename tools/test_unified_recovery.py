import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import resume_guard as r
import unified_recovery as u
from test_self_recovery import RecoveryFixture, REPO, SOURCE, HEAD, RUN, artifact
from ledger import entry_hash, load

CTRL=23456
class Fixture(RecoveryFixture):
    def __init__(self,path):
        super().__init__(path)
        self.run["event"]="schedule"
        self.jobs.append({"name":"recover","status":"completed","conclusion":"skipped","steps":[]})
        self.control={**self.run,"id":CTRL,"head_sha":HEAD,"status":"in_progress","conclusion":None}
        self.runs=[self.run]
        self.claims=[]
        self.protected=True
        self.extra_jobs={}
    def get(self,path):
        for rid, rows in self.extra_jobs.items():
            if path.endswith(f"/actions/runs/{rid}/attempts/1/jobs?per_page=100"):
                return {"jobs":copy.deepcopy(rows),"total_count":len(rows)}
        if path.endswith("/branches/main"): return {"protected":self.protected}
        if path.endswith(f"/actions/runs/{CTRL}"):return copy.deepcopy(self.control)
        if path.endswith(f"/commits/{HEAD}"):return {"sha":HEAD,"parents":[{"sha":SOURCE}],
            "files":[{"filename":"ledger/ledger.jsonl","status":"modified"}]}
        if "/actions/workflows/evolve.yml/runs?" in path:
            return {"total_count":len(self.runs),"workflow_runs":copy.deepcopy(self.runs)}
        if "/actions/artifacts?name=" in path:
            return {"total_count":len(self.claims),"artifacts":copy.deepcopy(self.claims)}
        return super().get(path)
    def discover(self):return u.discover(REPO,HEAD,CTRL,self.ledger,self.get,self.get_bytes)
    def claim(self,c):
        a,b=artifact(f"recovery-claim-{RUN}","claim.json",r.wire(c),987)
        a["workflow_run"]={"id":CTRL,"head_sha":HEAD}
        self.claims.append(a);self.blobs[987]=b
    def retry(self,c,post):
        return u.retry(c,REPO,HEAD,CTRL,self.get,self.get_bytes,post,started=self.ledger.parent/"post.started")

class UnifiedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.f=Fixture(Path(self.tmp.name))
    def tearDown(self):self.tmp.cleanup()
    def test_legacy_retry_removed(self):
        import contextlib,io
        from unittest.mock import patch
        with patch("sys.argv",["resume_guard.py","retry"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as result:r.main()
        self.assertEqual(result.exception.code,2)
    def test_valid_once(self):
        c=self.f.discover();self.assertEqual(c["plan"]["retry_shards"],[1])
        self.f.claim(c)
        post=Mock();self.f.retry(c,post)
        post.assert_called_once_with(f"repos/{REPO}/actions/runs/{RUN}/rerun-failed-jobs",post=True)
        self.assertIsNone(self.f.discover())
        with self.assertRaises(FileExistsError):self.f.retry(c,post)
        post.assert_called_once()
    def test_uncertain_post_claim_remains(self):
        c=self.f.discover();self.f.claim(c)
        post=Mock(side_effect=OSError("unknown outcome"))
        with self.assertRaises(OSError):self.f.retry(c,post)
        post.assert_called_once();self.assertIsNone(self.f.discover())
    def test_claim_required(self):
        c=self.f.discover();post=Mock()
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_competing_claim(self):
        c=self.f.discover();self.f.claim(c);self.f.claim(c);post=Mock()
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_unprotected_main(self):
        self.f.protected=False
        with self.assertRaises(r.Stop):self.f.discover()
    def test_stale_main(self):
        self.f.main="f"*40
        with self.assertRaises(r.Stop):self.f.discover()
    def test_active_run(self):
        self.f.runs.append({**self.f.run,"id":RUN+1,"status":"in_progress"})
        self.assertIsNone(self.f.discover())
    def test_ambiguous_failed(self):
        self.f.runs.append({**self.f.run,"id":RUN+1})
        self.f.extra_jobs[RUN+1]=self.f.jobs
        with self.assertRaises(r.Stop):self.f.discover()
    def test_failed_recovery_only_does_not_hide_normal_source(self):
        self.f.runs.append({**self.f.run,"id":RUN+1})
        self.f.extra_jobs[RUN+1]=[{"name":name,"status":"completed","conclusion":"failure" if name=="recover" else "skipped"}
                                  for name in ("reserve","fleet","curate","assemble","publish","recover")]
        self.assertEqual(self.f.discover()["plan"]["run_id"],RUN)
    def test_scheduled_normal_must_skip_recover(self):
        self.f.jobs[-1]["conclusion"]="success"
        with self.assertRaises(r.Stop):self.f.discover()
    def test_scheduled_normal_recover_missing(self):
        self.f.jobs.pop()
        with self.assertRaises(r.Stop):self.f.discover()
    def test_attempt_two_not_admitted(self):
        self.f.run["run_attempt"]=2
        self.assertIsNone(self.f.discover())
    def test_new_active_source_after_claim(self):
        c=self.f.discover();self.f.claim(c);post=Mock()
        self.f.runs.append({**self.f.run,"id":RUN+1,"status":"queued"})
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_new_competing_failure_after_claim(self):
        c=self.f.discover();self.f.claim(c);post=Mock()
        self.f.runs.append({**self.f.run,"id":RUN+1})
        self.f.extra_jobs[RUN+1]=self.f.jobs
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_controller_attempt_two_refused(self):
        c=self.f.discover();self.f.claim(c);post=Mock()
        self.f.control["run_attempt"]=2
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_target_source_drift_after_claim(self):
        c=self.f.discover();self.f.claim(c);post=Mock()
        self.f.run["head_sha"]="f"*40
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_foreign_source_listing_refused(self):
        self.f.runs.append({**self.f.run,"id":RUN+1,"head_sha":"f"*40})
        with self.assertRaises(r.Stop):self.f.discover()
    def test_invalid_claim_target_before_api_query(self):
        c=self.f.discover();c["plan"]["run_id"]="../other";post=Mock()
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_missing_receipt(self):
        self.f.artifacts=self.f.artifacts[1:]
        with self.assertRaises(r.Stop):self.f.discover()
    def test_wrong_claim_hash(self):
        c=self.f.discover();self.f.claim(c);self.f.claims[0]["digest"]="sha256:"+"0"*64;post=Mock()
        with self.assertRaises(r.Stop):self.f.retry(c,post)
        post.assert_not_called()
    def test_altered_plan(self):
        c=self.f.discover();bad=copy.deepcopy(c);bad["plan"]["generation"]=1;self.f.claim(bad);post=Mock()
        with self.assertRaises(r.Stop):self.f.retry(bad,post)
        post.assert_not_called()
    def test_next_from_advancing_fixture_not_live_ledger(self):
        self.assertEqual(u.next_generation(self.f.ledger),0)
        prev=load(self.f.ledger)[-1]
        completed={"generation":0,"parent_hash":None,"data_hash":"a"*64,"artefact_hash":"b"*64,
                   "eval":{"verdict":"CYCLE","training_pending":True},"prev":prev["entry_hash"],"ts":2}
        completed["entry_hash"]=entry_hash(completed)
        with self.f.ledger.open("a") as f:f.write(json.dumps(completed)+"\n")
        self.assertEqual(u.next_generation(self.f.ledger),1)

if __name__=="__main__":unittest.main()
