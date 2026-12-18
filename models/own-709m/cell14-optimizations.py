# Cell 14 resume optimizations (Ben 18 Dec 2026) — apply inside the ONE
# bottom-Gemini code cell before rerunning Cell 14 only (not Run all).
# Interactive Colab only: no keepalive/server/SSH/unattended bypass.
import os, shutil, threading, json

CKPT_EVERY = 250        # was 50: -80% checkpoint I/O, <=~30min loss on disconnect
EXPORT_EVERY = 1000     # AIC3 int8 export decoupled: every 1000 steps or end
MICRO_BATCH = 4         # was 2: use spare VRAM (~8.5/14.56GB reserved)
GRAD_ACCUM = 8          # was 16: effective batch unchanged 4*8*512=16384 tok/step
# OOM fallback: MICRO_BATCH=2, GRAD_ACCUM=16 (same effective batch).

DRIVE_DIR = "/content/drive/MyDrive/aios-ckpt-750m-v1"
LOCAL_CKPT = "/content/latest_checkpoint.pt"      # local NVMe first
LOCAL_PROGRESS = "/content/progress.json"
_copy_lock = threading.Lock()

def _bg_copy(src, dst):
    with _copy_lock:                              # serialize Drive copies
        tmp = dst + ".tmp"
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)                      # atomic on Drive mount

def stage_to_drive(local_path, name):
    """Copy local->Drive in background so GPU idle stays minimal."""
    t = threading.Thread(target=_bg_copy,
                         args=(local_path, os.path.join(DRIVE_DIR, name)),
                         daemon=True)
    t.start(); return t

def save_checkpoint(step, loss, elapsed_min, save_fn, export_fn=None, final=False):
    # save_fn(path): torch.save(...) to LOCAL path only.
    save_fn(LOCAL_CKPT)
    with open(LOCAL_PROGRESS, "w") as f:
        json.dump({"step": step, "loss": loss,
                   "elapsed_minutes": elapsed_min}, f)
    stage_to_drive(LOCAL_CKPT, "latest_checkpoint.pt")
    stage_to_drive(LOCAL_PROGRESS, "progress.json")
    if final or step % EXPORT_EVERY == 0:         # decoupled AIC3 export
        local_bin = "/content/weights_int8.bin"
        export_fn(local_bin)                      # quantize+write locally
        stage_to_drive(local_bin, "weights_int8.bin")

# Training loop hooks:
#   if step % CKPT_EVERY == 0: save_checkpoint(step, loss, mins, save_fn, export_fn)
#   at end:                    save_checkpoint(step, loss, mins, save_fn, export_fn, final=True)
# Resume: load Drive latest_checkpoint.pt via CPU (map_location='cpu') as before.
