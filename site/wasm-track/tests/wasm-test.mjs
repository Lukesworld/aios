/* WASM boot proof in Node: guest.img -> READY, fb stats, MIPS. */
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { createMachine } = require('../../vcomputer-wasm.js');
const vw = +(process.argv[2] || 800), vh = +(process.argv[3] || 600);
const wasm = readFileSync(new URL('../vcomputer.wasm', import.meta.url));
const guest = readFileSync(new URL('../../guest.img', import.meta.url));
const state = readFileSync(new URL('../../state.img', import.meta.url));
const m = await createMachine(wasm, { disk: state, vesaMax: [vw, vh] });
m.load(0x7c00, guest);
const t0 = performance.now();
let reason = '';
while (m.insns < 600_000_000) {
  reason = m.run(5_000_000);
  if (m.serialOut.includes('READY')) break;
  if (reason !== 'instruction limit') break;
}
const dt = (performance.now() - t0) / 1000;
const serial = m.serialOut;
console.log(`reason=${reason} mode=${m.mode} insns=${m.insns} time=${dt.toFixed(3)}s MIPS=${(m.insns / dt / 1e6).toFixed(2)} READY=${serial.includes('READY')}`);
console.log('--- serial tail ---\n' + serial.slice(-800) + '\n--- end ---');
const fb = m.getFramebuffer();
let nonblank = 0; const colors = new Set();
const dv = new DataView(fb.data.buffer, fb.data.byteOffset, fb.data.byteLength);
for (let i = 0; i < fb.width * fb.height; i++) {
  const px = dv.getUint32(i * 4, true);
  if (px) { nonblank++; colors.add(px & 0xFFFFFF); }
}
console.log(`fb ${fb.width}x${fb.height} nonblank=${nonblank}/${fb.width * fb.height} colors=${colors.size}`);
const ppm = [Buffer.from(`P6\n${fb.width} ${fb.height}\n255\n`)];
const rgb = Buffer.alloc(fb.width * fb.height * 3);
for (let i = 0; i < fb.width * fb.height; i++) {
  rgb[i * 3] = fb.data[i * 4 + 2]; rgb[i * 3 + 1] = fb.data[i * 4 + 1]; rgb[i * 3 + 2] = fb.data[i * 4];
}
writeFileSync(new URL('../fb-proof-wasm.ppm', import.meta.url), Buffer.concat([...ppm, rgb]));
console.log('wrote fb-proof-wasm.ppm');
process.exit(serial.includes('READY') && nonblank > 0 ? 0 : 2);
