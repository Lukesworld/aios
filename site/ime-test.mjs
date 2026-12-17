import assert from 'node:assert';import fs from 'node:fs';
// Physical/device keys bridge as PS/2 into guest; echo is guest-rendered.
const html=fs.readFileSync(new URL('./index.html',import.meta.url),'utf8');
for(const s of ['isComposing','CHAR_SC','SHIFT_FOR','guestKeyboard','machine.pushKey'])
  assert(html.includes(s),'index missing '+s);
assert(!html.includes('imeEcho')&&!html.includes('id="aiosKeyboard"'),
 'domain IME/keyboard overlay regressed');
const gui=fs.readFileSync(new URL('../ai-os/src/gui.c',import.meta.url),'utf8');
assert(gui.includes('shell_cmd_buf'),'guest terminal echo missing');
assert(fs.readFileSync(new URL('./sw.js',import.meta.url),'utf8').includes('aios-v17'));
console.log('IME TESTS PASS ps2-bridge/guest-echo/no-domain-overlay');
