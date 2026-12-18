/* AIOS pre-booted snapshot v1 — capture guest at READY, restore instantly.
 * Container: "AIOSSNP1" | u32le headerLen | header JSON | sections
 * Sections (sparse 4KiB pages, only non-zero): ram, fb (cropped to mode), disk.
 * Each section: u32le pageCount, then per page u32le pageIndex + 4096 bytes.
 * Ship the container gzip/brotli-compressed; browser: DecompressionStream('gzip').
 * Works browser + Node. No deps. */
'use strict';
(function (global) {
const PAGE = 4096, MAGIC = 'AIOSSNP1';
const SCALARS = ['ramLen','rip','rflags','mode','ticks','insns','_lastTick','pitReload',
 'pitCount','pciAddr','halted','stopReason','powerOff','vesaMode','rtcReg','port92',
 'fbAddr','fbBpp','ps2Cfg','_exLo','_exHi','_exFlag','_r','_k','_v','_ripRel',
 '_mulLo','_mulHi','_mulHiLo','_mulHiHi','trace'];
const TYPED = {reg:'Float64Array',_regLo:'Uint32Array',_regHi:'Uint32Array',
 _sv:'Uint8Array',xmm:'Uint8Array',seg:'Int32Array',segBase:'Float64Array',cr:'Float64Array'};
const MAPS = ['msr','usbRegs','audioRegs','apicRegs','ioapicRegs'];
const QUEUES = ['serialIn','kbd','mouse','mouseData','nicRx'];

function sparsePages(u8, len) {
  const pages = [];
  for (let p = 0; p * PAGE < len; p++) {
    const start = p * PAGE, end = Math.min(start + PAGE, len);
    let nz = false;
    for (let i = start; i < end; i++) if (u8[i]) { nz = true; break; }
    if (nz) pages.push(p);
  }
  return pages;
}
function sectionSize(pages) { return 4 + pages.length * (4 + PAGE); }
function writeSection(out, off, u8, pages) {
  const dv = new DataView(out.buffer, out.byteOffset);
  dv.setUint32(off, pages.length, true); off += 4;
  for (const p of pages) {
    dv.setUint32(off, p, true); off += 4;
    out.set(u8.subarray(p * PAGE, Math.min((p + 1) * PAGE, u8.length)), off);
    off += PAGE;
  }
  return off;
}
function readSection(buf, off, target) {
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const n = dv.getUint32(off, true); off += 4;
  target.fill(0);
  for (let i = 0; i < n; i++) {
    const p = dv.getUint32(off, true); off += 4;
    const len = Math.min(PAGE, target.length - p * PAGE);
    if (len > 0) target.set(buf.subarray(off, off + len), p * PAGE);
    off += PAGE;
  }
  return off;
}

function capture(m, extra) {
  const fb = m.getFramebuffer();
  const fbLen = fb.pitch * fb.height;
  const ramPages = sparsePages(m.ram, m.ram.length);
  const fbPages = sparsePages(m.fb, fbLen);
  const diskPages = sparsePages(m.disk, m.disk.length);
  const header = { version: 1, capturedAt: new Date().toISOString(),
    fb: { width: fb.width, height: fb.height, pitch: fb.pitch, bpp: fb.bpp },
    ramBytes: m.ram.length, fbBytes: fbLen, diskBytes: m.disk.length,
    pages: { ram: ramPages.length, fb: fbPages.length, disk: diskPages.length },
    scalars: {}, typed: {}, maps: {}, queues: {}, extra: extra || {} };
  for (const k of SCALARS) header.scalars[k] = m[k];
  for (const k of Object.keys(TYPED)) header.typed[k] = Array.from(m[k]);
  for (const k of MAPS) header.maps[k] = Array.from(m[k].entries());
  for (const k of QUEUES) header.queues[k] = { a: m[k].a.slice(m[k].h), h: 0 };
  header.gdtr = m.gdtr; header.idtr = m.idtr; header.vesaMax = m.vesaMax;
  header.picMask = m.picMask; header.serial = m._serial;
  header.comOutTail = [null, m.comOut[1], m.comOut[2], m.comOut[3]];
  header.comIn = m.comIn.map(q => ({ a: q.a.slice(q.h), h: 0 }));
  header.ps2Cmd = m.ps2Cmd; header.lptOut = m.lptOut; header.nicTx = m.nicTx;
  header.ata = { sec: m.ata.sec, lba: m.ata.lba, cmd: m.ata.cmd, pos: m.ata.pos,
    status: m.ata.status, err: m.ata.err, buf: Array.from(m.ata.buf) };
  header.nic = { regs: Array.from(m.nic.regs.entries()), rx_head: m.nic.rx_head,
    tx_head: m.nic.tx_head, tcp: Array.from(m.nic.tcp.entries()),
    frames_tx: m.nic.frames_tx, frames_rx: m.nic.frames_rx };
  const headerBytes = new TextEncoder().encode(JSON.stringify(header));
  const total = 8 + 4 + headerBytes.length + sectionSize(ramPages) +
    sectionSize(fbPages) + sectionSize(diskPages);
  const out = new Uint8Array(total);
  out.set(new TextEncoder().encode(MAGIC), 0);
  new DataView(out.buffer).setUint32(8, headerBytes.length, true);
  out.set(headerBytes, 12);
  let off = 12 + headerBytes.length;
  off = writeSection(out, off, m.ram, ramPages);
  off = writeSection(out, off, m.fb, fbPages);
  off = writeSection(out, off, m.disk, diskPages);
  return { bytes: out, header };
}

function restore(buf, Machine) {
  if (new TextDecoder().decode(buf.subarray(0, 8)) !== MAGIC)
    throw new Error('bad snapshot magic');
  const hLen = new DataView(buf.buffer, buf.byteOffset, buf.byteLength)
    .getUint32(8, true);
  const header = JSON.parse(new TextDecoder().decode(buf.subarray(12, 12 + hLen)));
  let off = 12 + hLen;
  const disk = new Uint8Array(header.diskBytes);
  // Sections are ram, fb, disk — need offsets: walk page counts.
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const ramOff = off; off += 4 + dv.getUint32(off, true) * (4 + PAGE);
  const fbOff = off; off += 4 + dv.getUint32(off, true) * (4 + PAGE);
  readSection(buf, off, disk);
  const m = new Machine({ disk, vesaMax: header.vesaMax });
  readSection(buf, ramOff, m.ram);
  readSection(buf, fbOff, m.fb);
  for (const k of SCALARS) if (k in header.scalars) m[k] = header.scalars[k];
  for (const k of Object.keys(TYPED))
    m[k] = new global[TYPED[k]](header.typed[k]);
  m._xmmDV = new DataView(m.xmm.buffer);
  for (const k of MAPS) m[k] = new Map(header.maps[k]);
  for (const k of QUEUES) m[k] = header.queues[k];
  m.gdtr = header.gdtr; m.idtr = header.idtr; m.picMask = header.picMask;
  m._serial = header.serial;
  m.comOut = [m._serial, header.comOutTail[1], header.comOutTail[2], header.comOutTail[3]];
  m.comIn = header.comIn; m.ps2Cmd = header.ps2Cmd;
  m.lptOut = header.lptOut; m.nicTx = header.nicTx;
  m.ata = Object.assign({}, header.ata, { buf: new Uint8Array(header.ata.buf) });
  m.nic.regs = new Map(header.nic.regs);
  m.nic.rx_head = header.nic.rx_head; m.nic.tx_head = header.nic.tx_head;
  m.nic.tcp = new Map(header.nic.tcp);
  m.nic.frames_tx = header.nic.frames_tx; m.nic.frames_rx = header.nic.frames_rx;
  m.halted = false; m.stopReason = null;
  return { machine: m, header };
}

const api = { capture, restore, MAGIC, PAGE };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
global.AIOSSnapshot = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
