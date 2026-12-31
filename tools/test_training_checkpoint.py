"""Pure-CPU synthetic checkpoint tests; no real pickle deserialization."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest
from training_checkpoint import *
from training_checkpoint import _canonical
from training_receipt import create_receipt

TRAINING=dict(generation=11,dataset_sha256='a'*64,source_commit='b'*40,
    run_id='c'*32,dataset_source='fleet-dataset',source_dataset_sha256='d'*64,
    model='Qwen/Qwen2.5-Coder-14B-Instruct',rung='14B-NF4')

class Checkpoints(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.drive=self.root/'MyDrive';self.drive.mkdir()
        self.run=private_run_dir(self.drive,TRAINING)
        self.ctx=checkpoint_context(TRAINING,'e'*40,{'batch':1,'seed':0})
        self.local=self.root/'local';self.local.mkdir()
        self.dest=self.root/'restore';self.dest.mkdir()
    def tearDown(self):self.temp.cleanup()
    def fixture(self,step):
        p=self.local/f'checkpoint-{step}';p.mkdir()
        for name in REQUIRED-{'trainer_state.json'}:
            (p/name).write_bytes(('fixture-not-model-'+name).encode())
        (p/'trainer_state.json').write_text(json.dumps({'global_step':step,'max_steps':20}))
        return p
    def save(self,step=3):
        return save_checkpoint(self.fixture(step),self.run,self.ctx,step)
    def test_checkpoint_restore_exact(self):
        r=self.save()
        p,s=restore_latest(self.run,self.ctx,r['digest'],self.dest)
        self.assertEqual(s,3);self.assertEqual({x.name for x in p.iterdir()},REQUIRED)
        for name in REQUIRED:
            self.assertEqual((p/name).read_bytes(),(self.local/'checkpoint-3'/name).read_bytes())
    def test_missing_anchor(self):
        self.save()
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,'',self.dest)
    def test_manifest_tamper(self):
        m=self.save(); p=self.run/m['name']/'checkpoint.json'
        body=json.loads(p.read_text());body['step']=4;p.write_bytes(_canonical(body))
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,m['digest'],self.dest)
    def test_artifact_tamper(self):
        m=self.save();(self.run/m['name']/'optimizer.pt').write_bytes(b'evil bytes')
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,m['digest'],self.dest)
    def test_malicious_rehash_not_authority(self):
        m=self.save();p=self.run/m['name'];bad=p/'optimizer.pt';bad.write_bytes(b'altered')
        manifest=json.loads((p/'checkpoint.json').read_text());manifest['files']['optimizer.pt']={'sha256':hashlib.sha256(bad.read_bytes()).hexdigest(),'bytes':bad.stat().st_size}
        (p/'checkpoint.json').write_bytes(_canonical(manifest))
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,m['digest'],self.dest)
    def test_stale_anchor(self):
        a=self.save(3);b=self.save(6)
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,a['digest'],self.dest)
        _,step=restore_latest(self.run,self.ctx,b['digest'],self.dest);self.assertEqual(step,6)
    def test_partial_stage_not_eligible(self):
        m=self.save();d=self.run/('.pending-checkpoint-9-'+'a'*32);d.mkdir();(d/'optimizer.pt').write_bytes(b'partial')
        p,s=restore_latest(self.run,self.ctx,m['digest'],self.dest);self.assertEqual(s,3)
    def test_partial_final_directory_fail_closed(self):
        m=self.save();d=self.run/('checkpoint-9-'+'a'*32);d.mkdir()
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,m['digest'],self.dest)
    def test_context_mismatch(self):
        m=self.save()
        configs=[checkpoint_context(dict(TRAINING,dataset_sha256='f'*64),'e'*40,{'batch':1,'seed':0}),
            checkpoint_context(TRAINING,'f'*40,{'batch':1,'seed':0}),
            checkpoint_context(TRAINING,'e'*40,{'batch':2,'seed':0}),
            checkpoint_context(dict(TRAINING,source_commit='a'*40),'e'*40,{'batch':1,'seed':0})]
        for ctx in configs:
            with self.subTest(ctx=ctx),self.assertRaises(ValueError):restore_latest(self.run,ctx,m['digest'],self.dest)
    def test_unexpected_files(self):
        p=self.fixture(3);(p/'execute.py').write_text("raise AssertionError()")
        with self.assertRaises(ValueError):save_checkpoint(p,self.run,self.ctx,3)
    def test_missing_file(self):
        p=self.fixture(3);(p/'scheduler.pt').unlink()
        with self.assertRaises(ValueError):save_checkpoint(p,self.run,self.ctx,3)
    def test_symlink_file(self):
        p=self.fixture(3);(p/'optimizer.pt').unlink();(p/'optimizer.pt').symlink_to(p/'scheduler.pt')
        with self.assertRaises(ValueError):save_checkpoint(p,self.run,self.ctx,3)
    def test_wrong_trainer_state(self):
        p=self.fixture(3);(p/'trainer_state.json').write_text('{"global_step":2}')
        with self.assertRaises(ValueError):save_checkpoint(p,self.run,self.ctx,3)
    def test_no_overwrite_or_replay(self):
        self.save(3);self.save(6)
        with self.assertRaises(ValueError):save_checkpoint(self.local/'checkpoint-3',self.run,self.ctx,3)
    def test_return_save_and_verify(self):
        adapter=self.root/'adapter';adapter.mkdir()
        for name in ['adapter_config.json','adapter_model.safetensors']:(adapter/name).write_bytes(b'fixture')
        p=self.root/'training-return.json';create_receipt(TRAINING,8,.125,adapter,p)
        r=save_training_return(self.run,self.ctx,adapter,p)
        self.assertEqual(r,verify_saved_return(self.run,self.ctx))
        self.assertEqual(r,save_training_return(self.run,self.ctx,adapter,p))
        (r['path']/'adapter_model.safetensors').write_bytes(b'changed')
        with self.assertRaises(ValueError):verify_saved_return(self.run,self.ctx)
    def test_private_paths(self):
        self.assertEqual(self.run,self.drive/'AIOS-private-training/generation-11'/TRAINING['run_id'])
        with self.assertRaises(ValueError):private_run_dir(self.drive,dict(TRAINING,run_id='../outside'))
    def test_duplicate_fields(self):
        m=self.save();p=self.run/m['name']/'checkpoint.json'
        p.write_bytes(p.read_bytes().replace(b'"step":3',b'"step":3,"step":3'))
        with self.assertRaises(ValueError):restore_latest(self.run,self.ctx,m['digest'],self.dest)
if __name__=='__main__':unittest.main(verbosity=2)
