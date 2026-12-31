"""Bounded, private, supervised Colab checkpoint persistence.

Manifests bind checkpoints to exact expected context and bytes. They are
NOT signatures. Restore of Trainer's pickle-based optimizer/RNG state
requires a checkpoint-manifest digest retained independently of Drive.
No networking, dispatch, model execution, credential access or promotion.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import runpy
import shutil
import tempfile
import uuid

_receipt = runpy.run_path(str(Path(__file__).with_name("training_receipt.py")))
SCHEMA = "aios-training-checkpoint-v1"
RETURN_SCHEMA = "aios-private-training-return-v1"
MAX_FILE = 768 * 1024 * 1024
MAX_CHECKPOINT = 1024 * 1024 * 1024
MAX_DRIVE_RUN = 4 * 1024 * 1024 * 1024
MAX_METADATA = 2 * 1024 * 1024
MAX_SNAPSHOTS = 4
REQUIRED = {"adapter_config.json", "adapter_model.safetensors", "optimizer.pt",
            "scheduler.pt", "rng_state.pth", "trainer_state.json"}
OPTIONAL = {"training_args.bin", "scaler.pt", "README.md",
            "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
            "added_tokens.json", "vocab.json", "merges.txt", "chat_template.jinja"}
ALLOWED = REQUIRED | OPTIONAL
CHECKPOINT_NAME = re.compile(r"checkpoint-([1-9][0-9]{0,6})-([0-9a-f]{32})")
PENDING_NAME = re.compile(r"\.pending-(?:checkpoint-[1-9][0-9]{0,6}|return)-[0-9a-f]{32}")


def _hex(v, n):
    return type(v) is str and re.fullmatch(r"[0-9a-f]{%d}" % n, v) is not None


def _canonical(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def checkpoint_context(training, model_revision, config):
    """Use trusted checkout + loaded model and configuration, not Drive metadata."""
    training = _receipt["_context"](training)
    if not _hex(model_revision, 40):
        raise ValueError("missing exact Hugging Face model revision")
    payload = _canonical(config)
    if len(payload) > 32768:
        raise ValueError("oversized training configuration")
    return {"training": training, "model_revision": model_revision,
            "configuration_sha256": hashlib.sha256(payload).hexdigest()}


def _context(context):
    if type(context) is not dict or set(context) != {"training","model_revision","configuration_sha256"}:
        raise ValueError("wrong checkpoint context")
    training = _receipt["_context"](context["training"])
    if not _hex(context["model_revision"],40) or not _hex(context["configuration_sha256"],64):
        raise ValueError("invalid checkpoint context digest")
    return {"training":training, "model_revision":context["model_revision"],
            "configuration_sha256":context["configuration_sha256"]}


def _dir(path):
    path=Path(path)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("missing or linked directory")
    return path


def _ensure_child(parent, name):
    _dir(parent)
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,96}",name) or name in {".",".."}:
        raise ValueError("invalid child name")
    child=parent/name
    if child.is_symlink():
        raise ValueError("linked directory")
    child.mkdir(exist_ok=True)
    return _dir(child)


def private_run_dir(drive_root, training):
    """The caller passes the fixed private app directory's parent (MyDrive)."""
    training = _receipt["_context"](training)
    root=_dir(Path(drive_root))
    app=_ensure_child(root,"AIOS-private-training")
    generation=_ensure_child(app,f"generation-{training['generation']}")
    return _ensure_child(generation,training["run_id"])


def _unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise ValueError("duplicate metadata field")
        out[k]=v
    return out


