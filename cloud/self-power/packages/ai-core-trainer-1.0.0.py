#!/usr/bin/env python3
"""AIOS ai-core Colab trainer: byte-level transformer, 30M/100M configs,
checkpoint resume, int8 export for freestanding C inference.
Byte vocab (256) keeps the C side trivial: no tokenizer to port.
Usage (Colab):  python train_colab.py --config 30m --data data.txt --out /content/drive/MyDrive/aios-ckpt
Smoke (CPU):    python train_colab.py --config smoke --steps 5 --out /tmp/smoke
"""
import argparse, hashlib, json, math, os, struct, time
import torch, torch.nn as nn, torch.nn.functional as F

CONFIGS = {
    #          ctx   d    layers heads ffn    approx params
    "smoke": dict(ctx=128,  d=128, layers=4,  heads=4,  ffn=512),    # ~0.8M
    "10m":   dict(ctx=512,  d=448, layers=6,  heads=7,  ffn=1216),   # ~11M, fits guest RAM/ISO
    "30m":   dict(ctx=512,  d=640, layers=8,  heads=10, ffn=1728),   # ~31M
    "100m":  dict(ctx=1024, d=896, layers=12, heads=14, ffn=2432),   # ~92M
}
VOCAB = 256

class Block(nn.Module):
    def __init__(self, c):
        super().__init__()
        d, h = c["d"], c["heads"]
        self.h, self.hd = h, d // h
        self.ln1, self.ln2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.qkv = nn.Linear(d, 3 * d, bias=False)
        self.proj = nn.Linear(d, d, bias=False)
        self.fc = nn.Linear(d, c["ffn"], bias=False)
        self.fc2 = nn.Linear(c["ffn"], d, bias=False)
    def forward(self, x):
        B, T, C = x.shape
        q, k, v = self.qkv(self.ln1(x)).chunk(3, dim=-1)
        q, k, v = [t.view(B, T, self.h, self.hd).transpose(1, 2) for t in (q, k, v)]
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        x = x + self.proj(y.transpose(1, 2).reshape(B, T, C))
        return x + self.fc2(F.gelu(self.fc(self.ln2(x))))

