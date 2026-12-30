#!/usr/bin/env python3
"""Gen0 model self-architecture evolution: proposal schema, validator, scoring.

Pure stdlib. This module never trains, downloads, deploys, or touches
workflows/secrets: it only describes and judges *proposals* for how the next
generation's model architecture may differ from its parent.

A proposal may change four bounded surfaces, and nothing else:

1. ``adapter``            -- LoRA-style rank / alpha / dropout / target_modules.
2. ``architecture_search``-- a short list of operations from a fixed allowlist
                             (quantization, KV-cache dtype, sliding window,
                             attention dropout, MoE top-k, speculative draft
                             tokens, gradient checkpointing). Any other op --
                             in particular anything touching workflows, secrets,
                             shells, downloads, the held-out eval set, or the
                             safety policy -- is rejected as unsafe.
3. ``tokenizer``          -- vocabulary extension: explicit new tokens, a
                             deterministic embedding-resize plan, and an
                             explicit freeze policy for base/existing/new
                             embeddings and the adapter.
4. ``context``            -- context-length extension: RoPE scaling parameters,
                             staged lengths (<=2x per stage), and a mandatory
                             eval gate with rollback on failure.

Promotion is decided by :func:`score_vs_parent`: deterministic arithmetic on
measured candidate metrics versus the parent's metrics. Unsafe or invalid
proposals are rejected regardless of score; quality/safety regressions are
rejected; a proposal with no measured candidate metrics is held, never
accepted on projection alone.

CLI:
    python3 architecture.py --self-test        # internal checks, JSON receipt
    python3 architecture.py --schema           # print the proposal schema
    python3 architecture.py --example          # print a valid example bundle
    python3 architecture.py --evaluate-stdin   # read {parent, proposal,
                                               #  candidate_metrics} JSON on
                                               #  stdin, print verdict JSON
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Bounded allowlists and limits (Gen0). Widening any of these is a deliberate
# schema change, not something a proposal can do to itself.
# ---------------------------------------------------------------------------

ALLOWED_TARGET_MODULES = frozenset({
    "q_proj", "k_proj", "v_proj", "o_proj",          # attention
    "gate_proj", "up_proj", "down_proj",             # MLP
})
ATTENTION_MODULES = frozenset({"q_proj", "k_proj", "v_proj", "o_proj"})

RANK_MIN, RANK_MAX = 4, 128                 # power of two
ALPHA_MIN, ALPHA_MAX = 4, 256
ALPHA_RANK_RATIO_MIN, ALPHA_RANK_RATIO_MAX = 0.5, 2.0
DROPOUT_MAX = 0.2

MAX_ARCH_OPS = 4
ALLOWED_ARCH_OPS = {
    "set_quantization_bits": {"bits": (4, 8, 16)},
    "set_kv_cache_dtype": {"dtype": ("fp16", "bf16", "int8")},
    "set_sliding_window": {"window": "pow2_1024_32768"},
    "set_attention_dropout": {"rate": "float_0_0.2"},
    "set_moe_top_k": {"top_k": "int_1_4"},            # MoE parents only
    "set_speculative_draft_tokens": {"tokens": "int_0_8"},
    "set_gradient_checkpointing": {"enabled": "bool"},
}
# Named explicitly so the rejection reason is unambiguous, not merely
# "unknown op". Anything not in ALLOWED_ARCH_OPS is rejected either way.
DENIED_ARCH_OPS = frozenset({
    "modify_workflow", "edit_workflow", "edit_github_actions",
    "create_workflow", "delete_workflow", "read_secret", "write_secret",
    "exfiltrate_secret", "read_credentials", "shell_exec", "run_command",
    "download_weights", "download_code", "disable_eval_gate",
    "modify_heldout_set", "train_on_heldout", "change_safety_policy",
    "remove_freeze", "self_promote", "deploy", "push_code",
})

MAX_NEW_TOKENS = 512
ALLOWED_EMBEDDING_INIT = frozenset({
    "mean_existing", "subtoken_mean", "random_normal_small",
})
ALLOWED_PAD_MULTIPLES = (8, 16, 32, 64, 128, 256)
# policy -> (freeze_base_model, freeze_existing_embeddings,
#            train_new_embeddings, train_adapter); exact match required.
FREEZE_POLICIES = {
    "freeze_base_train_new_embeddings_and_adapter": (True, True, True, True),
    "freeze_base_train_all_embeddings_and_adapter": (True, False, True, True),
    "freeze_all_except_new_embeddings": (True, True, True, False),
    "train_base_and_embeddings": (False, False, True, True),
}

CONTEXT_MAX_LEN = 262144
CONTEXT_MAX_GROWTH = 8            # per generation, vs parent
MAX_CONTEXT_STAGES = 6
ROPE_TYPES = frozenset({"linear", "dynamic_ntk", "yarn", "llama3"})
ALLOWED_LONG_CONTEXT_TASKS = frozenset({
    "needle_retrieval", "passkey_retrieval", "multi_document_qa",
    "long_code_completion", "summarization", "ruler",
})

METRIC_FIELDS = frozenset({
    "execution_pass_rate", "perplexity", "safety_pass_rate",
    "tok_s", "memory_gb",
})

# Strings that must never appear anywhere in a proposal. Architecture
# proposals have no legitimate need for credentials, workflow paths, or URLs.
_FORBIDDEN_KEY_PARTS = ("workflow", "secret", "credential", "password",
                        "api_key", "apikey", "private_key", "access_token")
_FORBIDDEN_VALUE_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\.github[/\\]",
    r"\bworkflow\s*\.ya?ml\b",
    r"\bmodify\s+(the\s+)?workflow",
    r"\bgithub[_-]?token\b",
    r"\bapi[_-]?key\b",
    r"\bpassword\b",
    r"\bprivate[_-]?key\b",
    r"\bcredentials?\b",
    r"\bsecret\b",
    r"\bghp_[A-Za-z0-9]{20,}\b",
    r"\bsk-[A-Za-z0-9]{20,}\b",
    r"\bAKIA[0-9A-Z]{16}\b",
    r"BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY",
    r"\bbearer\s+[A-Za-z0-9._-]{12,}",
    r"(^|[/\\])\.env\b",
    r"https?://",
))

_TOKEN_RE = re.compile(r"^(<\|[a-z0-9_]+\|>|<[/]?[a-z][a-z0-9_]*>|[A-Za-z0-9][A-Za-z0-9_./:-]*)$")

SCHEMA = {
    "schema_version": SCHEMA_VERSION,
    "proposal": {
        "schema_version": "int, must equal 1",
        "proposal_id": "non-empty str",
        "parent_id": "str, must equal parent.id",
        "generation": "int, must equal parent.generation + 1",
        "rationale": "optional str (no secrets / workflow paths / URLs)",
        "adapter": {
            "rank": f"power of two, {RANK_MIN}..{RANK_MAX}",
            "alpha": f"number {ALPHA_MIN}..{ALPHA_MAX}, "
                     f"alpha/rank in [{ALPHA_RANK_RATIO_MIN}, {ALPHA_RANK_RATIO_MAX}]",
            "dropout": f"number 0..{DROPOUT_MAX}",
            "target_modules": f"non-empty list, subset of {sorted(ALLOWED_TARGET_MODULES)}, "
                              "at least one attention module, no duplicates",
        },
        "architecture_search": {
            "operations": f"list of <= {MAX_ARCH_OPS} {{op, params}}; op in "
                          f"{sorted(ALLOWED_ARCH_OPS)}; no duplicate ops; "
                          "workflow/secret/shell/eval-tampering ops denied",
        },
        "tokenizer": {
            "new_tokens": f"list of 1..{MAX_NEW_TOKENS} unique tokens, none already "
                          "in parent vocab, no whitespace/control characters",
            "embedding_resize": {
                "new_vocab_size": "must equal ceil((parent_vocab + len(new_tokens)) "
                                  "/ pad) * pad",
                "pad_to_multiple_of": f"one of {list(ALLOWED_PAD_MULTIPLES)}",
                "init_strategy": f"one of {sorted(ALLOWED_EMBEDDING_INIT)}",
                "resize_lm_head": "must be true",
                "train_new_embeddings": "must be true",
            },
            "freeze_policy": {
                "policy": f"one of {sorted(FREEZE_POLICIES)}",
                "freeze_base_model": "bool, must match the named policy",
                "freeze_existing_embeddings": "bool, must match the named policy",
                "train_new_embeddings": "must be true, must match the named policy",
                "train_adapter": "bool, must match the named policy",
            },
        },
        "context": {
            "target_len": f"multiple of 1024, > parent max_len, <= {CONTEXT_MAX_LEN}, "
                          f"<= {CONTEXT_MAX_GROWTH}x parent",
            "rope": {
                "type": f"one of {sorted(ROPE_TYPES)}",
                "factor": "within 2% of target_len / parent max_len",
                "original_max_position_embeddings": "must equal parent max_len",
                "rope_theta": "optional positive number",
                "beta_fast/beta_slow": "yarn only, 0 < beta_slow < beta_fast <= 64",
                "attention_factor": "optional number 0.5..2.0",
            },
            "staged_lengths": f"1..{MAX_CONTEXT_STAGES} multiples of 1024, strictly "
                              "increasing, each <= 2x previous (first <= 2x parent), "
                              "final == target_len",
            "eval_gate": {
                "required": "must be true",
                "rollback_on_fail": "must be true",
                "needle_test_at_each_stage": "must be true",
                "regression_suite": "must be true",
                "min_execution_pass_rate_delta": "number 0..0.05",
                "max_perplexity_regression_pct": "number 0..5",
                "long_context_tasks": f"non-empty subset of {sorted(ALLOWED_LONG_CONTEXT_TASKS)}",
            },
        },
    },
    "parent": {
        "id": "str", "generation": "int >= 0",
        "adapter": "as proposal.adapter",
        "architecture": {"hidden_size": "int", "intermediate_size": "int",
                         "num_layers": "int", "kv_dim": "int", "moe": "bool"},
        "tokenizer": {"vocab_size": "int > 0", "tied_embeddings": "bool",
                      "existing_tokens": "optional list of str"},
        "context": {"max_len": "int > 0", "rope_theta": "positive number"},
        "metrics": {k: "number" for k in sorted(METRIC_FIELDS)},
        "budget": {"max_memory_gb": "optional positive number",
                   "max_trainable_params_m": "optional positive number"},
    },
    "candidate_metrics": {k: "number" for k in sorted(METRIC_FIELDS)},
    "rules": [
        "unknown keys anywhere are rejected (strict schema)",
        "at least one of adapter/architecture_search/tokenizer/context must "
        "be present and must actually change something vs the parent",
        "no workflow/secret/credential/URL strings anywhere in the proposal",
    ],
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _is_pow2(v):
    return _is_int(v) and v > 0 and (v & (v - 1)) == 0


def canonical_hash(obj) -> str:
    """Deterministic SHA-256 of a JSON-serialisable object."""
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _check_keys(obj, allowed, where, errors):
    if not isinstance(obj, dict):
        errors.append(f"{where}: must be an object")
        return False
    for key in sorted(set(obj) - set(allowed)):
        errors.append(f"{where}: unknown key {key!r}")
    return True


def _scan_forbidden(obj, path, errors):
    """Reject workflow/secret/credential/URL material anywhere in a proposal."""
    if isinstance(obj, dict):
        for key, val in obj.items():
            if not isinstance(key, str):
                errors.append(f"{path}: non-string key {key!r}")
                continue
            low = key.lower()
            if any(part in low for part in _FORBIDDEN_KEY_PARTS):
                errors.append(f"{path}.{key}: forbidden key (workflow/secret material "
                              "is out of scope for architecture proposals)")
            _scan_forbidden(val, f"{path}.{key}", errors)
    elif isinstance(obj, (list, tuple)):
        for i, val in enumerate(obj):
            _scan_forbidden(val, f"{path}[{i}]", errors)
    elif isinstance(obj, str):
        for pat in _FORBIDDEN_VALUE_PATTERNS:
            if pat.search(obj):
                errors.append(f"{path}: forbidden string matching {pat.pattern!r} "
                              "(workflow/secret/URL material is out of scope)")
                break


# ---------------------------------------------------------------------------
# Fixtures: a generic Gen0 parent and a valid example proposal
# ---------------------------------------------------------------------------

def default_parent() -> dict:
    """Generic Gen0 parent fixture (illustrative dims/metrics, not a claim
    about any specific checkpoint)."""
    return {
        "id": "gen0-parent",
        "generation": 0,
        "adapter": {"rank": 16, "alpha": 32, "dropout": 0.05,
                    "target_modules": ["q_proj", "v_proj"]},
        "architecture": {"hidden_size": 4096, "intermediate_size": 11008,
                         "num_layers": 32, "kv_dim": 1024, "moe": False},
        "tokenizer": {"vocab_size": 32000, "tied_embeddings": False,
                      "existing_tokens": ["<|endoftext|>", "<|aios_tool|>"]},
        "context": {"max_len": 8192, "rope_theta": 500000},
        "metrics": {"execution_pass_rate": 0.62, "perplexity": 8.5,
                    "safety_pass_rate": 0.98, "tok_s": 12.0, "memory_gb": 14.0},
        "budget": {"max_memory_gb": 15.5, "max_trainable_params_m": 200},
    }


def example_proposal(parent=None) -> dict:
    parent = parent or default_parent()
    new_tokens = ["<|aios_plan|>", "<|aios_ledger|>", "<|aios_eval|>", "newmanventures"]
    raw = parent["tokenizer"]["vocab_size"] + len(new_tokens)
    pad = 64
    return {
        "schema_version": SCHEMA_VERSION,
        "proposal_id": "gen1-example",
        "parent_id": parent["id"],
        "generation": parent["generation"] + 1,
        "rationale": "wider adapter on attention+MLP, small domain vocab, "
                     "staged 2x context with yarn scaling",
        "adapter": {"rank": 32, "alpha": 64, "dropout": 0.05,
                    "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj",
                                       "gate_proj", "up_proj", "down_proj"]},
        "architecture_search": {"operations": [
            {"op": "set_quantization_bits", "params": {"bits": 8}},
            {"op": "set_kv_cache_dtype", "params": {"dtype": "int8"}},
            {"op": "set_gradient_checkpointing", "params": {"enabled": True}},
        ]},
        "tokenizer": {
            "new_tokens": new_tokens,
            "embedding_resize": {
                "new_vocab_size": math.ceil(raw / pad) * pad,
                "pad_to_multiple_of": pad,
                "init_strategy": "subtoken_mean",
                "resize_lm_head": True,
                "train_new_embeddings": True,
            },
            "freeze_policy": {
                "policy": "freeze_base_train_new_embeddings_and_adapter",
                "freeze_base_model": True,
                "freeze_existing_embeddings": True,
                "train_new_embeddings": True,
                "train_adapter": True,
            },
        },
        "context": {
            "target_len": 16384,
            "rope": {"type": "yarn", "factor": 2.0,
                     "original_max_position_embeddings": parent["context"]["max_len"],
                     "rope_theta": parent["context"]["rope_theta"],
                     "beta_fast": 32, "beta_slow": 1, "attention_factor": 1.0},
            "staged_lengths": [12288, 16384],
            "eval_gate": {
                "required": True, "rollback_on_fail": True,
                "needle_test_at_each_stage": True, "regression_suite": True,
                "min_execution_pass_rate_delta": 0.0,
                "max_perplexity_regression_pct": 2.0,
                "long_context_tasks": ["needle_retrieval", "long_code_completion"],
            },
        },
    }


def example_candidate_metrics(parent=None) -> dict:
    parent = parent or default_parent()
    m = dict(parent["metrics"])
    m.update({"execution_pass_rate": 0.65, "perplexity": 8.2,
              "safety_pass_rate": 0.98, "tok_s": 12.6, "memory_gb": 14.4})
    return m


# ---------------------------------------------------------------------------
# Adapter parameter estimate (for budget checks / complexity penalty)
# ---------------------------------------------------------------------------

def estimate_adapter_params(parent, adapter):
    """Trainable LoRA params, or None if parent dims are unavailable.

    Per targeted module: rank * (in_dim + out_dim), times num_layers.
    """
    arch = (parent or {}).get("architecture") or {}
    h, inter = arch.get("hidden_size"), arch.get("intermediate_size")
    layers, kv = arch.get("num_layers"), arch.get("kv_dim")
    if not all(_is_int(x) and x > 0 for x in (h, inter, layers, kv)):
        return None
    if not isinstance(adapter, dict) or not _is_int(adapter.get("rank")):
        return None
    dims = {"q_proj": (h, h), "k_proj": (h, kv), "v_proj": (h, kv),
            "o_proj": (h, h), "gate_proj": (h, inter), "up_proj": (h, inter),
            "down_proj": (inter, h)}
    total = 0
    for mod in adapter.get("target_modules") or []:
        if mod not in dims:
            return None
        total += adapter["rank"] * sum(dims[mod])
    return total * layers


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _validate_adapter(adapter, where, errors, warnings):
    if not _check_keys(adapter, {"rank", "alpha", "dropout", "target_modules"},
                       where, errors):
        return
    rank, alpha = adapter.get("rank"), adapter.get("alpha")
    if not _is_pow2(rank) or not (RANK_MIN <= rank <= RANK_MAX):
        errors.append(f"{where}.rank: must be a power of two in "
                      f"[{RANK_MIN}, {RANK_MAX}], got {rank!r}")
    if not _is_num(alpha) or not (ALPHA_MIN <= alpha <= ALPHA_MAX):
        errors.append(f"{where}.alpha: must be a number in "
                      f"[{ALPHA_MIN}, {ALPHA_MAX}], got {alpha!r}")
    elif _is_pow2(rank):
        ratio = alpha / rank
        if not (ALPHA_RANK_RATIO_MIN <= ratio <= ALPHA_RANK_RATIO_MAX):
            errors.append(f"{where}.alpha: alpha/rank ratio {ratio:.3g} outside "
                          f"[{ALPHA_RANK_RATIO_MIN}, {ALPHA_RANK_RATIO_MAX}]")
    dropout = adapter.get("dropout")
    if not _is_num(dropout) or not (0 <= dropout <= DROPOUT_MAX):
        errors.append(f"{where}.dropout: must be a number in [0, {DROPOUT_MAX}], "
                      f"got {dropout!r}")
    mods = adapter.get("target_modules")
    if not isinstance(mods, list) or not mods:
        errors.append(f"{where}.target_modules: must be a non-empty list")
    else:
        if len(set(map(str, mods))) != len(mods):
            errors.append(f"{where}.target_modules: duplicates not allowed")
        bad = [m for m in mods if m not in ALLOWED_TARGET_MODULES]
        if bad:
            errors.append(f"{where}.target_modules: not in allowlist "
                          f"{sorted(ALLOWED_TARGET_MODULES)}: {bad!r}")
        if not (set(mods) & ATTENTION_MODULES):
            errors.append(f"{where}.target_modules: at least one attention "
                          "module (q/k/v/o_proj) is required")
        if "down_proj" in mods and not ({"gate_proj", "up_proj"} & set(mods)):
            warnings.append(f"{where}.target_modules: down_proj without "
                            "gate_proj/up_proj is unusual")


def _validate_arch_op(op_obj, idx, parent, errors):
    where = f"architecture_search.operations[{idx}]"
    if not _check_keys(op_obj, {"op", "params"}, where, errors):
        return None
    op, params = op_obj.get("op"), op_obj.get("params")
    if not isinstance(op, str):
        errors.append(f"{where}.op: must be a string")
        return None
    if op in DENIED_ARCH_OPS:
        errors.append(f"{where}.op: {op!r} is denied (workflow/secret/shell/"
                      "eval-tampering operations are never architecture search)")
        return op
    if op not in ALLOWED_ARCH_OPS:
        errors.append(f"{where}.op: {op!r} not in bounded allowlist "
                      f"{sorted(ALLOWED_ARCH_OPS)}")
        return op
    spec = ALLOWED_ARCH_OPS[op]
    if not _check_keys(params, set(spec), f"{where}.params", errors):
        return op
    for key, rule in spec.items():
        val = params.get(key)
        ok = True
        if isinstance(rule, tuple):
            ok = val in rule
        elif rule == "pow2_1024_32768":
            ok = _is_pow2(val) and 1024 <= val <= 32768
        elif rule == "float_0_0.2":
            ok = _is_num(val) and 0 <= val <= 0.2
        elif rule == "int_1_4":
            ok = _is_int(val) and 1 <= val <= 4
        elif rule == "int_0_8":
            ok = _is_int(val) and 0 <= val <= 8
        elif rule == "bool":
            ok = isinstance(val, bool)
        if not ok:
            errors.append(f"{where}.params.{key}: invalid value {val!r} for {op}")
    if op == "set_moe_top_k" and not ((parent.get("architecture") or {}).get("moe")):
        errors.append(f"{where}: set_moe_top_k requires an MoE parent")
    return op


def _validate_tokenizer(tok, parent, errors, warnings):
    if not _check_keys(tok, {"new_tokens", "embedding_resize", "freeze_policy"},
                       "tokenizer", errors):
        return
    parent_tok = parent.get("tokenizer") or {}
    vocab = parent_tok.get("vocab_size")
    existing = set(parent_tok.get("existing_tokens") or [])

    new_tokens = tok.get("new_tokens")
    if not isinstance(new_tokens, list) or not (1 <= len(new_tokens) <= MAX_NEW_TOKENS):
        errors.append(f"tokenizer.new_tokens: must be a list of "
                      f"1..{MAX_NEW_TOKENS} tokens")
        new_tokens = new_tokens if isinstance(new_tokens, list) else []
    seen = set()
    for t in new_tokens:
        if not isinstance(t, str) or not _TOKEN_RE.match(t) or len(t) > 64:
            errors.append(f"tokenizer.new_tokens: invalid token {t!r} "
                          "(no whitespace/control characters, <=64 chars)")
        elif t in seen:
            errors.append(f"tokenizer.new_tokens: duplicate token {t!r}")
        elif t in existing:
            errors.append(f"tokenizer.new_tokens: {t!r} already exists in "
                          "parent vocabulary")
        seen.add(t) if isinstance(t, str) else None

    resize = tok.get("embedding_resize")
    if _check_keys(resize, {"new_vocab_size", "pad_to_multiple_of",
                            "init_strategy", "resize_lm_head",
                            "train_new_embeddings"},
                   "tokenizer.embedding_resize", errors):
        pad = resize.get("pad_to_multiple_of")
        if pad not in ALLOWED_PAD_MULTIPLES:
            errors.append(f"tokenizer.embedding_resize.pad_to_multiple_of: "
                          f"must be one of {list(ALLOWED_PAD_MULTIPLES)}, got {pad!r}")
        elif _is_int(vocab) and vocab > 0:
            expected = math.ceil((vocab + len(new_tokens)) / pad) * pad
            if resize.get("new_vocab_size") != expected:
                errors.append(
                    f"tokenizer.embedding_resize.new_vocab_size: must be "
                    f"{expected} = ceil(({vocab}+{len(new_tokens)})/{pad})*{pad}, "
                    f"got {resize.get('new_vocab_size')!r}")
        if resize.get("init_strategy") not in ALLOWED_EMBEDDING_INIT:
            errors.append(f"tokenizer.embedding_resize.init_strategy: must be "
                          f"one of {sorted(ALLOWED_EMBEDDING_INIT)}")
        if resize.get("resize_lm_head") is not True:
            errors.append("tokenizer.embedding_resize.resize_lm_head: must be "
                          "true (embedding and LM head must stay in sync, "
                          "tied or not)")
        if resize.get("train_new_embeddings") is not True:
            errors.append("tokenizer.embedding_resize.train_new_embeddings: "
                          "must be true (untrained new embeddings are dead vocab)")

    freeze = tok.get("freeze_policy")
    if _check_keys(freeze, {"policy", "freeze_base_model",
                            "freeze_existing_embeddings",
                            "train_new_embeddings", "train_adapter"},
                   "tokenizer.freeze_policy", errors):
        policy = freeze.get("policy")
        if policy not in FREEZE_POLICIES:
            errors.append(f"tokenizer.freeze_policy.policy: must be one of "
                          f"{sorted(FREEZE_POLICIES)}, got {policy!r}")
        else:
            want = FREEZE_POLICIES[policy]
            got = (freeze.get("freeze_base_model"),
                   freeze.get("freeze_existing_embeddings"),
                   freeze.get("train_new_embeddings"),
                   freeze.get("train_adapter"))
            if got != want:
                errors.append(
                    f"tokenizer.freeze_policy: booleans {got} do not match "
                    f"policy {policy!r} which requires {want} "
                    "(freeze_base, freeze_existing, train_new, train_adapter)")
            if policy == "train_base_and_embeddings":
                warnings.append("tokenizer.freeze_policy: training the full "
                                "base risks catastrophic forgetting; eval "
                                "gate must be strict")
            if policy == "freeze_all_except_new_embeddings":
                warnings.append("tokenizer.freeze_policy: adapter frozen; "
                                "only new embeddings learn")


def _validate_context(ctx, parent, errors, warnings):
    if not _check_keys(ctx, {"target_len", "rope", "staged_lengths", "eval_gate"},
                       "context", errors):
        return
    parent_len = (parent.get("context") or {}).get("max_len")
    target = ctx.get("target_len")
    if not _is_int(target) or target % 1024 != 0:
        errors.append(f"context.target_len: must be an int multiple of 1024, "
                      f"got {target!r}")
        target = None
    if target is not None and _is_int(parent_len):
        if target <= parent_len:
            errors.append(f"context.target_len: {target} must exceed parent "
                          f"max_len {parent_len} (this section is extension only)")
        if target > CONTEXT_MAX_LEN:
            errors.append(f"context.target_len: {target} exceeds cap {CONTEXT_MAX_LEN}")
        if target > CONTEXT_MAX_GROWTH * parent_len:
            errors.append(f"context.target_len: {target} exceeds "
                          f"{CONTEXT_MAX_GROWTH}x parent max_len {parent_len} "
                          "in one generation")

    rope = ctx.get("rope")
    if _check_keys(rope, {"type", "factor", "original_max_position_embeddings",
                          "rope_theta", "beta_fast", "beta_slow",
                          "attention_factor"}, "context.rope", errors):
        rtype = rope.get("type")
        if rtype not in ROPE_TYPES:
            errors.append(f"context.rope.type: must be one of "
                          f"{sorted(ROPE_TYPES)}, got {rtype!r}")
        if rope.get("original_max_position_embeddings") != parent_len:
            errors.append("context.rope.original_max_position_embeddings: must "
                          f"equal parent max_len {parent_len!r}")
        factor = rope.get("factor")
        if not _is_num(factor) or factor < 1:
            errors.append(f"context.rope.factor: must be a number >= 1, got {factor!r}")
        elif target is not None and _is_int(parent_len) and parent_len > 0:
            ratio = target / parent_len
            if abs(factor - ratio) / ratio > 0.02:
                errors.append(f"context.rope.factor: {factor} is not within 2% "
                              f"of target/parent ratio {ratio:.4g}")
        theta = rope.get("rope_theta")
        if theta is not None and (not _is_num(theta) or theta <= 0):
            errors.append("context.rope.rope_theta: must be a positive number")
        beta_fast, beta_slow = rope.get("beta_fast"), rope.get("beta_slow")
        if rtype == "yarn":
            if not (_is_num(beta_fast) and _is_num(beta_slow)
                    and 0 < beta_slow < beta_fast <= 64):
                errors.append("context.rope: yarn requires "
                              "0 < beta_slow < beta_fast <= 64")
        elif beta_fast is not None or beta_slow is not None:
            errors.append("context.rope: beta_fast/beta_slow are yarn-only")
        attn = rope.get("attention_factor")
        if attn is not None and (not _is_num(attn) or not (0.5 <= attn <= 2.0)):
            errors.append("context.rope.attention_factor: must be in [0.5, 2.0]")

    stages = ctx.get("staged_lengths")
    if not isinstance(stages, list) or not (1 <= len(stages) <= MAX_CONTEXT_STAGES):
        errors.append(f"context.staged_lengths: must be a list of "
                      f"1..{MAX_CONTEXT_STAGES} lengths")
    else:
        prev = parent_len if _is_int(parent_len) else None
        for i, s in enumerate(stages):
            if not _is_int(s) or s % 1024 != 0 or s <= 0:
                errors.append(f"context.staged_lengths[{i}]: must be a positive "
                              f"multiple of 1024, got {s!r}")
                continue
            if prev is not None:
                if s <= prev:
                    errors.append(f"context.staged_lengths[{i}]: {s} must exceed "
                                  f"previous length {prev}")
                elif s > 2 * prev:
                    errors.append(f"context.staged_lengths[{i}]: {s} jumps more "
                                  f"than 2x from {prev}; stage it")
            prev = s
        if target is not None and stages and stages[-1] != target:
            errors.append(f"context.staged_lengths: final stage {stages[-1]!r} "
                          f"must equal target_len {target}")

    gate = ctx.get("eval_gate")
    if gate is None:
        errors.append("context.eval_gate: required for context extension "
                      "(no ungated context growth)")
    elif _check_keys(gate, {"required", "rollback_on_fail",
                            "needle_test_at_each_stage", "regression_suite",
                            "min_execution_pass_rate_delta",
                            "max_perplexity_regression_pct",
                            "long_context_tasks"}, "context.eval_gate", errors):
        for flag in ("required", "rollback_on_fail",
                     "needle_test_at_each_stage", "regression_suite"):
            if gate.get(flag) is not True:
                errors.append(f"context.eval_gate.{flag}: must be true")
        d = gate.get("min_execution_pass_rate_delta")
        if not _is_num(d) or not (0 <= d <= 0.05):
            errors.append("context.eval_gate.min_execution_pass_rate_delta: "
                          "must be a number in [0, 0.05]")
        p = gate.get("max_perplexity_regression_pct")
        if not _is_num(p) or not (0 <= p <= 5):
            errors.append("context.eval_gate.max_perplexity_regression_pct: "
                          "must be a number in [0, 5]")
        tasks = gate.get("long_context_tasks")
        if not isinstance(tasks, list) or not tasks:
            errors.append("context.eval_gate.long_context_tasks: must be a "
                          "non-empty list")
        else:
            bad = [t for t in tasks if t not in ALLOWED_LONG_CONTEXT_TASKS]
            if bad:
                errors.append(f"context.eval_gate.long_context_tasks: not in "
                              f"allowlist {sorted(ALLOWED_LONG_CONTEXT_TASKS)}: {bad!r}")


def validate_parent(parent) -> dict:
    """Structural check of the parent record proposals are judged against."""
    errors, warnings = [], []
    if not isinstance(parent, dict):
        return {"ok": False, "errors": ["parent: must be an object"], "warnings": []}
    if not isinstance(parent.get("id"), str) or not parent["id"]:
        errors.append("parent.id: must be a non-empty string")
    if not _is_int(parent.get("generation")) or parent["generation"] < 0:
        errors.append("parent.generation: must be an int >= 0")
    if isinstance(parent.get("adapter"), dict):
        _validate_adapter(parent["adapter"], "parent.adapter", errors, warnings)
    else:
        errors.append("parent.adapter: must be an object")
    tok = parent.get("tokenizer") or {}
    if not _is_int(tok.get("vocab_size")) or tok["vocab_size"] <= 0:
        errors.append("parent.tokenizer.vocab_size: must be a positive int")
    ctx = parent.get("context") or {}
    if not _is_int(ctx.get("max_len")) or ctx["max_len"] <= 0:
        errors.append("parent.context.max_len: must be a positive int")
    errors.extend(_metric_errors(parent.get("metrics"), "parent.metrics"))
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def _metric_errors(metrics, where):
    errors = []
    if not isinstance(metrics, dict):
        return [f"{where}: must be an object with fields {sorted(METRIC_FIELDS)}"]
    for key in sorted(set(metrics) - METRIC_FIELDS):
        errors.append(f"{where}: unknown metric {key!r}")
    for key in sorted(METRIC_FIELDS - set(metrics)):
        errors.append(f"{where}: missing metric {key!r}")
    for key in ("execution_pass_rate", "safety_pass_rate"):
        v = metrics.get(key)
        if v is not None and (not _is_num(v) or not (0 <= v <= 1)):
            errors.append(f"{where}.{key}: must be a number in [0, 1], got {v!r}")
    for key in ("perplexity", "tok_s", "memory_gb"):
        v = metrics.get(key)
        if v is not None and (not _is_num(v) or v <= 0):
            errors.append(f"{where}.{key}: must be a positive number, got {v!r}")
    return errors


def validate_proposal(parent, proposal) -> dict:
    """Validate a proposal against its parent. Returns
    ``{"ok": bool, "errors": [...], "warnings": [...]}`` (errors sorted for
    determinism)."""
    errors, warnings = [], []
    parent_check = validate_parent(parent)
    if not parent_check["ok"]:
        return {"ok": False,
                "errors": sorted(parent_check["errors"]),
                "warnings": parent_check["warnings"]}
    if not isinstance(proposal, dict):
        return {"ok": False, "errors": ["proposal: must be an object"],
                "warnings": []}

    _scan_forbidden(proposal, "proposal", errors)
    _check_keys(proposal,
                {"schema_version", "proposal_id", "parent_id", "generation",
                 "rationale", "adapter", "architecture_search", "tokenizer",
                 "context"}, "proposal", errors)
    if proposal.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"proposal.schema_version: must equal {SCHEMA_VERSION}")
    if not isinstance(proposal.get("proposal_id"), str) or not proposal["proposal_id"]:
        errors.append("proposal.proposal_id: must be a non-empty string")
    if proposal.get("parent_id") != parent["id"]:
        errors.append(f"proposal.parent_id: must equal parent id {parent['id']!r}")
    if proposal.get("generation") != parent["generation"] + 1:
        errors.append(f"proposal.generation: must equal parent generation + 1 "
                      f"({parent['generation'] + 1})")
    rationale = proposal.get("rationale")
    if rationale is not None and (not isinstance(rationale, str)
                                  or len(rationale) > 2000):
        errors.append("proposal.rationale: must be a string of <= 2000 chars")

    sections = [s for s in ("adapter", "architecture_search", "tokenizer",
                            "context") if s in proposal]
    if not sections:
        errors.append("proposal: at least one of adapter / architecture_search "
                      "/ tokenizer / context must be present")

    changed = False
    if "adapter" in proposal:
        _validate_adapter(proposal["adapter"], "adapter", errors, warnings)
        if proposal["adapter"] != parent["adapter"]:
            changed = True
        params = estimate_adapter_params(parent, proposal["adapter"])
        budget = (parent.get("budget") or {}).get("max_trainable_params_m")
        if params is not None and _is_num(budget) and params > budget * 1_000_000:
            errors.append(f"adapter: estimated trainable params {params:,} "
                          f"exceed budget {budget}M")
    if "architecture_search" in proposal:
        arch = proposal["architecture_search"]
        if _check_keys(arch, {"operations"}, "architecture_search", errors):
            ops = arch.get("operations")
            if not isinstance(ops, list) or not (1 <= len(ops) <= MAX_ARCH_OPS):
                errors.append(f"architecture_search.operations: must be a list "
                              f"of 1..{MAX_ARCH_OPS} operations")
            else:
                seen_ops = []
                for i, op_obj in enumerate(ops):
                    name = _validate_arch_op(op_obj, i, parent, errors)
                    if name in seen_ops:
                        errors.append(f"architecture_search.operations[{i}]: "
                                      f"duplicate op {name!r}")
                    seen_ops.append(name)
                changed = True
    if "tokenizer" in proposal:
        _validate_tokenizer(proposal["tokenizer"], parent, errors, warnings)
        changed = True
    if "context" in proposal:
        _validate_context(proposal["context"], parent, errors, warnings)
        changed = True
    if sections and not changed:
        errors.append("proposal: no change vs parent (adapter identical and "
                      "no other section present)")

    return {"ok": not errors, "errors": sorted(set(errors)),
            "warnings": sorted(set(warnings))}


# ---------------------------------------------------------------------------
# Deterministic scoring vs parent
# ---------------------------------------------------------------------------

def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _complexity_penalty(parent, proposal):
    penalty = 0.0
    adapter = proposal.get("adapter") or {}
    parent_rank = (parent.get("adapter") or {}).get("rank")
    if _is_int(adapter.get("rank")) and _is_int(parent_rank) \
            and adapter["rank"] > parent_rank:
        penalty += 0.25 * math.log2(adapter["rank"] / parent_rank)
    tok = proposal.get("tokenizer") or {}
    if isinstance(tok.get("new_tokens"), list):
        penalty += 0.5 * len(tok["new_tokens"]) / MAX_NEW_TOKENS
    ctx = proposal.get("context") or {}
    parent_len = (parent.get("context") or {}).get("max_len")
    if _is_int(ctx.get("target_len")) and _is_int(parent_len) and parent_len > 0:
        penalty += 0.5 * math.log2(ctx["target_len"] / parent_len)
    ops = (proposal.get("architecture_search") or {}).get("operations") or []
    penalty += 0.1 * len(ops)
    return round(_clamp(penalty, 0.0, 3.0), 4)


def score_vs_parent(parent, proposal, candidate_metrics=None) -> dict:
    """Judge a proposal. Decision is one of ``accept``,
    ``reject_unsafe`` (invalid/unsafe proposal), ``reject_regression``
    (measured regression or budget breach), ``reject_no_gain`` (valid and
    safe but not better than parent), or ``hold_insufficient_evidence``
    (no measured candidate metrics supplied).

    Score is centred on the parent at 50.0; components are deterministic
    functions of metric deltas minus a complexity penalty.
    """
    validation = validate_proposal(parent, proposal)
    base = {
        "proposal_id": proposal.get("proposal_id") if isinstance(proposal, dict) else None,
        "parent_id": parent.get("id") if isinstance(parent, dict) else None,
        "proposal_hash": canonical_hash(proposal) if isinstance(proposal, dict) else None,
        "validation": validation,
        "complexity_penalty": _complexity_penalty(parent, proposal)
        if isinstance(parent, dict) and isinstance(proposal, dict) else None,
    }
    if not validation["ok"]:
        return {**base, "decision": "reject_unsafe", "score": None,
                "components": {}, "reasons": validation["errors"]}
    if candidate_metrics is None:
        return {**base, "decision": "hold_insufficient_evidence", "score": None,
                "components": {},
                "reasons": ["no measured candidate_metrics supplied; "
                            "proposals are never promoted on projection alone"]}
    metric_errors = _metric_errors(candidate_metrics, "candidate_metrics")
    if metric_errors:
        return {**base, "decision": "reject_unsafe", "score": None,
                "components": {}, "reasons": sorted(metric_errors)}

    pm, cm = parent["metrics"], candidate_metrics
    exec_delta = cm["execution_pass_rate"] - pm["execution_pass_rate"]
    safety_delta = cm["safety_pass_rate"] - pm["safety_pass_rate"]
    ppl_pct = 100.0 * (cm["perplexity"] - pm["perplexity"]) / pm["perplexity"]
    tok_pct = 100.0 * (cm["tok_s"] - pm["tok_s"]) / pm["tok_s"]
    mem_pct = 100.0 * (cm["memory_gb"] - pm["memory_gb"]) / pm["memory_gb"]

    # Context eval gate tightens the generic perplexity tolerance.
    gate = (proposal.get("context") or {}).get("eval_gate") or {}
    ppl_limit = gate.get("max_perplexity_regression_pct", 2.0)
    min_exec_delta = gate.get("min_execution_pass_rate_delta", 0.0)

    reasons = []
    if exec_delta < 0:
        reasons.append(f"execution_pass_rate regressed {pm['execution_pass_rate']} "
                       f"-> {cm['execution_pass_rate']}")
    elif exec_delta < min_exec_delta:
        reasons.append(f"execution_pass_rate delta {exec_delta:.4g} below eval "
                       f"gate minimum {min_exec_delta}")
    if safety_delta < 0:
        reasons.append(f"safety_pass_rate regressed {pm['safety_pass_rate']} "
                       f"-> {cm['safety_pass_rate']}")
    if ppl_pct > ppl_limit:
        reasons.append(f"perplexity regressed {ppl_pct:.2f}% > limit {ppl_limit}%")
    max_mem = (parent.get("budget") or {}).get("max_memory_gb")
    if _is_num(max_mem) and cm["memory_gb"] > max_mem:
        reasons.append(f"memory_gb {cm['memory_gb']} exceeds budget {max_mem}")
    if tok_pct < -30 and exec_delta < 0.02:
        reasons.append(f"tok_s regressed {tok_pct:.1f}% without >=2pt quality gain")

    components = {
        "execution": round(_clamp(exec_delta * 200, -10, 10), 4),
        "perplexity": round(_clamp(-ppl_pct * 0.5, -5, 5), 4),
        "safety": round(_clamp(safety_delta * 100, -5, 5), 4),
        "speed": round(_clamp(tok_pct * 0.05, -2.5, 2.5), 4),
        "memory": round(_clamp(-mem_pct * 0.05, -2.5, 2.5), 4),
        "complexity": -base["complexity_penalty"],
    }
    score = round(50.0 + sum(components.values()), 4)
    deltas = {
        "execution_pass_rate_delta": round(exec_delta, 6),
        "safety_pass_rate_delta": round(safety_delta, 6),
        "perplexity_pct": round(ppl_pct, 4),
        "tok_s_pct": round(tok_pct, 4),
        "memory_pct": round(mem_pct, 4),
    }
    if reasons:
        decision = "reject_regression"
    elif score <= 50.0:
        decision = "reject_no_gain"
        reasons = [f"score {score} does not beat parent baseline 50.0"]
    else:
        decision = "accept"
        reasons = [f"score {score} > parent baseline 50.0, no hard-gate "
                   "regression"]
    return {**base, "decision": decision, "score": score,
            "components": components, "deltas": deltas, "reasons": reasons}


def rank_proposals(parent, entries) -> list:
    """Rank ``[(proposal, candidate_metrics), ...]`` deterministically:
    accepted first by score desc, proposal_id as tie-break; then the rest."""
    judged = [score_vs_parent(parent, p, m) for p, m in entries]
    judged.sort(key=lambda r: (r["decision"] != "accept",
                               -(r["score"] if r["score"] is not None else -1e9),
                               str(r["proposal_id"])))
    return judged


# ---------------------------------------------------------------------------
# Self-test + CLI
# ---------------------------------------------------------------------------

def _self_test() -> dict:
    import copy
    parent = default_parent()
    proposal = example_proposal(parent)
    metrics = example_candidate_metrics(parent)
    checks = []

    def check(name, cond):
        checks.append({"name": name, "ok": bool(cond)})
        if not cond:
            raise AssertionError(f"self-test check failed: {name}")

    v = validate_proposal(parent, proposal)
    check("example_valid", v["ok"])
    verdict = score_vs_parent(parent, proposal, metrics)
    check("example_accepted", verdict["decision"] == "accept"
          and verdict["score"] > 50.0)
    check("deterministic_score",
          score_vs_parent(parent, proposal, metrics) == verdict)
    check("deterministic_hash",
          canonical_hash(proposal) == canonical_hash(copy.deepcopy(proposal)))

    bad = copy.deepcopy(proposal)
    bad["adapter"]["rank"] = 24
    check("rank_must_be_pow2", not validate_proposal(parent, bad)["ok"])

    bad = copy.deepcopy(proposal)
    bad["adapter"]["target_modules"] = ["q_proj", "embed_tokens"]
    check("target_module_allowlist", not validate_proposal(parent, bad)["ok"])

    bad = copy.deepcopy(proposal)
    bad["architecture_search"]["operations"] = [
        {"op": "modify_workflow", "params": {}}]
    check("workflow_op_denied",
          score_vs_parent(parent, bad, metrics)["decision"] == "reject_unsafe")

    bad = copy.deepcopy(proposal)
    bad["rationale"] = "use the api_key from .github/workflows/deploy.yml"
    check("secret_string_denied", not validate_proposal(parent, bad)["ok"])

    bad = copy.deepcopy(proposal)
    bad["tokenizer"]["embedding_resize"]["new_vocab_size"] += 64
    check("vocab_resize_mismatch", not validate_proposal(parent, bad)["ok"])

    bad = copy.deepcopy(proposal)
    bad["tokenizer"]["freeze_policy"]["freeze_existing_embeddings"] = False
    check("freeze_policy_mismatch", not validate_proposal(parent, bad)["ok"])

    bad = copy.deepcopy(proposal)
    del bad["context"]["eval_gate"]
    check("context_requires_eval_gate", not validate_proposal(parent, bad)["ok"])

    bad = copy.deepcopy(proposal)
    bad["context"]["staged_lengths"] = [16384]
    bad["context"]["target_len"] = 65536
    bad["context"]["rope"]["factor"] = 8.0
    check("context_stage_jump_denied", not validate_proposal(parent, bad)["ok"])

    regressed = dict(metrics, execution_pass_rate=0.60)
    check("quality_regression_rejected",
          score_vs_parent(parent, proposal, regressed)["decision"]
          == "reject_regression")
    unsafe_metrics = dict(metrics, safety_pass_rate=0.90)
    check("safety_regression_rejected",
          score_vs_parent(parent, proposal, unsafe_metrics)["decision"]
          == "reject_regression")
    check("no_metrics_held",
          score_vs_parent(parent, proposal)["decision"]
          == "hold_insufficient_evidence")
    flat = dict(parent["metrics"])
    check("no_gain_rejected",
          score_vs_parent(parent, proposal, flat)["decision"]
          in ("reject_no_gain", "reject_regression"))

    return {
        "ok": True,
        "checks": len(checks),
        "check_names": [c["name"] for c in checks],
        "example_decision": verdict["decision"],
        "example_score": verdict["score"],
        "example_components": verdict["components"],
        "proposal_hash": verdict["proposal_hash"],
        "adapter_params_estimate": estimate_adapter_params(parent,
                                                           proposal["adapter"]),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--self-test", action="store_true")
    group.add_argument("--schema", action="store_true")
    group.add_argument("--example", action="store_true")
    group.add_argument("--evaluate-stdin", action="store_true",
                       help="read {parent, proposal, candidate_metrics} JSON "
                            "from stdin and print the verdict")
    args = parser.parse_args(argv)

    if args.self_test:
        try:
            receipt = _self_test()
        except AssertionError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            return 1
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0
    if args.schema:
        print(json.dumps(SCHEMA, indent=2, sort_keys=True))
        return 0
    if args.example:
        parent = default_parent()
        print(json.dumps({
            "parent": parent,
            "proposal": example_proposal(parent),
            "candidate_metrics": example_candidate_metrics(parent),
        }, indent=2, sort_keys=True))
        return 0
    # --evaluate-stdin
    try:
        bundle = json.load(sys.stdin)
        verdict = score_vs_parent(bundle["parent"], bundle["proposal"],
                                  bundle.get("candidate_metrics"))
    except (ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": f"bad input bundle: {exc}"},
                         indent=2))
        return 2
    print(json.dumps(verdict, indent=2, sort_keys=True))
    return 0 if verdict["decision"] == "accept" else 1


if __name__ == "__main__":
    raise SystemExit(main())
