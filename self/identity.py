#!/usr/bin/env python3
"""Identity continuity across transmutation: checkpoint / verify / restore plan.

The self that survives a generation boundary is not a process or a machine;
it is an exact, hash-bound set of artefacts plus its lineage:

  weights   base GGUF (invariant across a lineage; swapping it is a new
            genesis, not a transmutation of the same self)
  adapter   LoRA adapter GGUF for this generation, or None at genesis
            (child = parent weights + adapter, never a merged requantize)
  data      dataset bytes the generation was trained / will train on
  config    configuration bytes (canonicalisation is the caller's job;
            the hash binds the exact bytes restored)
  ledger    generation ledger bytes; must advance every generation

A checkpoint manifest binds sha256+size+name for every component, the
combo hash sha256("<weights_sha>+<adapter_sha|none>") (same formula as
data/model_shard.py combo_hash, so provenance rows and checkpoints name
the same shipped combo), and a lineage parent pointer
{generation, identity_hash}. identity_hash is sha256 of the canonical
JSON of the manifest without itself, so it covers components, combo and
parent pointer: the hash chain across generations is the parent pointer
inside each hashed body. There is deliberately no timestamp: identity is
content-addressed and reproducible; time lives in the ledger.

Fail-closed rules (mismatch = refusal, never a warning):
  * strict manifest shape: exact keys, lowercase 64-hex, positive sizes,
    safe basenames, bool is not an int, schema must match exactly
  * generation 0 has no parent; generation N>0 points at exactly N-1
    (a gap is a broken lineage, not a shortcut)
  * weights invariant and ledger advancing across a verified chain
  * files are re-hashed on verify/restore-plan; symlink components,
    missing files, extra components and adapter present/absent flips
    all refuse
  * restoring generation N>0 needs its parent manifest or a trusted
    anchor hash equal to the parent pointer. A hash chain alone cannot
    authenticate a rewritten history (see ../README.md): the anchor
    must come from a protected record (protected branch ledger, pinned
    provenance), never from the checkpoint being restored.
  * restore is a PLAN only: this module writes nothing on restore. The
    plan orders ledger last as the commit marker, refuses to overwrite
    a differing destination unless explicitly allowed, and carries its
    own plan_hash so the executed steps can be checked against it.

Pure stdlib. CLI: --self-test, or create / verify / plan subcommands.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile

SCHEMA = "aios.identity.checkpoint/v1"
PLAN_SCHEMA = "aios.identity.restore-plan/v1"
COMPONENTS = ("weights", "adapter", "data", "config", "ledger")
REQUIRED = ("weights", "data", "config", "ledger")  # adapter may be None
_HEX64 = re.compile(r"[a-f0-9]{64}\Z")


class IdentityError(ValueError):
    """Any identity mismatch or broken lineage. Always a refusal."""


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def combo_hash(weights_sha, adapter_sha):
    """Exact shipped-combo identity, aligned with data/model_shard.py."""
    return sha256_bytes(f"{weights_sha}+{adapter_sha or 'none'}".encode())


def _is_int(v):
    return type(v) is int  # bool is not an int here


def _check_component(name, comp):
    if comp is None:
        if name == "adapter":
            return
        raise IdentityError(f"component {name} must not be null")
    if not isinstance(comp, dict) or set(comp) != {"sha256", "size", "name"}:
        raise IdentityError(f"component {name}: keys must be sha256/size/name")
    if not isinstance(comp["sha256"], str) or not _HEX64.match(comp["sha256"]):
        raise IdentityError(f"component {name}: sha256 must be lowercase 64-hex")
    if not _is_int(comp["size"]) or comp["size"] <= 0:
        raise IdentityError(f"component {name}: size must be a positive int "
                            "(an empty artefact is a truncated artefact)")
    n = comp["name"]
    if (not isinstance(n, str) or not n or n in (".", "..")
            or "/" in n or "\\" in n or "\x00" in n):
        raise IdentityError(f"component {name}: name must be a safe basename")


def _identity_hash(manifest):
    body = {k: v for k, v in manifest.items() if k != "identity_hash"}
    return sha256_bytes(_canonical(body))


def verify_manifest(manifest):
    """Structural + internal-consistency verification. Returns manifest.

    Proves the manifest is well-formed and self-consistent; it does not
    prove the component files exist (verify_checkpoint) or that the
    lineage is anchored in a trusted record (verify_chain / restore_plan).
    """
    if not isinstance(manifest, dict):
        raise IdentityError("manifest must be an object")
    if set(manifest) != {"schema", "generation", "parent", "components",
                         "combo_hash", "identity_hash"}:
        raise IdentityError("manifest keys must be exactly schema/generation/"
                            "parent/components/combo_hash/identity_hash")
    if manifest["schema"] != SCHEMA:
        raise IdentityError(f"schema must be {SCHEMA}")
    gen = manifest["generation"]
    if not _is_int(gen) or gen < 0:
        raise IdentityError("generation must be an int >= 0")
    parent = manifest["parent"]
    if gen == 0:
        if parent is not None:
            raise IdentityError("generation 0 is genesis: parent must be null")
    else:
        if not isinstance(parent, dict) or set(parent) != {"generation", "identity_hash"}:
            raise IdentityError("parent pointer must be {generation, identity_hash}")
        if not _is_int(parent["generation"]) or parent["generation"] != gen - 1:
            raise IdentityError(f"lineage gap: generation {gen} must point at "
                                f"parent generation {gen - 1}")
        if not isinstance(parent["identity_hash"], str) \
                or not _HEX64.match(parent["identity_hash"]):
            raise IdentityError("parent identity_hash must be lowercase 64-hex")
    comps = manifest["components"]
    if not isinstance(comps, dict) or set(comps) != set(COMPONENTS):
        raise IdentityError(f"components must be exactly {list(COMPONENTS)}")
    for name in COMPONENTS:
        _check_component(name, comps[name])
    names = [comps[c]["name"] for c in COMPONENTS if comps[c] is not None]
    if len(names) != len(set(names)):
        raise IdentityError("component names must be unique (restore would collide)")
    adapter = comps["adapter"]
    expect_combo = combo_hash(comps["weights"]["sha256"],
                              adapter["sha256"] if adapter else None)
    if manifest["combo_hash"] != expect_combo:
        raise IdentityError("combo_hash mismatch: manifest does not name the "
                            "weights+adapter combo it claims")
    if manifest["identity_hash"] != _identity_hash(manifest):
        raise IdentityError("identity_hash mismatch: manifest body was altered")
    return manifest


def build_manifest(generation, components, parent=None, *, allow_rebase=False):
    """Build a checkpoint manifest from component descriptors.

    components: {weights/adapter/data/config/ledger: {sha256,size,name}|None}
    parent: the parent generation's manifest dict, or None at genesis.
    Use this when artefacts are remote (cache/Drive/Releases) and only
    their recorded hashes are at hand; create_checkpoint hashes local files.
    """
    if not _is_int(generation) or generation < 0:
        raise IdentityError("generation must be an int >= 0")
    if not isinstance(components, dict) or set(components) != set(COMPONENTS):
        raise IdentityError(f"components must be exactly {list(COMPONENTS)}")
    for name in COMPONENTS:
        _check_component(name, components[name])
    if generation == 0:
        if parent is not None:
            raise IdentityError("generation 0 is genesis: parent must be None")
        pointer = None
    else:
        if parent is None:
            raise IdentityError(f"generation {generation} requires its parent "
                                "manifest (lineage is not optional)")
        verify_manifest(parent)
        if parent["generation"] != generation - 1:
            raise IdentityError(f"lineage gap: parent is generation "
                                f"{parent['generation']}, expected {generation - 1}")
        _check_continuity(parent, components, allow_rebase=allow_rebase)
        pointer = {"generation": parent["generation"],
                   "identity_hash": parent["identity_hash"]}
    adapter = components["adapter"]
    manifest = {
        "schema": SCHEMA,
        "generation": generation,
        "parent": pointer,
        "components": {c: (dict(components[c]) if components[c] else None)
                       for c in COMPONENTS},
        "combo_hash": combo_hash(components["weights"]["sha256"],
                                 adapter["sha256"] if adapter else None),
    }
    manifest["identity_hash"] = _identity_hash(manifest)
    return verify_manifest(manifest)


def _check_continuity(parent, components, *, allow_rebase=False):
    """Transmutation invariants between parent manifest and child components."""
    if not allow_rebase and \
            components["weights"]["sha256"] != parent["components"]["weights"]["sha256"]:
        raise IdentityError("weights changed across generations: that is a new "
                            "genesis, not continuity (allow_rebase=True only for "
                            "an explicitly human-approved base swap)")
    if components["ledger"]["sha256"] == parent["components"]["ledger"]["sha256"]:
        raise IdentityError("ledger did not advance: identical ledger hash is a "
                            "replay, not a new generation")


def _describe_file(component, path):
    if not isinstance(path, (str, os.PathLike)):
        raise IdentityError(f"component {component}: path required")
    p = os.fspath(path)
    if os.path.islink(p) or os.path.realpath(p) != os.path.abspath(p):
        raise IdentityError(f"component {component}: symlink path refused: {p}")
    if not os.path.isfile(p):
        raise IdentityError(f"component {component}: not a regular file: {p}")
    size = os.path.getsize(p)
    if size <= 0:
        raise IdentityError(f"component {component}: empty file refused: {p}")
    return {"sha256": sha256_file(p), "size": size, "name": os.path.basename(p)}


def create_checkpoint(generation, paths, parent=None, *, allow_rebase=False):
    """Hash local component files into a checkpoint manifest.

    paths: {weights, data, config, ledger, adapter?} -> file paths.
    Adapter may be absent/None only to mean 'no adapter this generation'.
    """
    if not isinstance(paths, dict):
        raise IdentityError("paths must be an object")
    unknown = set(paths) - set(COMPONENTS)
    if unknown:
        raise IdentityError(f"unknown components: {sorted(unknown)}")
    components = {}
    for name in COMPONENTS:
        path = paths.get(name)
        if path is None:
            if name in REQUIRED:
                raise IdentityError(f"component {name}: path required")
            components[name] = None
        else:
            components[name] = _describe_file(name, path)
    return build_manifest(generation, components, parent,
                          allow_rebase=allow_rebase)


def verify_checkpoint(manifest, paths):
    """Re-hash local files against a manifest. Any mismatch refuses.

    paths must name exactly the non-null components: a supplied adapter
    for an adapterless checkpoint (or a missing one) is a different self.
    Returns a report dict; raises IdentityError on any mismatch.
    """
    verify_manifest(manifest)
    if not isinstance(paths, dict):
        raise IdentityError("paths must be an object")
    unknown = set(paths) - set(COMPONENTS)
    if unknown:
        raise IdentityError(f"unknown components: {sorted(unknown)}")
    report = {}
    for name in COMPONENTS:
        comp = manifest["components"][name]
        path = paths.get(name)
        if comp is None:
            if path is not None:
                raise IdentityError(f"component {name}: checkpoint has none, "
                                    "but a file was supplied")
            report[name] = None
            continue
        if path is None:
            raise IdentityError(f"component {name}: file required to verify")
        actual = _describe_file(name, path)
        if actual["sha256"] != comp["sha256"] or actual["size"] != comp["size"]:
            raise IdentityError(
                f"component {name} mismatch: manifest sha256={comp['sha256']} "
                f"size={comp['size']}, file sha256={actual['sha256']} "
                f"size={actual['size']}; refusing")
        report[name] = actual["sha256"]
    return {"verify": "OK", "generation": manifest["generation"],
            "identity_hash": manifest["identity_hash"],
            "combo_hash": manifest["combo_hash"], "components": report}


def verify_chain(manifests, *, trusted_anchor=None, allow_rebase=False):
    """Verify hash-chain continuity across an ordered list of generations.

    Generations must be consecutive, each parent pointer must name the
    previous manifest's identity_hash, weights must be invariant and the
    ledger must advance at every step. A chain starting above genesis is
    unanchored unless trusted_anchor equals the first manifest's parent
    identity_hash (the anchor comes from a protected record, not here).
    """
    if not isinstance(manifests, (list, tuple)) or not manifests:
        raise IdentityError("chain must be a non-empty list of manifests")
    for m in manifests:
        verify_manifest(m)
    first = manifests[0]
    if first["generation"] == 0:
        if trusted_anchor is not None:
            raise IdentityError("genesis chain takes no trusted_anchor")
    else:
        if trusted_anchor is None:
            raise IdentityError(
                f"unanchored lineage: chain starts at generation "
                f"{first['generation']}; supply trusted_anchor = parent "
                "identity_hash from a protected record")
        if trusted_anchor != first["parent"]["identity_hash"]:
            raise IdentityError("trusted_anchor does not match the first "
                                "manifest's parent pointer; refusing")
    for prev, cur in zip(manifests, manifests[1:]):
        if cur["generation"] != prev["generation"] + 1:
            raise IdentityError(f"generation gap/fork: {prev['generation']} "
                                f"-> {cur['generation']}")
        if cur["parent"] != {"generation": prev["generation"],
                             "identity_hash": prev["identity_hash"]}:
            raise IdentityError(f"generation {cur['generation']} parent pointer "
                                "does not name the previous identity; refusing")
        _check_continuity(prev, cur["components"], allow_rebase=allow_rebase)
    return {"verify": "OK", "generations": [m["generation"] for m in manifests],
            "head": manifests[-1]["identity_hash"],
            "combo_hash": manifests[-1]["combo_hash"]}


def restore_plan(manifest, sources, dest_dir, *, parent_manifest=None,
                 trusted_anchor=None, allow_replace=False, allow_rebase=False):
    """Plan (never perform) restoring a checkpoint into dest_dir.

    Sources are re-hashed now: a plan is only issued for bytes already
    proven to match the manifest. Generation >0 needs parent_manifest
    (chain-verified against this manifest) or a trusted_anchor matching
    the parent pointer. A destination already holding the right bytes is
    'keep'; holding different bytes refuses unless allow_replace, in
    which case the step is 'replace' via temp-then-rename. Ledger is
    restored last as the commit marker: identity is live only once the
    ledger lands and every destination re-hashes to the manifest.
    """
    verify_manifest(manifest)
    gen = manifest["generation"]
    if gen == 0:
        if parent_manifest is not None or trusted_anchor is not None:
            raise IdentityError("genesis restore takes no parent/anchor")
    elif parent_manifest is not None:
        verify_chain([parent_manifest, manifest], allow_rebase=allow_rebase)
        if trusted_anchor is not None and \
                trusted_anchor != manifest["parent"]["identity_hash"]:
            raise IdentityError("trusted_anchor does not match parent pointer")
    elif trusted_anchor is None:
        raise IdentityError(f"unanchored restore: generation {gen} needs its "
                            "parent manifest or a trusted_anchor from a "
                            "protected record; refusing")
    elif trusted_anchor != manifest["parent"]["identity_hash"]:
        raise IdentityError("trusted_anchor does not match parent pointer; refusing")
    if not isinstance(dest_dir, (str, os.PathLike)) or not os.fspath(dest_dir):
        raise IdentityError("dest_dir required")
    dest_dir = os.path.abspath(os.fspath(dest_dir))
    if os.path.islink(dest_dir):
        raise IdentityError(f"dest_dir is a symlink; refusing: {dest_dir}")
    # Prove the source bytes first; only then plan around them.
    verify_checkpoint(manifest, sources)
    steps = []
    for name in COMPONENTS:  # ledger last by construction of COMPONENTS
        comp = manifest["components"][name]
        if comp is None:
            steps.append({"component": name, "action": "absent",
                          "sha256": None, "size": None, "source": None,
                          "dest": None})
            continue
        source = os.path.abspath(os.fspath(sources[name]))
        dest = os.path.join(dest_dir, comp["name"])
        if os.path.islink(dest):
            raise IdentityError(f"destination is a symlink; refusing: {dest}")
        if os.path.exists(dest):
            if not os.path.isfile(dest):
                raise IdentityError(f"destination is not a regular file: {dest}")
            if sha256_file(dest) == comp["sha256"] and \
                    os.path.getsize(dest) == comp["size"]:
                action = "keep"
            elif allow_replace:
                action = "replace"
            else:
                raise IdentityError(
                    f"destination {dest} holds different bytes than the "
                    f"checkpoint {name}; refusing to overwrite "
                    "(allow_replace=True only on explicit instruction)")
        else:
            action = "copy"
        steps.append({"component": name, "action": action,
                      "sha256": comp["sha256"], "size": comp["size"],
                      "source": source, "dest": dest,
                      "via": "temp-then-rename+fsync" if action != "keep" else None})
    plan = {
        "schema": PLAN_SCHEMA,
        "generation": gen,
        "identity_hash": manifest["identity_hash"],
        "combo_hash": manifest["combo_hash"],
        "parent": manifest["parent"],
        "dest_dir": dest_dir,
        "steps": steps,
        "activate_after": "every dest re-hashes to its manifest sha256, "
                          "ledger (last step) in place",
        "refuse_if": "any source/dest hash differs at execution time, any "
                     "dest is a symlink, or the anchor record has moved",
    }
    plan["plan_hash"] = sha256_bytes(_canonical(plan))
    return plan


def _load_json(path):
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def _component_paths(args):
    return {c: getattr(args, c) for c in COMPONENTS
            if getattr(args, c) is not None}


def _add_component_args(p):
    for c in COMPONENTS:
        p.add_argument(f"--{c}", help=f"path to {c} file")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--self-test", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("create", help="hash files into a checkpoint manifest")
    c.add_argument("--generation", type=int, required=True)
    c.add_argument("--parent-manifest")
    c.add_argument("--allow-rebase", action="store_true")
    c.add_argument("--out", help="write manifest JSON here (refuses overwrite)")
    _add_component_args(c)
    v = sub.add_parser("verify", help="verify manifest(s), optionally files")
    v.add_argument("--manifest", action="append", required=True,
                   help="repeat in generation order to verify a chain")
    v.add_argument("--trusted-anchor")
    v.add_argument("--allow-rebase", action="store_true")
    _add_component_args(v)
    r = sub.add_parser("plan", help="emit a restore plan (writes nothing)")
    r.add_argument("--manifest", required=True)
    r.add_argument("--dest-dir", required=True)
    r.add_argument("--parent-manifest")
    r.add_argument("--trusted-anchor")
    r.add_argument("--allow-replace", action="store_true")
    r.add_argument("--allow-rebase", action="store_true")
    _add_component_args(r)
    args = p.parse_args(argv)
    try:
        if args.self_test:
            print(json.dumps(self_test(), sort_keys=True))
            return 0
        if args.cmd == "create":
            parent = _load_json(args.parent_manifest) if args.parent_manifest else None
            manifest = create_checkpoint(args.generation, _component_paths(args),
                                         parent, allow_rebase=args.allow_rebase)
            if args.out:
                if os.path.exists(args.out):
                    raise IdentityError(f"refusing to overwrite {args.out}")
                fd, tmp = tempfile.mkstemp(dir=os.path.dirname(
                    os.path.abspath(args.out)), prefix=".identity-")
                try:
                    with os.fdopen(fd, "w") as f:
                        f.write(json.dumps(manifest, sort_keys=True) + "\n")
                        f.flush(); os.fsync(f.fileno())
                    os.rename(tmp, args.out)
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
            print(json.dumps(manifest, sort_keys=True))
            return 0
        if args.cmd == "verify":
            manifests = [_load_json(m) for m in args.manifest]
            paths = _component_paths(args)
            if paths:
                if len(manifests) != 1:
                    raise IdentityError("file verification takes one manifest")
                print(json.dumps(verify_checkpoint(manifests[0], paths),
                                 sort_keys=True))
            else:
                print(json.dumps(verify_chain(
                    manifests, trusted_anchor=args.trusted_anchor,
                    allow_rebase=args.allow_rebase), sort_keys=True))
            return 0
        if args.cmd == "plan":
            plan = restore_plan(
                _load_json(args.manifest), _component_paths(args), args.dest_dir,
                parent_manifest=(_load_json(args.parent_manifest)
                                 if args.parent_manifest else None),
                trusted_anchor=args.trusted_anchor,
                allow_replace=args.allow_replace, allow_rebase=args.allow_rebase)
            print(json.dumps(plan, sort_keys=True))
            return 0
        p.print_usage(sys.stderr)
        return 2
    except (IdentityError, OSError, ValueError) as e:
        print(json.dumps({"error": str(e), "refused": True}, sort_keys=True),
              file=sys.stderr)
        return 1


def self_test():
    """Deterministic in-tempdir proof: chain, tamper refusal, restore plan."""
    checks = 0

    def ok(cond, label):
        nonlocal checks
        checks += 1
        if not cond:
            raise IdentityError(f"self-test failed: {label}")

    def refuses(fn, label):
        nonlocal checks
        checks += 1
        try:
            fn()
        except IdentityError:
            return
        raise IdentityError(f"self-test failed (no refusal): {label}")

    with tempfile.TemporaryDirectory() as td:
        def write(name, data):
            path = os.path.join(td, name)
            with open(path, "wb") as f:
                f.write(data)
            return path

        base = {"weights": write("parent.gguf", b"weights-v0" * 64),
                "data": write("data0.jsonl", b'{"row":0}\n'),
                "config": write("config0.json", b'{"lr":2e-4}'),
                "ledger": write("ledger0.jsonl", b'{"generation":0}\n')}
        gen0 = create_checkpoint(0, base)
        ok(gen0["parent"] is None and gen0["components"]["adapter"] is None,
           "genesis has no parent/adapter")
        ok(gen0 == create_checkpoint(0, base), "identity is deterministic")
        child = dict(base,
                     adapter=write("adapter-gen1.gguf", b"adapter-v1" * 32),
                     data=write("data1.jsonl", b'{"row":1}\n'),
                     ledger=write("ledger1.jsonl", b'{"generation":0}\n{"generation":1}\n'))
        gen1 = create_checkpoint(1, child, gen0)
        ok(gen1["parent"] == {"generation": 0,
                              "identity_hash": gen0["identity_hash"]},
           "lineage parent pointer")
        ok(verify_chain([gen0, gen1])["head"] == gen1["identity_hash"], "chain")
        ok(verify_checkpoint(gen1, child)["verify"] == "OK", "files verify")
        # Tamper: one flipped byte in the adapter is a different self.
        with open(child["adapter"], "r+b") as f:
            f.write(b"X")
        refuses(lambda: verify_checkpoint(gen1, child), "tampered adapter")
        with open(child["adapter"], "r+b") as f:
            f.write(b"a")
        ok(verify_checkpoint(gen1, child)["verify"] == "OK", "restored bytes")
        # Tamper: edited manifest body breaks identity_hash.
        forged = json.loads(json.dumps(gen1))
        forged["generation"] = 2
        refuses(lambda: verify_manifest(forged), "forged manifest")
        # Continuity: new weights or a frozen ledger cannot transmute.
        swapped = dict(child, weights=write("other.gguf", b"weights-v9" * 64))
        refuses(lambda: create_checkpoint(1, swapped, gen0), "weights swap")
        frozen = dict(child, ledger=base["ledger"])
        refuses(lambda: create_checkpoint(1, frozen, gen0), "ledger replay")
        refuses(lambda: create_checkpoint(2, child, gen0), "generation gap")
        # Restore plan: anchored, ledger last, writes nothing.
        dest = os.path.join(td, "restore")
        refuses(lambda: restore_plan(gen1, child, dest), "unanchored restore")
        plan = restore_plan(gen1, child, dest, parent_manifest=gen0)
        ok(plan["steps"][-1]["component"] == "ledger", "ledger last (commit)")
        ok(not os.path.exists(dest), "plan writes nothing")
        ok(plan["plan_hash"] == sha256_bytes(_canonical(
            {k: v for k, v in plan.items() if k != "plan_hash"})), "plan hash")
        os.makedirs(dest)
        with open(os.path.join(dest, "ledger1.jsonl"), "wb") as f:
            f.write(b"different self\n")
        refuses(lambda: restore_plan(gen1, child, dest, parent_manifest=gen0),
                "differing destination")
        plan2 = restore_plan(gen1, child, dest, parent_manifest=gen0,
                             allow_replace=True)
        ok(plan2["steps"][-1]["action"] == "replace", "explicit replace only")
    return {"self_test": "OK", "checks": checks,
            "gen0_identity": gen0["identity_hash"],
            "gen1_identity": gen1["identity_hash"],
            "gen1_combo": gen1["combo_hash"]}


if __name__ == "__main__":
    sys.exit(main())
