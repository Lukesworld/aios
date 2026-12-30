#!/usr/bin/env python3
"""Runner-local model shard generation (BUILD lane B).

Primary path: Qwen2.5-Coder-14B-Instruct GGUF Q4_K_M (~9GB) via
llama.cpp (llama-cli) on the runner itself -- the SAME base model the
Colab brain trains (Qwen2.5-Coder-14B-Instruct), so the fleet runs the
model it is building. Silent fallback ladder, retries with backoff at
each rung, provenance records the rung actually used:
  14B Q4_K_M -> 7B Q4_K_M -> deterministic rows.
Ben is never in the loop for a rung failure. Each completion is streamed
to a one-time temp file, parsed, written as a JSONL row, and the temp
file is unlinked immediately after consumption (temp streaming:
peak temp = one completion in flight, never end-of-cycle cleanup).
Weights are runner-local and never committed.

Fallback path: if the binary/model is missing or generation fails,
rows come from the deterministic generator and every row is labelled
source="deterministic-fallback". Fallback is silent.
Counts are recorded only beside the shard.
--require-model turns fallback into a hard failure.
"""
import argparse, hashlib, json, os, random, subprocess, sys, tempfile, time

MODEL_ID = "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF"
MODEL_FILE = "qwen2.5-coder-14b-instruct-q4_k_m.gguf"
FALLBACK_MODEL_ID = "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF"
FALLBACK_MODEL_FILE = "qwen2.5-coder-7b-instruct-q4_k_m.gguf"
ROLES = ("generate", "curate", "eval", "quantize", "admin", "orchestrate")
ROLE_PROMPT = {
    "generate": "Write one concise, correct training example about {topic}. Code or precise technical prose only.",
    "curate": "Curate: rewrite this topic as one deduplicated, verified training row, or state REJECT with reason: {topic}",
    "eval": "Write one execution-testable eval task with frozen expected behaviour about {topic}.",
    "quantize": "Write the exact GGUF Q4_K_M quantization and <2GB split commands for {topic}, with hash verification.",
    "admin": "Write one fleet administration receipt/checklist entry for {topic}. Deterministic checks only.",
    "orchestrate": "Return only a JSON object with integer seed (0 to 2147483647) and count (1 to 200).",
}

TOPICS = [
    "a GitHub Actions workflow step that caches model weights",
    "a Go goroutine worker that deletes temp files after consumption",
    "a hash-chained ledger entry for one model generation",
    "an eval gate that refuses promotion on regression",
    "a Python function that validates a JSON plan against an allowlist",
    "a llama.cpp command that generates text from a GGUF model",
    "a dataset row teaching receipt-before-claim verification",
    "a QLoRA training config for a 14B coder model on a T4 GPU",
]

FALLBACK_TEMPLATES = [
    "The {a} allocates {b} and reports {c}.",
    "Receipt before claim: {a} verifies {b} against {c}.",
    "Generation {n}: parent {a} trains child on {b}, judged by {c}.",
]
A = ["fleet", "coordinator", "runner", "ledger", "notebook", "swarm"]
B = ["the shard", "the dataset", "the checkpoint", "the eval", "the weights"]
C = ["the ledger", "the held-out set", "the hash", "the receipt", "the parent"]


def fallback_row(rng, seed, i, reason):
    text = rng.choice(FALLBACK_TEMPLATES).format(
        a=rng.choice(A), b=rng.choice(B), c=rng.choice(C), n=rng.randint(0, 99))
    return {"id": f"{seed}-{i}", "text": text,
            "source": "deterministic-fallback"}


def build_cmd(llama_cli, model_path, prompt, max_tokens, lora_path=None, draft_path=None):
    """llama-cli argv. --lora applies ONLY to the 14B parent rung: the
    adapter GGUF (~25MB, exported by Colab convert_lora_to_gguf.py) was
    trained on that exact base; applying it to the 7B fallback would
    be a different, untested combo."""
    cmd = [llama_cli, "-m", model_path]
    if lora_path:
        cmd += ["--lora", lora_path]
    if draft_path:
        # Speculative decoding: 7B same-tokenizer draft proposes,
        # 14B verifies -- lossless speedup when acceptance high.
        cmd += ["--model-draft", draft_path, "--draft-max", "8"]
    cmd += ["-p", prompt, "-n", str(max_tokens), "--temp", "0.7",
            "-t", str(min(4, os.cpu_count() or 4)), "-c", "2048",
            "--no-display-prompt", "--single-turn"]
    return cmd

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def combo_hash(parent_path, lora_path):
    """Identity of the exact shipped combo: parent GGUF + adapter GGUF.
    Cache keys and eval receipts bind to this, never to a name."""
    parent = sha256_file(parent_path) if parent_path and os.path.isfile(parent_path) else "absent"
    adapter = sha256_file(lora_path) if lora_path and os.path.isfile(lora_path) else "none"
    return hashlib.sha256(f"{parent}+{adapter}".encode()).hexdigest(), parent, adapter

