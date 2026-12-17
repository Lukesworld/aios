#!/usr/bin/env node
/* AIOS signed package manager — download packages, never execute them.
   Registry: packages/registry.json {publicKeyPem, packages:[{name,version,
   file,sha256,signature}]} signature = Ed25519 over "name@version:sha256".
   Install: verify signature + payload sha256 -> cache/installed/<name>@<ver>
   + current pointer; previous version kept for rollback. Unsigned/tampered
   = refused. Packages are data/assets only; there is no exec path. */
import { readFileSync, writeFileSync, existsSync, mkdirSync, copyFileSync, rmSync, readdirSync } from 'fs';
import { createHash, verify as cryptoVerify, createPublicKey } from 'crypto';
import { dirname, join, basename } from 'path';
import { fileURLToPath } from 'url';
const here = dirname(fileURLToPath(import.meta.url));
const regDir = process.env.AIOS_PKG_REGISTRY || join(here, 'packages');
const cacheDir = process.env.AIOS_PKG_CACHE || join(here, 'pkg-cache');
const sha256 = b => createHash('sha256').update(b).digest('hex');
function registry() {
  const r = JSON.parse(readFileSync(join(regDir, 'registry.json')));
  return r;
}
function find(r, name, version) {
  const c = r.packages.filter(p => p.name === name && (!version || p.version === version));
  return c.sort((a, b) => b.version.localeCompare(a.version, undefined, { numeric: true }))[0];
}
function verifyEntry(r, p) {
  const payload = readFileSync(join(regDir, basename(p.file)));
  const digest = sha256(payload);
  if (digest !== p.sha256) return { ok: false, why: 'sha256 mismatch', digest };
  const ok = cryptoVerify(null, Buffer.from(`${p.name}@${p.version}:${p.sha256}`),
    createPublicKey(r.publicKeyPem), Buffer.from(p.signature, 'base64'));
  return ok ? { ok: true, digest, payload } : { ok: false, why: 'bad Ed25519 signature' };
}
const statePath = join(cacheDir, 'installed.json');
const loadState = () => existsSync(statePath) ? JSON.parse(readFileSync(statePath)) : {};
const saveState = s => { mkdirSync(cacheDir, { recursive: true }); writeFileSync(statePath, JSON.stringify(s, null, 1)); };

export function pkg(cmd, name, version) {
  const r = registry();
  if (cmd === 'list') return r.packages.map(p => `${p.name}@${p.version} sha256:${p.sha256.slice(0, 12)}…`).join('\n');
  if (cmd === 'installed') {
    const s = loadState();
    return Object.entries(s).map(([n, v]) => `${n}@${v.current}` + (v.previous ? ` (rollback: ${v.previous})` : '')).join('\n') || 'none installed';
  }
  if (!name) throw new Error('package name required');
  if (cmd === 'verify') {
    const p = find(r, name, version); if (!p) throw new Error('not in registry: ' + name);
    const v = verifyEntry(r, p);
    return v.ok ? `VERIFIED ${p.name}@${p.version} sha256 ${v.digest}` : `REFUSED ${p.name}@${p.version}: ${v.why}`;
  }
  if (cmd === 'install' || cmd === 'update') {
    const p = find(r, name, version); if (!p) throw new Error('not in registry: ' + name);
    const v = verifyEntry(r, p);
    if (!v.ok) throw new Error(`REFUSED unsigned/tampered ${p.name}@${p.version}: ${v.why}`);
    const dest = join(cacheDir, `${p.name}@${p.version}`);
    mkdirSync(dest, { recursive: true });
    writeFileSync(join(dest, basename(p.file)), v.payload);
    const s = loadState(), prev = s[name] && s[name].current;
    s[name] = { current: p.version, previous: prev && prev !== p.version ? prev : (s[name] || {}).previous || null, sha256: v.digest };
    saveState(s);
    return `${cmd === 'update' ? 'UPDATED' : 'INSTALLED'} ${p.name}@${p.version} sha256 ${v.digest.slice(0, 16)}… (data only, not executed)`;
  }
  if (cmd === 'rollback') {
    const s = loadState(); if (!s[name] || !s[name].previous) throw new Error('no previous version for ' + name);
    const cur = s[name].current; s[name].current = s[name].previous; s[name].previous = cur; saveState(s);
    return `ROLLED BACK ${name} -> ${s[name].current} (was ${cur})`;
  }
  if (cmd === 'remove') {
    const s = loadState(); if (!s[name]) throw new Error('not installed: ' + name);
    for (const d of readdirSync(cacheDir)) if (d.startsWith(name + '@')) rmSync(join(cacheDir, d), { recursive: true, force: true });
    delete s[name]; saveState(s); return `REMOVED ${name}`;
  }
  throw new Error('unknown pkg command: ' + cmd + ' (list|installed|install|update|remove|verify|rollback)');
}
if (import.meta.url === `file://${process.argv[1]}`) {
  try { console.log(pkg(process.argv[2] || 'list', process.argv[3], process.argv[4])); }
  catch (e) { console.error('error:', e.message); process.exit(1); }
}
