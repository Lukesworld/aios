"""Actual cell8 end-to-end with mocked ML/Drive, not real training evidence."""
from pathlib import Path
from unittest.mock import patch
import contextlib, hashlib, importlib.metadata, io, json, os, runpy, sys, tempfile, time, types

root=Path(__file__).resolve().parents[1]
notebook=json.loads((root/'notebook/colab-complete.ipynb').read_text())
cell=''.join(notebook['cells'][8]['source'])
source_commit='b'*40

class Model:
    config=types.SimpleNamespace(use_cache=True)
    def print_trainable_parameters(self):pass
class Tok:
    eos_token='<EOS>'
    def save_pretrained(self,path):pass
class Callback:pass
class Trainer:
    seen_resume=[]
    started=0
    def __init__(self,**kw):
        self.args=kw['args'];self.callbacks=kw.get('callbacks',[])
        self.state=types.SimpleNamespace(global_step=5,max_steps=5)
    def train(self,resume_from_checkpoint=None):
        Trainer.started+=1
        Trainer.seen_resume.append(resume_from_checkpoint)
        if resume_from_checkpoint:
            p=Path(resume_from_checkpoint)
            assert p.name=='checkpoint-2'
            assert (p/'optimizer.pt').read_bytes()==b'fixture optimizer state'
            assert json.loads((p/'trainer_state.json').read_text())['global_step']==2
        return types.SimpleNamespace(global_step=5,training_loss=.125,metrics={'train_loss':.125})
    def save_model(self,path):
        p=Path(path);p.mkdir(parents=True)
        (p/'adapter_model.safetensors').write_bytes(b'fixture adapter')
        (p/'adapter_config.json').write_text('{}')
class Interrupted(Trainer):
    def train(self,resume_from_checkpoint=None):
        assert resume_from_checkpoint is None
        Trainer.started+=1
        p=Path(self.args.output_dir)/'checkpoint-2';p.mkdir()
        for name in ('adapter_model.safetensors','adapter_config.json','optimizer.pt','scheduler.pt','rng_state.pth'):
            (p/name).write_bytes(b'fixture optimizer state' if name=='optimizer.pt' else b'fixture')
        (p/'trainer_state.json').write_text('{"global_step":2,"max_steps":5}')
        self.state.global_step=2
        for cb in self.callbacks:cb.on_save(self.args,self.state,object())
        raise RuntimeError('fixture interruption after checkpoint')

def invoke(code,klass,flags,drive_path):
    mounts=[]
    mods={'peft':types.SimpleNamespace(LoraConfig=lambda **kw:None,get_peft_model=lambda m,l:m,prepare_model_for_kbit_training=lambda m,**kw:m),
          'datasets':types.SimpleNamespace(Dataset=types.SimpleNamespace(from_list=lambda x:x)),
          'trl':types.SimpleNamespace(SFTTrainer=klass,SFTConfig=lambda **kw:types.SimpleNamespace(**kw)),
          'transformers':types.SimpleNamespace(TrainerCallback=Callback),
          'google.colab':types.SimpleNamespace(drive=types.SimpleNamespace(mount=lambda path,**kw:mounts.append(path)))}
    scope=dict(ready=True,Path=Path,hashlib=hashlib,json=json,os=os,runpy=runpy,time=time,
        DRIVE_OK=False,model=Model(),tok=Tok(),rows=[dict(prompt='Add',completion='a+b')],
        dataset_source='fleet-dataset',source_dataset_hash='d'*64,dataset_hash='a'*64,
        generation_id=11,repo=root,source_commit=source_commit,
        provenance={'rung':'14B-NF4','model_revision':'e'*40},checked_checkout=lambda r:source_commit)
    error=None
    with patch.dict(sys.modules,mods),patch.dict(os.environ,flags,clear=True),patch.object(importlib.metadata,'version',return_value='fixture-v1'),contextlib.redirect_stdout(io.StringIO()):
        try:exec(code,scope)
        except (RuntimeError,ValueError) as e:error=e
    return scope,error,mounts

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp);drive=d/'MyDrive';drive.mkdir()
    code=cell.replace('/content/gen0-ckpt',str(d/'gen0-ckpt')).replace('/content/drive/MyDrive',str(drive))
    flags={'AIOS_TRAINING_RUN_ID':'c'*32,'AIOS_SUPERVISED_RUN':'1','AIOS_SAVE_DRIVE':'1'}
    first,error,mounts=invoke(code,Interrupted,flags,drive)
    assert 'fixture interruption' in str(error) and mounts==['/content/drive'] and not first['ready']
    manifest_sha=first['provenance']['last_checkpoint_manifest_sha256']
    run=drive/'AIOS-private-training/generation-11'/flags['AIOS_TRAINING_RUN_ID']
    snapshots=list(run.glob('checkpoint-*'))
    assert len(snapshots)==1 and (snapshots[0]/'checkpoint.json').is_file()
    assert not (run/'training-return').exists()
    assert Trainer.started==1
    # New supervised session: no untrusted anchor discovery or duplicate work.
    missing,error,_=invoke(code,Trainer,flags,drive)
    assert 'independently retained checkpoint digest' in str(error) and Trainer.started==1
    bad,error,_=invoke(code,Trainer,{**flags,'AIOS_RESUME_MANIFEST_SHA256':'f'*64},drive)
    assert 'stale' in str(error) and Trainer.started==1
    resumed,error,mounts=invoke(code,Trainer,{**flags,'AIOS_RESUME_MANIFEST_SHA256':manifest_sha},drive)
    assert error is None,error
    assert Trainer.started==2 and Trainer.seen_resume[-1]
    rec=json.loads((run/'training-return/training-return.json').read_text())
    assert rec['steps']==5 and rec['verdict']=='HOLD_PARENT'
    assert resumed['ready'] and resumed['provenance']['resumed_from_step']==2
    assert (run/'training-return/return-manifest.json').is_file()
    again,error,_=invoke(code,Trainer,{**flags,'AIOS_RESUME_MANIFEST_SHA256':manifest_sha},drive)
    assert 'already exists' in str(error) and Trainer.started==2
    print('PASS complete cell8 Drive interruption, no-anchor and wrong-anchor refusal, exact restore, return and replay refusal; synthetic trainer only')

# Actual model-loading cell: model+tokenizer resolve and load same HF revision
model_cell=''.join(notebook['cells'][4]['source'])
seen=[]
rev='e'*40
class AC:
    @staticmethod
    def from_pretrained(name,**kw):
        seen.append(('config',kw));return types.SimpleNamespace(_commit_hash=rev)
class AT:
    @staticmethod
    def from_pretrained(name,**kw):
        seen.append(('tokenizer',kw));return Tok()
class AM:
    @staticmethod
    def from_pretrained(name,**kw):
        seen.append(('model',kw));return types.SimpleNamespace(config=types.SimpleNamespace(_commit_hash=rev))
fake=types.SimpleNamespace(AutoConfig=AC,AutoTokenizer=AT,AutoModelForCausalLM=AM,BitsAndBytesConfig=lambda **kw:kw)
scope=dict(deps=True,os=os,CACHE='/test/no-real-cache',torch=types.SimpleNamespace(float16='fixture'),retry=lambda f:f())
with patch.dict(sys.modules,{'transformers':fake}),patch.dict(os.environ,{'AIOS_MODEL_REVISION':rev},clear=True):
    exec(model_cell,scope)
assert scope['ready'] and scope['provenance']['model_revision']==rev
assert len(seen)==3 and all(k['revision']==rev and k['trust_remote_code']==False for _,k in seen)
print('PASS actual model cell: exact retained revision used by config, tokenizer and model')