def model_generate(llama_cli, model_path, prompt, max_tokens, timeout, lora_path=None):
    """One completion via llama-cli. Output lands in a one-time temp
    file, is read once, then unlinked immediately (streaming temp)."""
    fd, tmp = tempfile.mkstemp(prefix="completion-", suffix=".txt")
    os.close(fd)
    try:
        cmd = build_cmd(llama_cli, model_path, prompt, max_tokens, lora_path)
        err_fd, err_tmp = tempfile.mkstemp(prefix="completion-err-", suffix=".log")
        os.close(err_fd)
        try:
            with open(tmp, "w") as sink, open(err_tmp, "w") as err_sink:
                proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=sink, stderr=err_sink,
                                      timeout=timeout)
            if proc.returncode != 0:
                raise RuntimeError(f"llama-cli exit {proc.returncode}")
        finally:
            if os.path.exists(err_tmp):
                os.unlink(err_tmp)  # consumed -> gone now
        with open(tmp) as f:
            return f.read().strip()
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)  # consumed -> gone now, real-time


SECRET_RE = None
def deterministic_verdict(row):
    """Rule-based curation of a REAL generator row (silent fallback rung)."""
    global SECRET_RE
    if SECRET_RE is None:
        import re
        SECRET_RE = re.compile(r"gh[pousr]_|github_pa[t]_|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY")
    text = (row.get("text") or "").strip()
    if row.get("rung") == "deterministic-fallback":
        return "REJECT", "fallback row quarantined from training"
    if not 20 <= len(text) <= 8000:
        return "REJECT", "length outside 20..8000"
    if text.upper().startswith("REJECT"):
        return "REJECT", "generator self-reject"
    if SECRET_RE.search(text):
        return "REJECT", "secret-like content"
    return "APPROVE", "deterministic checks pass"

def parse_verdict(text, row):
    head = (text or "").strip().splitlines()[0].upper() if (text or "").strip() else ""
    if head.startswith("APPROVE"):
        return "APPROVE", "model curator approve"
    if head.startswith("REJECT"):
        return "REJECT", "model curator reject"
    return deterministic_verdict(row)  # unparseable -> silent deterministic rung

def setting(key, default, low, high):
    try:
        return max(low, min(high, int(os.getenv(key, default))))
    except ValueError:
        return default


def _try_rungs(a, rungs, prompt, lora_path, attempts, base):
    """Silent ladder for one prompt. Returns (text, label) or (None, None).
    Does not mutate rungs: curate/eval rows each get the full ladder."""
    for label, model_id, path in rungs:
        for attempt in range(attempts):
            try:
                text = model_generate(a.llama_cli, path, prompt, a.max_tokens,
                                      a.timeout, lora_path if label == "model-14b" else None)
                if text:
                    return text, label
            except Exception:
                if attempt + 1 < attempts:
                    delay = min(30, base * 2 ** attempt)
                    time.sleep(random.uniform(delay / 2, delay))
    return None, None

