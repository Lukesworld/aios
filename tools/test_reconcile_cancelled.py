"""Deterministic exact-reservation recovery tests; no network/remote writes."""
import copy
import json
import unittest
from unittest.mock import Mock

import reconcile_cancelled as r
from ledger import entry_hash
from brake import decide


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        # The legacy recovery contract is fixed to the exact original reservation.
        # Tests must not depend on the advancing live ledger.
        reservation={"artefact_hash":None,"data_hash":None,"eval":{"pending":True,"verdict":"RESERVED"},
                     "generation":0,"parent_hash":None,"prev":"GENESIS","ts":1798636423}
        reservation["entry_hash"]=entry_hash(reservation)
        self.assertEqual(reservation["entry_hash"],r.RESERVATION)
        self.entries=[reservation]
        self.now=self.entries[0]["ts"]+7200
        self.run={"id":52906402425,"run_number":3,"workflow_id":r.WORKFLOW_ID,"name":"evolve",
             "path":".github/workflows/evolve.yml","head_branch":"main","head_sha":r.HEAD,
             "repository":{"full_name":r.REPO},"head_repository":{"full_name":r.REPO},
             "status":"completed","conclusion":"cancelled","event":"workflow_dispatch","run_attempt":1,
             "created_at":"2026-12-31T05:09:20Z","updated_at":"2026-12-31T06:05:30Z"}
        self.now=max(self.now,int(r.timestamp(self.run["updated_at"]))+1)
        names={"reserve":"success",**{n:"cancelled" for n in r.FLEET_NAMES},
               "curate":"skipped","assemble":"skipped"}
        names.update({"fleet (19, orchestrate)":"success","fleet (9, generate)":"success","fleet (8, generate)":"success"})
        self.jobs={"total_count":len(names),"jobs":[{"id":i+1,"name":n,"status":"completed",
                 "conclusion":c,"run_id":self.run["id"]} for i,(n,c) in enumerate(sorted(names.items()))]}
        self.ref={"ref":"refs/heads/main","object":{"sha":r.HEAD,"type":"commit"}}
        self.listing={"total_count":1,"workflow_runs":[self.run]}

    def getter(self,path):
        return {r.RUNS_PATH:self.listing,"/git/ref/heads/main":self.ref,
                "/actions/runs/52906402425":self.run,
                "/actions/runs/52906402425/jobs?per_page=100":self.jobs}[path]

    def test_real_failure_proposal_preserves_reservation_and_backoff(self):
        before=copy.deepcopy(self.entries)
        packet=r.plan(self.entries,self.getter,self.now)
        self.assertEqual(before,self.entries)
        self.assertFalse(packet["remote_write_authorized"])
        entry=packet["append_proposal"]
        self.assertEqual(entry["prev"],r.RESERVATION)
        self.assertEqual(entry["entry_hash"],entry_hash(entry))
        self.assertEqual(entry["eval"]["verdict"],"CYCLE_FAIL")
        self.assertFalse(packet["next_dispatch"]["allow"])
        self.assertIn("backoff",packet["next_dispatch"]["reason"])
        self.assertFalse(decide(self.entries+[entry],1,100,1,"on","dispatch",self.now+3601)[0])
        self.assertTrue(decide(self.entries+[entry],1,100,8,"on","dispatch",self.now+3601)[0])

    def test_new_running_work_refuses_before_terminal_analysis(self):
        new={**self.run,"id":52914754910,"run_number":4,"status":"in_progress","conclusion":None}
        self.listing={"total_count":2,"workflow_runs":[new,self.run]}
        with self.assertRaisesRegex(ValueError,"active or queued"):r.plan(self.entries,self.getter,self.now)

    def test_pagination_refused(self):
        self.listing["total_count"]=2
        with self.assertRaisesRegex(ValueError,"incomplete"):r.plan(self.entries,self.getter,self.now)

    def test_foreign_ref_wrong_workflow_or_rerun_refused(self):
        original=copy.deepcopy(self.run)
        for field,value in (("head_branch","dev"),("workflow_id",1),("run_attempt",2),
                            ("head_sha","f"*40),("conclusion","success")):
            self.run.clear();self.run.update(original);self.run[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):r.plan(self.entries,self.getter,self.now)

    def test_wrong_reservation_and_moved_ref_refused(self):
        fake=copy.deepcopy(self.entries);fake[0]["eval"]["pending"]=False
        with self.assertRaises(ValueError):r.plan(fake,self.getter,self.now)
        self.ref["object"]["sha"]="f"*40
        with self.assertRaisesRegex(ValueError,"no longer current"):r.plan(self.entries,self.getter,self.now)

    def test_incomplete_or_successful_assembly_refused(self):
        original=copy.deepcopy(self.jobs)
        for mutation in ("missing","success","wrong_run"):
            self.jobs=copy.deepcopy(original)
            if mutation=="missing": self.jobs["jobs"].pop();self.jobs["total_count"]-=1
            elif mutation=="success":
                next(x for x in self.jobs["jobs"] if x["name"]=="assemble")["conclusion"]="success"
            else: self.jobs["jobs"][0]["run_id"]=99
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):r.plan(self.entries,self.getter,self.now)

    def test_finalized_legacy_reservation_cannot_be_recovered_again(self):
        completed={"artefact_hash":"a"*64,"data_hash":"b"*64,"eval":{"verdict":"CYCLE"},
                   "generation":0,"parent_hash":None,"prev":r.RESERVATION,"ts":self.now}
        completed["entry_hash"]=entry_hash(completed)
        getter=Mock(side_effect=AssertionError("must refuse before network"))
        with self.assertRaisesRegex(ValueError,"only exact legacy reservation"):
            r.plan(self.entries+[completed],getter,self.now)
        getter.assert_not_called()

    def test_new_run_during_check_refused(self):
        counter=0
        def drift(path):
            nonlocal counter
            if path==r.RUNS_PATH:
                counter+=1
                if counter==2:return {"total_count":2,"workflow_runs":[self.run,{**self.run,"id":52914754910,"run_number":4,"status":"queued","conclusion":None}]}
            return self.getter(path)
        with self.assertRaisesRegex(ValueError,"active or queued"):r.plan(self.entries,drift,self.now)


if __name__=="__main__": unittest.main()
