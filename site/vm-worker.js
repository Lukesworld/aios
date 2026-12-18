/* AIOS VM Web Worker (opt-in): emulator off UI thread.
 * Protocol: postMessage {type:'init',wasm,guest,disk} (ArrayBuffers, transferred)
 *  -> {type:'ready'}; {type:'run',budget} -> {type:'frame',fb,w,h,serial,insns}
 *     (fb ArrayBuffer transferred); {type:'key',sc}|{type:'serial',data}|{type:'mouse',bytes}
 *     queue input; {type:'disk'} -> {type:'disk',disk} transferred copy.
 * Default page path remains main-thread until phone/browser proof; see REPRODUCE.md. */
'use strict';
importScripts('vcomputer-wasm.js');
let machine = null;
self.onmessage = async (e) => {
  const d = e.data || {};
  try {
    if (d.type === 'init') {
      machine = await self.AIOSWasm.createMachine(d.wasm, { disk: new Uint8Array(d.disk || []), vesaMax: [800, 600] });
      machine.load(0x7c00, new Uint8Array(d.guest));
      self.postMessage({ type: 'ready' });
    } else if (!machine) { self.postMessage({ type: 'error', error: 'not initialised' }); }
    else if (d.type === 'run') {
      machine.run(d.budget || 2000000);
      const f = machine.getFramebuffer();
      const fb = f.data.slice().buffer;
      self.postMessage({ type: 'frame', fb, w: f.width, h: f.height, serial: machine.serialOut, insns: machine.insns }, [fb]);
    } else if (d.type === 'key') machine.pushKey(d.sc);
    else if (d.type === 'serial') machine.pushSerial(d.data);
    else if (d.type === 'mouse') machine.pushMouse(d.bytes);
    else if (d.type === 'disk') { const disk = machine.disk.buffer; self.postMessage({ type: 'disk', disk }, [disk]); }
  } catch (err) { self.postMessage({ type: 'error', error: String(err && err.message || err) }); }
};