def curate_rows(a, rungs, lora_path, combo, adapter_sha, attempts, base):
    """Curate REAL generator rows handed off via artefacts (wave 2).
    Partition i/n over all generate-role rows; one verdict row per
    source row, bound by source id + sha256 of source text."""
    import glob
    rows = []
    for path in sorted(glob.glob(os.path.join(a.input_dir, "shard-*.jsonl"))):
        for line in open(path):
            row = json.loads(line)
            if row.get("role") == "generate":
                rows.append(row)
    idx, total = (int(x) for x in a.partition.split("/"))
    mine = [r for n, r in enumerate(rows) if n % total == idx]
    counts = {"APPROVE": 0, "REJECT": 0}
    rungs_used = {}
    h = hashlib.sha256()
    with open(a.out, "w") as out:
        for row in mine:
            src_sha = hashlib.sha256((row.get("text") or "").encode()).hexdigest()
            prompt = ("Curate this training row. Reply first line APPROVE or REJECT, "
                      "then one reason line.\n\n" + (row.get("text") or "")[:3000])
            text, label = _try_rungs(a, rungs, prompt, lora_path, attempts, base)
            if text is None:
                if a.require_model:
                    print(json.dumps({"error": "curate model unavailable", "require_model": True}))
                    return 1
                verdict, why = deterministic_verdict(row)
                label = "deterministic-fallback"
            else:
                verdict, why = parse_verdict(text, row)
            counts[verdict] += 1
            rungs_used[label] = rungs_used.get(label, 0) + 1
            rec = {"id": f"curate-{row['id']}", "source_id": row["id"],
                   "source_sha256": src_sha, "verdict": verdict, "reason": why,
                   "text": f"{verdict}: {why}", "role": "curate", "rung": label,
                   "generation": a.generation, "combo_hash": combo}
            line = json.dumps(rec, sort_keys=True) + "\n"
            out.write(line); out.flush(); h.update(line.encode())
    provenance = {"seed": a.seed, "role": "curate", "rows": len(mine),
                  "generation": a.generation, "combo_hash": combo,
                  "adapter_sha256": adapter_sha, "counts": rungs_used,
                  "verdicts": counts, "input_rows": len(rows),
                  "partition": a.partition, "model": MODEL_ID,
                  "fallback_model": FALLBACK_MODEL_ID, "quant": "Q4_K_M",
                  "ladder": [r[0] for r in rungs] + ["deterministic-fallback"],
                  "fallback_reason": None, "sha256": h.hexdigest()}
    with open(a.out + ".provenance.json", "w") as f:
        json.dump(provenance, f, indent=1, sort_keys=True)
    return 0

