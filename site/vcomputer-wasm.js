/* AIOS VComputer WASM loader — native C core (vcomputer.c -> wasm32),
 * same surface as vcomputer.js Machine so index.html can swap engines.
 *   const m = await AIOSWasm.createMachine('/vcomputer.wasm',
 *     {disk: stateBytes, vesaMax:[800,600]});
 *   m.load(0x7c00, guestBytes); m.run(2000000);
 *   m.serialOut, m.insns, m.mode, m.getFramebuffer(),
 *   m.pushSerial("help\r"), m.pushKey(scancode), m.disk (persist)
 */
'use strict';
(function (global) {
async function createMachine(wasmSource, opts) {
  opts = opts || {};
  let instance;
  if (typeof wasmSource === 'string' && WebAssembly.instantiateStreaming) {
    try { // streaming compile; needs application/wasm MIME
      ({ instance } = await WebAssembly.instantiateStreaming(fetch(wasmSource), {}));
    } catch (e) { instance = null; } // fall through to buffered path
  }
  if (!instance) {
    let bytes = wasmSource;
    if (typeof wasmSource === 'string') {
      const r = await fetch(wasmSource);
      if (!r.ok) throw new Error('vcomputer.wasm HTTP ' + r.status);
      bytes = await r.arrayBuffer();
    }
    ({ instance } = await WebAssembly.instantiate(bytes, {}));
  }
  const ex = instance.exports;
  const mem = () => new Uint8Array(ex.memory.buffer);
  const [vw, vh] = opts.vesaMax || [1280, 1024];
  ex.vc_init(vw, vh);
  if (opts.disk && opts.disk.length) {
    mem().set(opts.disk.subarray(0, ex.vc_disk_cap()), ex.vc_disk_ptr());
    ex.vc_set_disk_len(Math.min(opts.disk.length, ex.vc_disk_cap()));
  }
  const setRtc = () => { const now = new Date(); /* RTC is UTC; guest adds AWST */
    ex.vc_set_rtc(now.getUTCSeconds(), now.getUTCMinutes(), now.getUTCHours(),
      now.getUTCDate(), now.getUTCMonth() + 1, now.getUTCFullYear()); };
  setRtc();
  const dec = new TextDecoder('latin1');
  const machine = {
    exports: ex,
    load(addr, data) { mem().set(data, ex.vc_ram_ptr() + addr); },
    run(budget) {
      setRtc(); /* keep guest clock live, not frozen at boot */
      const r = ex.vc_run(budget === undefined ? 20000000 : budget);
      return r === 1 ? 'instruction limit' : 'stop ' + r;
    },
    get serialOut() {
      return dec.decode(mem().subarray(ex.vc_serial_ptr(),
        ex.vc_serial_ptr() + ex.vc_serial_len()));
    },
    get insns() { return (ex.vc_insns_hi() >>> 0) * 4294967296 + (ex.vc_insns_lo() >>> 0); },
    get mode() { return ex.vc_mode(); },
    get disk() {
      return mem().slice(ex.vc_disk_ptr(),
        ex.vc_disk_ptr() + ex.vc_disk_len());
    },
    getFramebuffer() {
      const w = ex.vc_fb_w(), h = ex.vc_fb_h();
      return { data: mem().subarray(ex.vc_fb_ptr(), ex.vc_fb_ptr() + w * h * 4),
               width: w, height: h, pitch: w * 4, bpp: 32 };
    },
    pushSerial(data) {
      if (typeof data === 'string')
        for (let i = 0; i < data.length; i++) ex.vc_push_serial(data.charCodeAt(i) & 255);
      else for (let i = 0; i < data.length; i++) ex.vc_push_serial(data[i] & 255);
    },
    pushKey(sc) { ex.vc_push_key(sc & 255); },
    pushMouse(bytes) { for (let i = 0; i < bytes.length; i++) ex.vc_push_mouse(bytes[i] & 255); },
  };
  if (opts.serialIn) machine.pushSerial(opts.serialIn);
  return machine;
}
const api = { createMachine };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
global.AIOSWasm = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
