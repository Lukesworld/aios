#!/usr/bin/env python3
"""One bounded AIOS CPU boot on an official Colab CLI runtime.

The CLI sends this file with ``colab exec -f``. It fetches a known published
VM build, verifies all inputs, boots twice, and writes a disk plus a receipt.
It does not start an HTTP server or keep the runtime alive.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

BASE = "https://newmanventures.io"
EXPECTED = {
    "guest.img": "509d7e7961b1f009598af1f81b6b39058ecbc7f788f2c8841d0b6afd07dad206",
    "state.img": "3b4210ec8c5dc3ca9986886dbdcdc10c6221de459b9f4cbbdb257db1a890a410",
    "vcomputer.wasm": "792296b0212fcb882ce97141cfddced17ef950f77eada73b424a60039acbd907",
}
OUT = Path("/content/aios-cpu-proof")

NODE = r"""
import fs from 'node:fs';
import crypto from 'node:crypto';
const dir = process.argv[2];
const wasm = fs.readFileSync(`${dir}/vcomputer.wasm`);
const guest = fs.readFileSync(`${dir}/guest.img`);
const seed = fs.readFileSync(`${dir}/state.img`);
const hash = b => crypto.createHash('sha256').update(b).digest('hex');
const decoder = new TextDecoder('latin1');

async function create(disk) {
  const {instance} = await WebAssembly.instantiate(wasm, {});
  const x = instance.exports;
  const memory = () => new Uint8Array(x.memory.buffer);
  x.vc_init(800, 600);
  if (disk.length > x.vc_disk_cap()) throw Error('state image exceeds disk capacity');
  memory().set(disk, x.vc_disk_ptr());
  x.vc_set_disk_len(disk.length);
  memory().set(guest, x.vc_ram_ptr() + 0x7c00);
  const serial = () => decoder.decode(memory().subarray(x.vc_serial_ptr(), x.vc_serial_ptr() + x.vc_serial_len()));
  const saved = () => Buffer.from(memory().slice(x.vc_disk_ptr(), x.vc_disk_ptr() + x.vc_disk_len()));
  return {x, memory, serial, saved};
}
function run(m, count) {
  const rc = m.x.vc_run(count);
  if (rc > 1) throw Error(`VM stopped unexpectedly (reason ${rc})`);
}
function nonzero(m) {
  const x = m.x, b = m.memory();
  const w = x.vc_fb_w(), h = x.vc_fb_h(), start = x.vc_fb_ptr();
  let n = 0;
  for (let i = start; i < start + w*h*4; i += 4)
    if (b[i] | b[i+1] | b[i+2]) n++;
  return n;
}
function ready(m) {
  for (let n = 0; n < 45; n++) {
    run(m, 20_000_000);
    if (m.serial().includes('READY') && nonzero(m) > 100_000) return;
  }
  throw Error('AIOS did not reach READY with a populated desktop in 900M instructions');
}
function command(m, line) {
  const start = m.serial().length;
  for (const b of Buffer.from(`${line}\r`, 'latin1')) m.x.vc_push_serial(b);
  for (let i = 0; i < 90; i++) {
    run(m, 20_000_000);
    const out = m.serial().slice(start);
    if (out.includes('\nOK') && out.lastIndexOf('AIOS>') > out.indexOf('\nOK')) return out;
  }
  throw Error(`guest command timed out: ${line}`);
}
const start = performance.now();
const m1 = await create(seed);
ready(m1);
const marker = `colab-${crypto.randomBytes(6).toString('hex')}`;
const written = command(m1, `write documents/colab-proof.txt ${marker}`);
if (!written.includes('OK')) throw Error('guest write failed');
const m2 = await create(m1.saved());
ready(m2);
const read = command(m2, 'cat documents/colab-proof.txt');
if (!read.includes(marker)) throw Error('saved state did not survive a fresh VM boot');
const state = m2.saved();
fs.writeFileSync(`${dir}/restored-state.img`, state);
const result = {
  ready: true, desktop_pixels: nonzero(m2), disk_roundtrip: true,
  disk_bytes: state.length, disk_sha256: hash(state),
  guest_instructions: m2.x.vc_insns_hi() * 4294967296 + (m2.x.vc_insns_lo() >>> 0),
  elapsed_ms: Math.round(performance.now() - start), node: process.version,
};
fs.writeFileSync(`${dir}/result.json`, JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result));
"""


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    if not shutil.which("node"):
        raise RuntimeError("Node.js is required on the Colab runtime for this CPU proof")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, expected in EXPECTED.items():
        path = OUT / name
        if not path.exists():
            with urllib.request.urlopen(BASE + "/" + name, timeout=90) as response:
                path.write_bytes(response.read())
        actual = digest(path)
        if actual != expected:
            raise RuntimeError(f"{name}: published bytes changed; expected {expected}, got {actual}. Review the new build before running it")
    node_file = OUT / "run.mjs"
    node_file.write_text(NODE, encoding="utf-8")
    subprocess.run(["node", str(node_file), str(OUT)], check=True, timeout=600)
    result = json.loads((OUT / "result.json").read_text())
    result["input_sha256"] = EXPECTED
    result["run_mode"] = "Colab CPU; two cold VM boots and disk recovery; no live stream"
    (OUT / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    print("AIOS CPU proof complete:", OUT / "receipt.json", OUT / "restored-state.img")


if __name__ == "__main__":
    if sys.argv[1:] == ["--emit-node"]:
        print(NODE)
    else:
        main()