def eval_candidates(a, rungs, lora_path, combo, adapter_sha, attempts, base):
    """Generate held-out candidates with the EXACT shipped combo
    (parent GGUF + adapter GGUF --lora, or parent alone when no
    adapter). Fallback rung = empty code, scored honestly as fail."""
    tasks = [json.loads(l) for l in open(a.eval_candidates) if l.strip()]
    counts = {}
    h = hashlib.sha256()
    with open(a.out, "w") as out:
        for t in tasks:
            text, label = _try_rungs(a, rungs, t["prompt"] + " Reply with one python code block only.",
                                     lora_path, attempts, base)
            if text is None and a.require_model:
                print(json.dumps({"error": "eval model unavailable", "require_model": True}))
                return 1
            label = label or "deterministic-fallback"
            counts[label] = counts.get(label, 0) + 1
            rec = {"id": t["id"], "code": text or "", "rung": label,
                   "generation": a.generation, "combo_hash": combo,
                   "adapter_sha256": adapter_sha}
            line = json.dumps(rec, sort_keys=True) + "\n"
            out.write(line); out.flush(); h.update(line.encode())
    provenance = {"seed": a.seed, "role": "eval", "rows": len(tasks),
                  "generation": a.generation, "combo_hash": combo,
                  "adapter_sha256": adapter_sha, "counts": counts,
                  "model": MODEL_ID, "fallback_model": FALLBACK_MODEL_ID,
                  "quant": "Q4_K_M", "ladder": [r[0] for r in rungs] + ["deterministic-fallback"],
                  "fallback_reason": None, "sha256": h.hexdigest()}
    with open(a.out + ".provenance.json", "w") as f:
        json.dump(provenance, f, indent=1, sort_keys=True)
    return 0

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--out", required=True)
    p.add_argument("--llama-cli", default=os.environ.get("LLAMA_CLI", "llama-cli"))
    p.add_argument("--model", default=os.environ.get(
        "MODEL_PATH", os.path.expanduser(f"~/.cache/aios-models/{MODEL_FILE}")))
    p.add_argument("--fallback-model", default=os.environ.get(
        "FALLBACK_MODEL_PATH",
        os.path.expanduser(f"~/.cache/aios-models/{FALLBACK_MODEL_FILE}")))
    p.add_argument("--role", choices=ROLES, default="generate")
    p.add_argument("--max-tokens", type=int, default=256)
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument("--runner-fallback", action="store_true", help="replace failed runner weights with 7B")
    p.add_argument("--require-model", action="store_true",
                   help="hard-fail instead of deterministic fallback")
    p.add_argument("--lora", default=os.environ.get("ADAPTER_PATH"),
                   help="adapter GGUF applied to 14B parent rung only")
    p.add_argument("--input-dir", help="curate mode: dir of generator shard-*.jsonl artefacts")
    p.add_argument("--partition", default="0/1", help="curate partition i/n over generator rows")
    p.add_argument("--eval-candidates", help="heldout.jsonl path: generate one candidate per task")
    p.add_argument("--generation", type=int, default=int(os.environ.get("GEN", "0")))
    a = p.parse_args()
    if not 1<=a.count<=200 and not a.input_dir and not a.eval_candidates: p.error("count outside 1..200")
    lora_path = a.lora if a.lora and os.path.isfile(a.lora) else None
    combo, parent_sha, adapter_sha = combo_hash(a.model, lora_path)
    rng = random.Random(a.seed)

    attempts = setting("AIOS_ATTEMPTS", 3, 1, 6)
    base = setting("AIOS_BACKOFF_SECONDS", 2, 0, 30)
    cli_ok = os.path.isfile(a.llama_cli) or _which(a.llama_cli)
    rungs = []  # (label, model_id, path) in ladder order
    if cli_ok and os.path.isfile(a.model):
        rungs.append(("model-14b", MODEL_ID, a.model))
    if cli_ok and os.path.isfile(a.fallback_model):
        rungs.append(("model-7b-fallback", FALLBACK_MODEL_ID, a.fallback_model))
    ladder = [r[0] for r in rungs]
    reason = None if rungs else (
        "llama-cli missing" if not cli_ok else "no model file present")
    if reason and a.require_model:
        print(json.dumps({"error": reason, "require_model": True}))
        return 1

    if a.eval_candidates:
        return eval_candidates(a, rungs, lora_path, combo, adapter_sha, attempts, base)
    if a.input_dir:
        return curate_rows(a, rungs, lora_path, combo, adapter_sha, attempts, base)
    counts = {"model-14b": 0, "model-7b-fallback": 0,
              "deterministic-fallback": 0}
    h = hashlib.sha256()
    with open(a.out, "w") as out:
        for i in range(a.count):
            row = None
            topic = TOPICS[(a.seed + i) % len(TOPICS)]
            prompt = ROLE_PROMPT[a.role].format(topic=topic)
            while rungs:
                label, model_id, path = rungs[0]
                for attempt in range(attempts):
                    try:
                        text = model_generate(a.llama_cli, path, prompt,
                                              a.max_tokens, a.timeout,
                                              lora_path if label == "model-14b" else None)
                        if not text:
                            raise ValueError("empty completion")
                        row = {"id": f"{a.seed}-{i}", "text": text,
                               "source": f"model:{model_id}:Q4_K_M" + (f"+lora:{adapter_sha[:12]}" if label == "model-14b" and lora_path else ""),
                               "rung": label, "role": a.role, "topic": topic,
                               "generation": a.generation, "combo_hash": combo if label == "model-14b" else None}
                        break
                    except Exception as exc:
                        reason = f"{label}: {type(exc).__name__}"
                        if attempt + 1 < attempts:
                            delay = min(30, base * 2**attempt)
                            time.sleep(random.uniform(delay / 2, delay))
                if row is not None:
                    break
                rungs.pop(0)
                if a.runner_fallback and label=="model-14b" and not rungs:
                    expected=os.path.join("/home/runner/.cache/aios-models",MODEL_FILE)
                    if path!=expected or os.environ.get("GITHUB_ACTIONS")!="true":
                        raise ValueError("runner-only replacement")
                    os.unlink(path)
                    if subprocess.run(["bash","tools/fallback.sh"]).returncode==0:
                        rungs.append(("model-7b-fallback",FALLBACK_MODEL_ID,a.fallback_model))
                        ladder.append("model-7b-fallback")
            if row is None and a.require_model:
                print(json.dumps({"error": reason, "require_model": True}))
                return 1
            if row is None:
                row = fallback_row(rng, a.seed, i, reason or "unknown")
                row["rung"] = "deterministic-fallback"; row["role"] = a.role
            counts[row["rung"]] += 1
            line = json.dumps(row, sort_keys=True) + "\n"
            out.write(line); out.flush()  # stream rows out as produced
            h.update(line.encode())

    provenance = {"seed": a.seed, "role": a.role, "rows": a.count,
                  "generation": a.generation, "combo_hash": combo,
                  "parent_sha256": parent_sha, "adapter_sha256": adapter_sha,
                  "counts": counts, "model": MODEL_ID,
                  "fallback_model": FALLBACK_MODEL_ID, "quant": "Q4_K_M",
                  "ladder": ladder + ["deterministic-fallback"],
                  "fallback_reason": reason, "sha256": h.hexdigest()}
    with open(a.out + ".provenance.json", "w") as f:
        json.dump(provenance, f, indent=1, sort_keys=True)
    return 0


def _which(name):
    return any(os.path.isfile(os.path.join(d, name)) and
               os.access(os.path.join(d, name), os.X_OK)
               for d in os.environ.get("PATH", "").split(os.pathsep))


if __name__ == "__main__":
    sys.exit(main())