class GPT(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.c = c
        self.tok = nn.Embedding(VOCAB, c["d"])
        self.pos = nn.Embedding(c["ctx"], c["d"])
        self.blocks = nn.ModuleList(Block(c) for _ in range(c["layers"]))
        self.lnf = nn.LayerNorm(c["d"])
        self.head = nn.Linear(c["d"], VOCAB, bias=False)
        self.head.weight = self.tok.weight  # tied
        self.apply(lambda m: nn.init.normal_(m.weight, std=0.02) if isinstance(m, nn.Linear) else None)
    def forward(self, idx, targets=None):
        x = self.tok(idx) + self.pos(torch.arange(idx.size(1), device=idx.device))
        for b in self.blocks: x = b(x)
        logits = self.head(self.lnf(x))
        loss = F.cross_entropy(logits.view(-1, VOCAB), targets.view(-1)) if targets is not None else None
        return logits, loss
    @torch.no_grad()
    def generate(self, prompt: bytes, n=200, temp=0.8, top_k=40):
        self.eval(); dev = next(self.parameters()).device
        idx = torch.tensor([list(prompt)], dtype=torch.long, device=dev)
        for _ in range(n):
            logits, _ = self(idx[:, -self.c["ctx"]:])
            lg = logits[0, -1] / temp
            if top_k:
                kth = torch.topk(lg, min(top_k, lg.numel())).values[-1]
                lg = lg.masked_fill(lg < kth, float("-inf"))
            p = F.softmax(lg, dim=-1)
            idx = torch.cat([idx, torch.multinomial(p, 1).view(1, 1)], dim=1)
        return bytes(idx[0].tolist())

def load_data(paths):
    if not paths:  # smoke corpus: project-style text, no personal data
        return (b"AIOS is an operating system with its own AI. The kernel boots, "
                b"the GUI draws, the ledger records. " * 400)
    return b"\n".join(open(p, "rb").read() for p in paths)

def export_int8(model, path):
    """AIC3 format: magic, cfg(6xi32), then per tensor in state_dict order
    (tied head skipped): name_len u8, name, ndim u8, dims i32[], scale f32, int8 data.
    C reader: dequant w = q * scale. See aic3_format.h."""
    sd = {k: v.detach().cpu().float() for k, v in model.state_dict().items() if k != "head.weight"}
    c = model.c
    with open(path, "wb") as f:
        f.write(b"AIC3"); f.write(struct.pack("<6i", VOCAB, c["ctx"], c["d"], c["layers"], c["heads"], c["ffn"]))
        for name, w in sd.items():
            scale = (w.abs().max() / 127).item() or 1e-8
            q = torch.clamp(torch.round(w / scale), -127, 127).to(torch.int8)
            nb = name.encode()
            f.write(struct.pack("<B", len(nb))); f.write(nb)
            f.write(struct.pack("<B", w.ndim)); f.write(struct.pack(f"<{w.ndim}i", *w.shape))
            f.write(struct.pack("<f", scale)); f.write(q.numpy().tobytes())  # vectorized, was per-byte python loop
    size = os.path.getsize(path)
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    json.dump({"file": os.path.basename(path), "bytes": size, "sha256": sha,
               "format": "AIC3", "vocab": VOCAB, "ctx": c["ctx"], "d": c["d"],
               "layers": c["layers"], "heads": c["heads"], "ffn": c["ffn"]},
              open(path + ".json", "w"), indent=1)
    print(f"export sha256 {sha}")
    return size

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="30m", choices=CONFIGS)
    ap.add_argument("--data", nargs="*", default=[])
    ap.add_argument("--out", default="ckpt"); ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--batch", type=int, default=32); ap.add_argument("--accum", type=int, default=4)
    ap.add_argument("--lr", type=float, default=3e-4); ap.add_argument("--warmup", type=int, default=500)
    ap.add_argument("--save-every", type=int, default=250); ap.add_argument("--resume", action="store_true")
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--compile", action="store_true", help="torch.compile (CUDA; ~1-3min warmup, then faster steps)")
    ap.add_argument("--eval-every", type=int, default=500)
    ap.add_argument("--val-frac", type=float, default=0.01, help="held-out tail fraction for eval loss")
    ap.add_argument("--seed", type=int, default=1337)
    a = ap.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(a.seed)
    if dev == "cuda":
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        torch.backends.cudnn.benchmark = True
        torch.set_float32_matmul_precision("high")
    cfg = CONFIGS[a.config]; model = GPT(cfg).to(dev)
    npar = sum(p.numel() for p in model.parameters())
    print(f"config={a.config} params={npar/1e6:.1f}M device={dev} "
          f"gpu={torch.cuda.get_device_name(0) if dev=='cuda' else '-'}")
    os.makedirs(a.out, exist_ok=True)
    ckpt = os.path.join(a.out, "latest.pt"); step0 = 0
    decay = [p for n, p in model.named_parameters() if p.ndim >= 2]
    nodecay = [p for n, p in model.named_parameters() if p.ndim < 2]
    opt = torch.optim.AdamW([{"params": decay, "weight_decay": 0.1},
                             {"params": nodecay, "weight_decay": 0.0}],
                            lr=a.lr, betas=(0.9, 0.95), fused=(dev == "cuda"))
    if a.resume and os.path.exists(ckpt):
        s = torch.load(ckpt, map_location=dev, weights_only=False)  # own checkpoint
        if s.get("cfg") and s["cfg"] != cfg:
            raise SystemExit(f"checkpoint cfg {s['cfg']} != --config {a.config} {cfg}; use a separate --out dir per config")
        model.load_state_dict(s["model"]); opt.load_state_dict(s["opt"]); step0 = s["step"]
        print(f"resumed at step {step0}, loss {s['loss']:.4f}")
        resume_best = s.get("best_val", float("inf"))
    if a.export_only:
        if step0 == 0:
            raise SystemExit("no checkpoint resumed; refusing to export untrained weights")
        print("int8 bytes:", export_int8(model, os.path.join(a.out, "weights_int8.bin"))); return
    raw = load_data(a.data)
    nval = int(len(raw) * a.val_frac) if a.val_frac > 0 else 0
    train_raw, val_raw = (raw[:-nval], raw[-nval:]) if nval > cfg["ctx"] * 4 else (raw, raw[-cfg["ctx"]*8:])
    data = torch.frombuffer(bytearray(train_raw), dtype=torch.uint8).long()
    val = torch.frombuffer(bytearray(val_raw), dtype=torch.uint8).long()
    if a.compile and dev == "cuda":
        print("torch.compile: warming up (first steps slow, then faster)…", flush=True)
        raw_model = model; model = torch.compile(model)  # unwrap for save/export: compiled keys get _orig_mod. prefix
    print(f"corpus train {len(data)/1e6:.1f} MB val {len(val)/1e6:.2f} MB tokens/step {a.batch*a.accum*cfg['ctx']}")
    amp = torch.autocast(dev, dtype=torch.bfloat16) if dev == "cuda" else torch.autocast("cpu", enabled=False)
    ar = torch.arange(cfg["ctx"])
    def batch(src=None):
        src = data if src is None else src
        ix = torch.randint(0, len(src) - cfg["ctx"] - 1, (a.batch, 1))
        idx = ix + ar  # (B,ctx) advanced indexing: no python stack loop
        x, y = src[idx], src[idx + 1]
        return x.to(dev, non_blocking=True), y.to(dev, non_blocking=True)
    @torch.no_grad()
    def evaluate(n=20):
        model.eval(); tot = 0.0
        for _ in range(n):
            x, y = batch(val)
            with amp: _, l = model(x, y)
            tot += l.item() / n
        model.train(); return tot
    t0, ema = time.time(), None
    best_val = resume_best if "resume_best" in dir() else float("inf")
    for step in range(step0, a.steps):
        lr = a.lr * min(1, (step + 1) / a.warmup) * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * step / a.steps)))
        for g in opt.param_groups: g["lr"] = lr
        opt.zero_grad(set_to_none=True); tot_t = None
        for _ in range(a.accum):
            x, y = batch()
            with amp: _, loss = model(x, y)
            (loss / a.accum).backward()
            tot_t = loss.detach() / a.accum if tot_t is None else tot_t + loss.detach() / a.accum
        tot = tot_t.item()  # one GPU sync per step, not per micro-batch
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step()
        ema = tot if ema is None else 0.98 * ema + 0.02 * tot
        if step % 50 == 0 or step == a.steps - 1:
            toks = (step - step0 + 1) * a.batch * a.accum * cfg["ctx"]
            print(f"step {step} loss {tot:.4f} ema {ema:.4f} lr {lr:.2e} {toks/max(time.time()-t0,1e-9)/1e3:.1f}k tok/s", flush=True)
        if a.eval_every and (step + 1) % a.eval_every == 0:
            vl = evaluate(); print(f"  eval step {step+1} val_loss {vl:.4f} ppl {math.exp(min(vl,20)):.2f}", flush=True)
            if vl < best_val:
                best_val = vl
                torch.save({"model": {k: v.detach().cpu().to(torch.bfloat16) for k, v in (raw_model if a.compile and dev=="cuda" else model).state_dict().items()},
                            "step": step + 1, "val_loss": vl, "cfg": cfg},
                           os.path.join(a.out, "best.pt"))
        if (step + 1) % a.save_every == 0 or step == a.steps - 1:
            tmp = ckpt + ".tmp"
            torch.save({"model": (raw_model if a.compile and dev=="cuda" else model).state_dict(), "opt": opt.state_dict(), "step": step + 1,
                        "loss": ema, "best_val": best_val, "cfg": cfg}, tmp)
            os.replace(tmp, ckpt)  # atomic: disconnect mid-save cannot corrupt resume
            json.dump({"step": step + 1, "ema_loss": ema, "best_val": best_val,
                       "params": npar, "config": a.config,
                       "tokens": (step + 1) * a.batch * a.accum * cfg["ctx"]},
                      open(os.path.join(a.out, "progress.json"), "w"))
    print("sample:", (raw_model if a.compile and dev=="cuda" else model).generate(b"AIOS is", 160).decode("utf-8", "replace"))
    print("int8 bytes:", export_int8(raw_model if a.compile and dev=="cuda" else model, os.path.join(a.out, "weights_int8.bin")))

if __name__ == "__main__":
    main()
