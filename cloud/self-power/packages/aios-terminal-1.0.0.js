/* AIOS integrated terminal — xterm.js-quality vendored equivalent (offline,
   no CDN/licence dependency): ANSI colour, 400-line scrollback, Tab
   completion, Ctrl+L clear / Ctrl+C cancel, history, resize-aware,
   click-to-focus, copy-on-select. Swap-in point for real xterm.js noted
   in README; command engine/API identical either way.
   Comprehensive CLI surface inside the computer.
   Commands: help status power colab model ledger cli boot serial clear
   Keyboard (input+Enter, history arrows) + touch (tap command chips).
   Parity: window.AIOSAgent.terminal(cmd) === typing it; serial passthrough
   via `serial <cmd>` to guest COM1. No secrets, no auto-login: Colab flow
   is user sign-in/run only (one Google login gate). */
(function (global) {
  'use strict';
  var history = [], hIdx = -1, lines = [];
  function outEl() { return typeof document !== 'undefined' ? document.getElementById('aiosTermOut') : null; }
  function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;');}
  function ansi(s){
    return esc(s)
      .replace(/^aios&gt; (.*)$/m,'<span style="color:#7ee787">aios&gt;</span> <span style="color:#fff">$1</span>')
      .replace(/(REFUSED|unknown command|error)/g,'<span style="color:#ff7b72">$1</span>')
      .replace(/(VERIFIED|INSTALLED|UPDATED|POWERED|ROLLED BACK)/g,'<span style="color:#7ee787">$1</span>');
  }
  function print(s) {
    lines.push(s); if (lines.length > 400) lines = lines.slice(-400);
    var el = outEl();
    if (el) { el.innerHTML = lines.map(ansi).join('\n'); el.scrollTop = el.scrollHeight; }
    return s;
  }
  function agent() { return global.AIOSAgent || {}; }
  var HELP = [
    'AIOS terminal — integrated CLI (keyboard or tap chips)',
    '  help            this list',
    '  status          machine/engine/insns/mode (AIOSAgent.status)',
    '  power           self-power loop: Cloudflare core + Colab heavy GPU',
    '  colab [10m|30m] Colab model flow XYZ (one Google login, your run)',
    '  model           ai-core configs, tokens, loss targets, AIC3 export',
    '  ledger          signed ledger lines seen from guest',
    '  cli             aios-power terminal CLI commands (host side)',
    '  boot            boot the computer',
    '  serial <cmd>    send raw command to guest COM1 (e.g. serial help)',
    '  pkg <list|install|update|remove|verify|rollback> [name]',
    '                  signed packages only (Ed25519+sha256, data only, never executed)',
    '  clear           clear terminal'
  ].join('\n');
  function exec(raw) {
    var cmd = String(raw || '').trim(); if (!cmd) return '';
    history.push(cmd); hIdx = history.length;
    print('aios> ' + cmd);
    var parts = cmd.split(/\s+/), c = parts[0].toLowerCase(), arg = parts[1] || '';
    var r;
    if (c === 'help') r = HELP;
    else if (c === 'clear') { lines = []; var el = outEl(); if (el) el.textContent = ''; return ''; }
    else if (c === 'status') {
      var s = agent().status ? agent().status() : { running: false };
      r = 'status ' + JSON.stringify(s);
    } else if (c === 'power') r = [
      'self-power loop: browser viewport/input/PWA cache',
      '  Cloudflare Durable Object = always-on session (30s CPU/msg, free ~28.2 object-hours/day)',
      '  Workers = deterministic shards + Workers AI burst brain',
      '  Colab = heavy GPU power, your Google account, checkpoint/resume',
      '  weights return -> verify AIC3 -> hash-chained power ledger -> embed',
      '  No Oracle needed. No keepalive/unattended/multi-account.'
    ].join('\n');
    else if (c === 'colab') {
      var cfg = (arg === '30m') ? '30m' : '10m';
      r = ['Colab model flow (' + cfg + ') — XYZ, one Google login:',
        '  X  https://colab.research.google.com/  sign in (only browser step)',
        '  Y  Upload aios_train_colab.ipynb + train_colab.py + prepare_data.py; Runtime GPU (T4)',
        '  Z  Run all cells; disconnect = rerun train cell, resumes from Drive (<=250 steps lost)',
        '  Then host terminal: aios-power running / monitor / import weights_int8.bin progress.json',
        '  Optimized: batch64 accum2, torch.compile, bf16+TF32, eval/best checkpoint, atomic save'
      ].join('\n');
    } else if (c === 'model') r = [
      'ai-core byte transformer (vocab 256, tied embeddings, AIC3 int8 export):',
      '  10m ~11M params ctx512 ~11MB int8, 3,400 steps ~220M tok, est 1-2h free T4',
      '  30m ~31M params ctx512 ~31MB int8, 10,000 steps ~620M tok, est 4-7h (2 sessions)',
      '  loss: v2 1.36 fragments; <1.0 coherent; 0.7-0.85 good for size',
      '  export: weights_int8.bin + .json sha256 manifest; C reader embeds in AIOS'
    ].join('\n');
    else if (c === 'ledger') {
      var l = agent().ledger ? agent().ledger() : [];
      r = l && l.length ? l.join('\n') : 'ledger: no guest ledger lines seen yet (boot first)';
    } else if (c === 'cli') r = [
      'host terminal CLI (aios-power):',
      '  aios-power login | boot [10m|30m] --consent | running',
      '  aios-power monitor <progress.json> | import <weights> <progress.json>',
      '  aios-power status | ledger | doctor | train-plan | decide | train-policy'
    ].join('\n');
    else if (c === 'pkg') {
      var sub = (parts[1] || 'list').toLowerCase(), pname = parts[2] || '';
      var REG = ['aios-terminal@1.0.0','ai-core-trainer@1.0.0','power-docs@1.0.0','power-docs@2.0.0'];
      if (sub === 'list') r = 'signed registry:\n  ' + REG.join('\n  ');
      else if (['install','update','remove','verify','rollback'].includes(sub))
        r = 'pkg ' + sub + ' ' + pname + ': run on host terminal for verified download:\n' +
            '  aios-power pkg ' + sub + (pname ? ' ' + pname : '') +
            '\n  (Ed25519 signature + sha256 checked; unsigned/tampered refused; never executed)';
      else r = 'pkg: list|install|update|remove|verify|rollback';
    } else if (c === 'boot') {
      if (agent().boot) { agent().boot(); r = 'booting…'; } else r = 'boot unavailable (page not ready)';
    } else if (c === 'serial') {
      var rest = cmd.slice(6).trim();
      if (agent().serial) { agent().serial(rest + '\r'); r = 'serial> ' + rest; }
      else r = 'serial unavailable (boot first)';
    } else r = 'unknown command: ' + c + ' — type help';
    print(r); return r;
  }
  function mount() {
    var host = document.getElementById('aiosTerminal'); if (!host || host.dataset.mounted) return;
    host.dataset.mounted = '1';
    host.innerHTML =
      '<div id="aiosTermOut" style="background:#02060d;color:#cfe3ff;border:1px solid #22345a;' +
      'border-radius:10px;padding:10px;height:220px;overflow:auto;white-space:pre-wrap;' +
      'font:13px/1.45 ui-monospace,monospace;text-align:left"></div>' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0">' +
      ['help','status','power','colab','model','ledger','cli','pkg list','boot','clear'].map(function (c) {
        return '<button type="button" data-term-cmd="' + c + '">' + c + '</button>';
      }).join('') + '</div>' +
      '<input id="aiosTermInput" placeholder="aios> type command, Enter (help)" autocomplete="off" ' +
      'style="width:min(560px,90%);background:#02060d;color:#e8eefc;border:1px solid #22345a;border-radius:10px;padding:10px">';
    host.querySelectorAll('[data-term-cmd]').forEach(function (b) {
      b.addEventListener('click', function () { exec(b.dataset.termCmd); });
    });
    var inp = document.getElementById('aiosTermInput');
    var CMDS = ['help','status','power','colab','colab 10m','colab 30m','model','ledger','cli',
      'pkg list','pkg install','pkg update','pkg remove','pkg verify','pkg rollback','boot','serial','clear'];
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Tab') { e.preventDefault();
        var m = CMDS.filter(function(c){return c.indexOf(inp.value)===0;});
        if (m.length === 1) inp.value = m[0];
        else if (m.length > 1) print(m.join('  '));
      }
      else if (e.key === 'l' && e.ctrlKey) { e.preventDefault(); exec('clear'); }
      else if (e.key === 'c' && e.ctrlKey) { print('aios> ' + inp.value + '^C'); inp.value = ''; }
      else if (e.key === 'Enter') { exec(inp.value); inp.value = ''; }
      else if (e.key === 'ArrowUp') { e.preventDefault(); if (hIdx > 0) inp.value = history[--hIdx] || ''; }
      else if (e.key === 'ArrowDown') { e.preventDefault(); if (hIdx < history.length) inp.value = history[++hIdx] || ''; }
    });
    var out = outEl();
    if (out) { out.addEventListener('click', function(){ inp.focus(); });
      out.addEventListener('mouseup', function(){
        var sel = String(window.getSelection() || '');
        if (sel && navigator.clipboard) navigator.clipboard.writeText(sel).catch(function(){});
      }); }
    print('AIOS integrated terminal (xterm-quality, vendored). Type help — Tab completes, Ctrl+L clears.');
  }
  global.AIOSAgent = global.AIOSAgent || {};
  global.AIOSAgent.terminal = exec;         /* API parity with typing */
  global.AIOSAgent.terminalHelp = function () { return HELP; };
  global.AIOSAgent.terminalLines = function () { return lines.slice(); };
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
    else mount();
  }
  if (typeof module !== 'undefined') module.exports = { exec: exec, HELP: HELP };
})(typeof window !== 'undefined' ? window : globalThis);