def _read_json(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("metadata missing or linked")
    with path.open("rb") as f:
        raw=f.read(MAX_METADATA+1)
    if len(raw)>MAX_METADATA:
        raise ValueError("oversized metadata")
    return json.loads(raw,object_pairs_hook=_unique),raw


def _digest(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing or linked artifact")
    size=0
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            size+=len(chunk)
            if size>MAX_FILE:
                raise ValueError("artifact exceeds per-file cap")
            h.update(chunk)
    if size<=0:
        raise ValueError("empty artifact")
    return {"sha256":h.hexdigest(),"bytes":size}


def _file_set(path, required, optional, extra_names=frozenset()):
    path=_dir(path)
    names={p.name for p in path.iterdir()}
    names-=set(extra_names)
    if not required<=names or names-(required|optional) or len(names)>32:
        raise ValueError("unexpected or missing checkpoint files")
    files={name:_digest(path/name) for name in sorted(names)}
    if sum(v["bytes"] for v in files.values())>MAX_CHECKPOINT:
        raise ValueError("checkpoint exceeds byte cap")
    return files


def _step(value):
    if type(value) is not int or not 1<=value<=1_000_000:
        raise ValueError("invalid checkpoint step")
    return value


def _trainer_state(path, step):
    state,_=_read_json(Path(path)/"trainer_state.json")
    if type(state) is not dict or _step(state.get("global_step"))!=step:
        raise ValueError("checkpoint step disagrees with Trainer state")
    return state


def _write_new(path, data):
    with Path(path).open("xb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())


def _copy(src,dst,meta):
    if src.is_symlink() or not src.is_file():
        raise ValueError("source artifact missing or linked")
    h=hashlib.sha256(); n=0
    with src.open("rb") as source,dst.open("xb") as output:
        for chunk in iter(lambda:source.read(1024*1024),b""):
            n+=len(chunk)
            if n>meta["bytes"] or n>MAX_FILE:
                raise ValueError("artifact grew while copying")
            h.update(chunk);output.write(chunk)
        output.flush();os.fsync(output.fileno())
    if {"sha256":h.hexdigest(),"bytes":n}!=meta or _digest(dst)!=meta:
        raise ValueError("artifact changed during copy")


def _manifest(path, context):
    m,raw=_read_json(Path(path)/"checkpoint.json")
    if set(m)!={"schema","context","step","files","verdict"} or m["schema"]!=SCHEMA or m["verdict"]!="HOLD_PARENT":
        raise ValueError("wrong checkpoint manifest")
    if _context(m["context"])!=_context(context):
        raise ValueError("wrong checkpoint context")
    _step(m["step"])
    if type(m["files"]) is not dict or not REQUIRED<=set(m["files"]) or set(m["files"])-ALLOWED:
        raise ValueError("wrong checkpoint manifest files")
    for v in m["files"].values():
        if type(v) is not dict or set(v)!={"sha256","bytes"} or not _hex(v["sha256"],64) or type(v["bytes"]) is not int or not 1<=v["bytes"]<=MAX_FILE:
            raise ValueError("wrong checkpoint file identity")
    if sum(v["bytes"] for v in m["files"].values())>MAX_CHECKPOINT:
        raise ValueError("wrong checkpoint byte total")
    return m,hashlib.sha256(raw).hexdigest()


def verify_checkpoint(path, context, expected_digest):
    if not _hex(expected_digest,64):
        raise ValueError("independently retained checkpoint digest required")
    path=_dir(path)
    manifest,digest=_manifest(path,context)
    if digest!=expected_digest:
        raise ValueError("checkpoint manifest digest mismatch")
    files=_file_set(path,REQUIRED,OPTIONAL,{"checkpoint.json"})
    if files!=manifest["files"]:
        raise ValueError("checkpoint file hash mismatch")
    _trainer_state(path,manifest["step"])
    return manifest


def _entries(run_dir):
    run_dir=_dir(run_dir)
    found=[]
    for p in run_dir.iterdir():
        if p.is_symlink():
            raise ValueError("linked run entry")
        if CHECKPOINT_NAME.fullmatch(p.name) or PENDING_NAME.fullmatch(p.name) or p.name=="training-return":
            found.append(_dir(p))
        else:
            raise ValueError("unexpected entry in private run folder")
    if len(found)>MAX_SNAPSHOTS+4:
        raise ValueError("too many retained snapshots")
    return found


def _budget(run_dir, upcoming):
    total=0
    entries=_entries(run_dir)
    for directory in entries:
        children=list(directory.iterdir())
        if len(children)>40:
            raise ValueError("too many persisted files")
        for path in children:
            if path.is_symlink() or not path.is_file():
                raise ValueError("unexpected persisted file")
            size=path.stat().st_size
            if size>MAX_FILE:
                raise ValueError("persisted file too large")
            total+=size
    if total+upcoming>MAX_DRIVE_RUN:
        raise ValueError("private Drive run exceeds fixed byte cap")
    return entries


def save_checkpoint(source, run_dir, context, step):
    """Copy a completed local Trainer checkpoint; publish marker last.
    No overwrite/deletion of prior or partial data. Partial staging remains
    quarantined on interruption and counts towards the storage budget.
    """
    context=_context(context);step=_step(step);source=_dir(source);run_dir=_dir(run_dir)
    if source.name!=f"checkpoint-{step}":
        raise ValueError("wrong local checkpoint directory")
    _trainer_state(source,step)
    files=_file_set(source,REQUIRED,OPTIONAL)
    manifest={"schema":SCHEMA,"context":context,"step":step,"files":files,"verdict":"HOLD_PARENT"}
    raw=_canonical(manifest)
    digest=hashlib.sha256(raw).hexdigest()
    entries=_budget(run_dir,sum(v["bytes"] for v in files.values())+len(raw))
    complete=[p for p in entries if CHECKPOINT_NAME.fullmatch(p.name)]
    if len(complete)>=MAX_SNAPSHOTS or any(int(CHECKPOINT_NAME.fullmatch(p.name)[1])>=step for p in complete):
        raise ValueError("checkpoint step would overwrite or replay prior durable work")
    tag=uuid.uuid4().hex
    stage=run_dir/f".pending-checkpoint-{step}-{tag}"
    final=run_dir/f"checkpoint-{step}-{tag}"
    stage.mkdir(exist_ok=False)
    for name,meta in files.items():
        _copy(source/name,stage/name,meta)
    _write_new(stage/"checkpoint.json",raw)
    verify_checkpoint(stage,context,digest)
    if final.exists() or final.is_symlink():
        raise ValueError("checkpoint publication collision")
    stage.rename(final)
    verify_checkpoint(final,context,digest)
    return {"step":step,"digest":digest,"name":final.name}


def latest_checkpoint(run_dir, context):
    """Read complete manifests only; not authorization to load pickle."""
    found=[]
    for p in _entries(run_dir):
        match=CHECKPOINT_NAME.fullmatch(p.name)
        if not match: continue
        manifest,digest=_manifest(p,context)
        if int(match[1])!=manifest["step"]:
            raise ValueError("checkpoint directory step mismatch")
        found.append((manifest["step"],p,digest))
    if not found: return None
    if len({f[0] for f in found})!=len(found):
        raise ValueError("ambiguous durable checkpoint step")
    return max(found,key=lambda f:f[0])


def restore_latest(run_dir, context, expected_digest, destination):
    """Only a trusted independently retained digest can admit Trainer state.
    Re-read exact copied bytes before returning the local path. Refuse stale
    anchors, incomplete/polluted folders, symlinks, or changed state.
    """
    if not _hex(expected_digest,64):
        raise ValueError("independently retained checkpoint digest required")
    latest=latest_checkpoint(run_dir,context)
    if latest is None or latest[2]!=expected_digest:
        raise ValueError("missing, stale, or wrong checkpoint anchor")
    step,path,_=latest
    manifest=verify_checkpoint(path,context,expected_digest)
    destination=_dir(destination)/f"checkpoint-{step}"
    destination.mkdir(exist_ok=False)
    for name,meta in manifest["files"].items():
        _copy(path/name,destination/name,meta)
    if _file_set(destination,REQUIRED,OPTIONAL)!=manifest["files"]:
        raise ValueError("restored checkpoint changed")
    _trainer_state(destination,step)
    # Do not include the external manifest in Trainer's checkpoint path.
    return destination,step


def verify_saved_return(run_dir,context):
    """Verify candidate bytes only, never claim training authenticity."""
    run_dir=_dir(run_dir);target=_dir(run_dir/"training-return")
    m,raw=_read_json(target/"return-manifest.json")
    if set(m)!={"schema","context","files","verdict"} or m["schema"]!=RETURN_SCHEMA or m["verdict"]!="HOLD_PARENT" or _context(m["context"])!=_context(context):
        raise ValueError("wrong private training return")
    expected_names={"adapter_config.json","adapter_model.safetensors","training-return.json"}
    actual=_file_set(target,expected_names,set(),{"return-manifest.json"})
    if actual!=m["files"]:
        raise ValueError("private training return hash mismatch")
    _receipt["verify_receipt"](target/"training-return.json",target,context["training"])
    return {"digest":hashlib.sha256(raw).hexdigest(),"path":target}


def save_training_return(run_dir,context,adapter,receipt_path):
    """Keep final receipt and both PEFT files automatically in the private folder."""
    context=_context(context);run_dir=_dir(run_dir);adapter=_dir(adapter)
    receipt_path=Path(receipt_path)
    _receipt["verify_receipt"](receipt_path,adapter,context["training"])
    final=run_dir/"training-return"
    files={name:_digest(adapter/name) for name in sorted(_receipt["REQUIRED"])}
    files["training-return.json"]=_digest(receipt_path)
    raw=_canonical({"schema":RETURN_SCHEMA,"context":context,"files":files,"verdict":"HOLD_PARENT"})
    digest=hashlib.sha256(raw).hexdigest()
    if final.exists() or final.is_symlink():
        existing=verify_saved_return(run_dir,context)
        if existing["digest"]!=digest:
            raise ValueError("different candidate already saved")
        return existing
    _budget(run_dir,sum(v["bytes"] for v in files.values())+len(raw))
    stage=run_dir/f".pending-return-{uuid.uuid4().hex}"
    stage.mkdir(exist_ok=False)
    for name,meta in files.items():
        _copy(receipt_path if name=="training-return.json" else adapter/name,stage/name,meta)
    _receipt["verify_receipt"](stage/"training-return.json",stage,context["training"])
    _write_new(stage/"return-manifest.json",raw)
    if final.exists() or final.is_symlink(): raise ValueError("training return collision")
    stage.rename(final)
    return verify_saved_return(run_dir,context)
