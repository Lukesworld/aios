import assert from 'node:assert';import fs from 'node:fs';
const html=fs.readFileSync(new URL('./index.html',import.meta.url),'utf8');
const gui=fs.readFileSync(new URL('../ai-os/src/gui.c',import.meta.url),'utf8');
const kernel=fs.readFileSync(new URL('../ai-os/src/kernel.c',import.meta.url),'utf8');
// Guest window is the keyboard; domain has no DOM keyboard/IME overlay.
for(const s of ['draw_guest_keyboard','kb_click','gui_keyboard_move','gui_keyboard_resize',
                'Keyboard  ->  ','drag title','kb_inject','kbd_buf[kbd_head'])
  assert(gui.includes(s),'guest gui missing '+s);
for(const s of ['keyboard [show|hide|toggle|status|move x y|resize w h]','gui_keyboard_toggle'])
  assert(kernel.includes(s),'kernel missing '+s);
assert(!html.includes('id="aiosKeyboard"'),'domain keyboard section regressed');
assert(!html.includes('imeEcho'),'domain IME overlay regressed');
assert(!html.includes('/aios-keyboard.js'),'domain keyboard script regressed');
for(const s of ['Guest keyboard','guestKeyboard','CHAR_SC','keyboard:guestKeyboard','machine.pushKey'])
  assert(html.includes(s),'domain bridge missing '+s);
const stub=fs.readFileSync(new URL('./aios-keyboard.js',import.meta.url),'utf8');
assert(stub.includes('Retired domain overlay')&&stub.includes('guest-floating'));
assert(fs.readFileSync(new URL('./sw.js',import.meta.url),'utf8').includes('aios-v17'));
console.log('KEYBOARD TESTS PASS guest-window/drag/resize/focus-queue/domain-bridge-only');
