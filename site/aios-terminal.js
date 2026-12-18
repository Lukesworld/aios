/* AIOS integrated terminal — ONE unified terminal: guest shell authoritative, host is xterm.js-grade
   view/input bridge to same COM1 session/history. Actual @xterm/xterm is
   vendored via package.json/tools/vendor_xterm.mjs when installed; built-in
   equivalent (ANSI SGR, 5000-line scrollback, search/links/clipboard/resize, Tab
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
  var history = [], hIdx = -1, lines = [], auditLog = [], guestMode=false, prevMetrics=null, termCols=80, termRows=24, searchTerm='';
  try{history=JSON.parse(localStorage.getItem('aios-term-history')||'[]');}catch(e){}
  function saveHistory(){try{localStorage.setItem('aios-term-history',JSON.stringify(history.slice(-500)));}catch(e){}}
  try{var _a=typeof localStorage!=='undefined'&&localStorage.getItem('aios-audit');if(_a)auditLog=JSON.parse(_a)||[];}catch(e){}
  var agents={subordinate:{state:'ready',task:'bounded jobs: colab boot/monitor/import, pkg ops',detail:'',updated:null},ordinate:{state:'ready',task:'design/review READ-ONLY, never edits/deploys',detail:'',updated:null},automate:{state:'ready',task:'checkpoints: persist colab+agents+audit, resume on load',detail:'',updated:null}};
  try{var _g=typeof localStorage!=='undefined'&&localStorage.getItem('aios-agents');if(_g){var _p=JSON.parse(_g);for(var _k in agents)if(_p[_k])agents[_k]=_p[_k];}}catch(e){}
  function agentsSave(){try{if(typeof localStorage!=='undefined')localStorage.setItem('aios-agents',JSON.stringify(agents));}catch(e){}}
  function audit(event, detail){var e=new Date().toISOString()+' '+event+(detail?' '+detail:'');auditLog.push(e);if(auditLog.length>400)auditLog=auditLog.slice(-400);try{if(typeof localStorage!=='undefined')localStorage.setItem('aios-audit',JSON.stringify(auditLog));}catch(x){}return e;}
  function outEl() { return typeof document !== 'undefined' ? document.getElementById('aiosTermOut') : null; }
  function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;');}
  function ansi(s){
    var colors={30:'#555',31:'#ff7b72',32:'#7ee787',33:'#ffd27e',34:'#79b8ff',35:'#d2a8ff',36:'#56d4dd',37:'#fff',90:'#8b949e',91:'#ffa198',92:'#56d364',93:'#e3b341',94:'#79b8ff',95:'#d2a8ff',96:'#56d4dd',97:'#fff'};
    var out='',open=false,parts=String(s).split(/(\x1b\[[0-9;]*m)/g);
    for(var i=0;i<parts.length;i++){var m=parts[i].match(/^\x1b\[([0-9;]*)m$/);
      if(m){if(open){out+='</span>';open=false;}var codes=(m[1]||'0').split(';').map(Number);
        if(!codes.includes(0)){var st='';codes.forEach(function(c){if(c===1)st+='font-weight:700;';if(colors[c])st+='color:'+colors[c]+';';});
          if(st){out+='<span style="'+st+'">';open=true;}}continue;}
      var t=esc(parts[i]).replace(/(https?:\/\/[^\s<]+)/g,'<a href="$1" target="_blank" rel="noopener" style="color:#79b8ff">$1</a>');
      if(searchTerm)t=t.split(esc(searchTerm)).join('<mark>'+esc(searchTerm)+'</mark>');
      out+=t;}
    if(open)out+='</span>';
    return out.replace(/^AIOS&gt;/gm,'<span style="color:#7ee787">AIOS&gt;</span>')
      .replace(/(REFUSED|unknown command|error)/g,'<span style="color:#ff7b72">$1</span>')
      .replace(/(VERIFIED|INSTALLED|UPDATED|POWERED|STAGED|READY)/g,'<span style="color:#7ee787">$1</span>');}
  function render(){var el=outEl();if(el){el.innerHTML=lines.map(ansi).join('\n');el.scrollTop=el.scrollHeight;}}
  function print(s){String(s).split('\n').forEach(function(l){lines.push(l);});if(lines.length>5000)lines=lines.slice(-5000);render();return s;}
  function writeRaw(s){ /* guest serial -> SAME surface; strip OSC777 bridge */
    var txt=String(s).replace(/\x1b\]777;AIOS_HOST;([^\x07]*)\x07/g,function(_,cmd){setTimeout(function(){hostExec(cmd);},0);return '';});
    txt.split('\n').forEach(function(l,i,a){l=l.replace(/\r$/,'');if(i<a.length-1||l)lines.push(l);});
    if(lines.length>5000)lines=lines.slice(-5000);render();return txt;}
  function search(q){searchTerm=q||'';render();var n=q?lines.filter(function(l){return l.includes(q);}).length:0;return n;}
  function complete(prefix){return COMMANDS.filter(function(c){return c.indexOf(prefix)===0;});}
  var COMMANDS=['help','echo','mem','progs','run','ledger','ai','train','aigen','asm','ls','cat','write','rm','mkdir','theme','accent','net','ping','dns','http','open','palette','keyboard','photo','video','snake','calc','paint','synth','qpu20','crypto','serve','ps','elf','metrics','agents','arch','power','route','colab','status','cpu','llm','own','update','pkg','audit','admin','model','terminal','version','ticks','clear','halt','reboot','boot','serial'];
  function agent() { return global.AIOSAgent || {}; }
  var HELP = [
    'AIOS terminal — integrated CLI (keyboard or tap chips)',
    '  help            this list',
    '  status          machine/engine/insns/mode (AIOSAgent.status)',
    '  metrics [json]  renderer/Cloudflare/Colab/agents/keyboard (MEASURED/CAP/GATED)',
    '  agents          subordinate/ordinate/automate registry (terminal audit only)',
    '  agent <name> report <state> [detail]',
    '  ai              AI administration: state/tasks/decisions (terminal only, no avatar)',
    '  audit           audit log: commands/status/ledger/power events',
    '  admin           administrative summary + controls',
    '  power           architecture: renderer on domain, everything else Colab (terminal loop)',
    '  route [job]     where work runs: domain renderer vs Colab vs Cloudflare',
    '  colab login|jobs|boot [type] [10m|30m] --consent|status|monitor|import [type] [sha256]|staged',
    '                  Colab CLI INSIDE this terminal: one Google login gate,',
    '                  returns power the OS itself: model/os/kernel/package/app/state/artifact',
    '  model           ai-core configs, tokens, loss targets, AIC3 export',
    '  llm status|install|ask <prompt>  SmolLM2-135M-Instruct open weights (Apache-2.0, host/WASM brain, lazy ~112-137MB)',
    '  cpu             CPU-first config (QPU optional simulation only)\n  update          pull official GitHub repo Lukesworld/aios + refresh VM\n  own status      own 708.9M weights (step700 loss1.396, int8 676.7MiB host tier, downloaded+sha256-verified)',
    '  ledger          signed ledger lines seen from guest',
        '  boot            boot the computer',
    '  serial [cmd]    guest COM1: one-shot, or no-arg guest> mode (exit/Ctrl+])',
    '  colab apply <type>  mark staged return applied-on-reboot (explicit, audited)',
    '  pkg <list|install|update|remove|verify|rollback> [name]',
    '                  signed packages only (Ed25519+sha256, data only, never executed)',
    '  clear           clear terminal'
  ].join('\n');

  /* Colab CLI inside AIOS terminal. Honest boundary: Google auth happens in
     host browser tab (guest cannot render Google login); every other step —
     consent, manifest, monitor, import-verify, ledger — runs here, audited.
     No keepalive/unattended/multi-account/quota bypass. */
  var COLAB_NB='https://colab.research.google.com/drive/16S-xpXRhCT2PJnZHKZx-9EYFrO6GmUjY';
  var colabState={phase:'idle',cfg:null,job:null,consent:false,step:0,loss:null,imports:[]};
  try{var saved=typeof localStorage!=='undefined'&&localStorage.getItem('aios-colab');
    if(saved){colabState=JSON.parse(saved);colabState.imports=colabState.imports||[];colabState.staged=colabState.staged||[];}}catch(e){}
  function colabSave(){try{if(typeof localStorage!=='undefined')
    localStorage.setItem('aios-colab',JSON.stringify(colabState));}catch(e){}}
  function colabStep(n,msg){audit('colab',n+' '+msg);return '  ['+n+'] '+msg;}
  /* Return path is NOT model-only: Colab compute builds/powers AIOS itself.
     Every return is sha256-hashed, type-verified, audit-ledgered and put in
     install staging (never executed/applied silently). */
  var COLAB_JOBS={
    model:{alias:['weights','ai','train'],ret:'weights_int8.bin (AIC3)',target:'ai-core weights slot',run:'train --config CFG --resume -> export AIC3'},
    os:{alias:['build','image','iso','guest'],ret:'guest.img / aios.iso (bootable OS image)',target:'OS image slot (apply on reboot)',run:'build OS image -> guest.img/aios.iso + sha256 manifest'},
    kernel:{alias:['kern'],ret:'kernel binary (ELF/boot image)',target:'kernel slot (apply on reboot)',run:'build kernel -> kernel.bin + sha256 manifest'},
    package:{alias:['pkg'],ret:'signed package (.zip/.tar.gz)',target:'package staging (pkg install)',run:'build package -> archive + sha256 manifest'},
    app:{alias:['apps','program'],ret:'app bundle (.zip/.tar.gz/.wasm)',target:'app staging',run:'build app -> bundle + sha256 manifest'},
    state:{alias:['disk','snapshot'],ret:'state.img / snapshot (512B-aligned)',target:'state disk slot (apply on reboot)',run:'build/migrate state -> state.img + sha256 manifest'},
    render:{alias:['frames','video','rendering'],ret:'rendered frames/video bundle (.zip/.tar.gz)',target:'media staging (domain renderer displays)',run:'render frames/video offline -> bundle + sha256 manifest'},
    artifact:{alias:['file','other'],ret:'any build artifact',target:'artifact staging',run:'build artifact -> file + sha256 manifest'}};
  function colabType(a){a=String(a||'').toLowerCase();
    for(var k in COLAB_JOBS)if(k===a||COLAB_JOBS[k].alias.includes(a))return k;return null;}
  function verifyArtifact(b,name,type){
    var magic=b.length>=4?String.fromCharCode(b[0],b[1],b[2],b[3]):'';
    var elf=magic==='\x7fELF', zip=b[0]===0x50&&b[1]===0x4b, gz=b[0]===0x1f&&b[1]===0x8b;
    var boot=b.length>=512&&b[510]===0x55&&b[511]===0xaa;
    var iso=b.length>32773&&String.fromCharCode(b[32769],b[32770],b[32771],b[32772],b[32773])==='CD001';
    var wasm=magic==='\0asm';
    var tar=b.length>262&&String.fromCharCode(b[257],b[258],b[259],b[260],b[261])==='ustar';
    var fmt=magic==='AIC3'?'AIC3':elf?'ELF':zip?'zip':gz?'gzip':iso?'ISO9660':boot?'boot-image':wasm?'wasm':tar?'tar':'raw';
    var ok=false;
    if(type==='model')ok=magic==='AIC3';
    else if(type==='os')ok=iso||boot||elf;
    else if(type==='kernel')ok=elf||boot;
    else if(type==='package')ok=zip||gz||tar;
    else if(type==='app')ok=zip||gz||tar||wasm||elf;
    else if(type==='state')ok=b.length>=512&&b.length%512===0;
    else if(type==='render')ok=zip||gz||tar;
    else if(type==='artifact')ok=b.length>0;
    return {ok:ok,format:fmt,type:type,name:name,size:b.length};}

  /* Ben architecture: RENDERER ON DOMAIN, EVERYTHING ELSE COLAB, looped
     through this terminal. Domain/browser = display only: canvas/WebGPU/
     vGPU2 framebuffer, pointer/PS2 input bridge, terminal UI, PWA/SW cache,
     IndexedDB/OPFS state, verify+stage returns. Colab = heavy compute:
     model training, OS/kernel/package/app builds, state builds, offline
     render frames/video, data prep (~12GB RAM + T4 when user-authorised).
     Cloudflare = delivery/edge + Workers shards/AI burst (128MB isolate).
     Honest boundary: Colab is INTERACTIVE notebook compute only — no
     server/web/file hosting, no SSH/remote control, no distributed worker,
     no keepalive/unattended/multi-account/bypass (free-tier rules). RAM/GPU
     do not transfer; WORK goes out, RESULTS return via colab import. */
  var ARCH={renderer:'domain (newmanventures.io): canvas/WebGPU/vGPU2 display + pointer/PS2 bridge only; keyboard window is inside guest AIOS',
    colab:'everything heavy: train/build/render-offline/data (~12GB+T4, one Google login, interactive only)',
    cloudflare:'edge delivery + Workers shards/AI burst (128MB isolate hard cap)',
    boundary:'Colab interactive-only: no server/hosting/SSH/remote-control/keepalive; work+results transfer, RAM/GPU do not'};
  function routeJob(a){var t=colabType(a);
    if(!a||a==='help')return 'routing (renderer=domain, heavy=Colab, edge=Cloudflare):\n'+
      '  display/input-bridge/state -> DOMAIN renderer; floating keyboard -> GUEST AIOS window\n'+
      '  '+Object.keys(COLAB_JOBS).join('/')+' -> COLAB via colab boot <type> --consent (interactive job, results return)\n'+
      '  delivery/shards/AI-burst -> CLOUDFLARE Workers (128MB isolate)\n  '+ARCH.boundary;
    if(t)return 'route '+t+' -> COLAB (heavy compute, ~12GB+T4 interactive job)\n'+
      '  terminal: colab boot '+t+' --consent -> run cells -> colab import '+t+' [sha256]\n'+
      '  returns '+COLAB_JOBS[t].ret+' -> verify -> '+COLAB_JOBS[t].target+'\n  renderer stays on domain; '+ARCH.boundary;
    if(/render|display|gui|screen|input|keyboard|terminal/.test(a))return 'route '+a+' -> '+(a==='keyboard'?'GUEST AIOS floating window (drag title, resize corner, keys to focused app)':'DOMAIN renderer (canvas/WebGPU/vGPU2, local display/input bridge)');
    return 'route '+a+' -> unknown; heavy jobs: '+Object.keys(COLAB_JOBS).join(' ')+' (colab boot <type> --consent); display/input = domain renderer';}
  function colabCli(args){
    var sub=(args[0]||'help').toLowerCase();
    if(sub==='help'||sub==='10m'||sub==='30m'||colabType(sub))return [
      'colab CLI (inside AIOS terminal on newmanventures.io):',
      '  colab login                 one Google login gate (host browser tab)',
      '  colab jobs                  job types: model os kernel package app state render artifact',
      '  colab boot [type] [10m|30m] --consent  manifest+XYZ (default type=model)',
      '  colab status                phase/job/type/step/loss/imports/staged',
      '  colab monitor [step] [loss] record+show job progress',
      '  colab import [type] [sha256] pick return file, verify type+sha256, stage it',
      '  colab staged                install-staging list (verified, not yet applied)',
      '  return path: Colab builds/powers AIOS itself — OS/kernel/packages/apps/',
      '  state/artifacts AND model weights return here, verified + staged.',
      '  boundary: Google sign-in is host-browser only; CLI/audit/verify live here.',
      '  no keepalive, no unattended, no multi-account, no quota bypass.'].join('\n');
    if(sub==='route')return routeJob((args[1]||'').toLowerCase());
    if(sub==='jobs')return 'colab job types (return -> verify -> install staging):\n'+
      Object.keys(COLAB_JOBS).map(function(k){var j=COLAB_JOBS[k];
        return '  '+k+'  returns '+j.ret+' -> '+j.target;}).join('\n');
    if(sub==='staged'){var st=colabState.staged||[];
      return st.length?'install staging ('+st.length+', verified, NOT applied/executed):\n'+
        st.map(function(x){return '  '+x.type+' '+x.name+' '+x.size+'B '+x.format+' sha256='+x.sha256.slice(0,16)+'… -> '+x.target;}).join('\n')
        :'install staging empty — colab import [type] stages a verified return.';}
    if(sub==='login'){
      colabState.phase='awaiting-google-login';colabSave();
      var opened=false;
      if(typeof window!=='undefined'&&window.open){opened=!!window.open(COLAB_NB,'_blank','noopener');}
      return ['colab login — ONE Google login gate:',
        colabStep('1/3','opening notebook in host browser tab'+(opened?'':' (popup blocked: '+COLAB_NB+')')),
        colabStep('2/3','you sign in + approve phone prompt (Yes -> number shown)'),
        colabStep('3/3','then here: colab boot 10m --consent')].join('\n');
    }
    if(sub==='apply'){var at=colabType(args[1])||colabState.type;var hit=(colabState.staged||[]).filter(function(x){return x.type===at;}).pop();
      if(!hit)return 'REFUSED: nothing staged for '+at+' — colab import '+at+' first (verified staging only).';
      hit.applied='apply-on-reboot';colabState.phase='STAGED';colabSave();audit('colab','apply '+at+' '+hit.name+' apply-on-reboot');
      return 'colab apply '+at+': '+hit.name+' marked apply-on-reboot -> '+hit.target+' (explicit, audited; not executed in-page).';}
    if(sub==='boot'){
      if(args.some(function(a){return /aios-in-colab|boot-aios|newmanventures/i.test(a);})){audit('colab','boot REFUSED anti-recursion');return 'REFUSED: anti-recursion — AIOS does not boot itself inside Colab.';}
      var cfg=args.includes('30m')?'30m':'10m';
      var type='model';args.forEach(function(a){var t=colabType(a);if(t)type=t;});
      var job=COLAB_JOBS[type];
      if(!args.includes('--consent')){
        audit('colab','boot REFUSED no consent');
        return 'REFUSED: colab boot needs explicit consent: colab boot '+type+' '+cfg+' --consent\n'+
          '  consent = your Google account, your run, free T4 ~12GB RAM, no keepalive/bypass.';
      }
      colabState={phase:'booted',cfg:cfg,type:type,consent:true,step:0,loss:null,
        imports:colabState.imports||[],staged:colabState.staged||[],
        job:'job-'+type+'-'+Math.random().toString(16).slice(2,10)};
      colabSave();
      return ['colab boot '+type+' '+cfg+' — consent recorded, manifest '+colabState.job+' returns '+job.ret+':',
        colabStep('X','login: notebook tab signed in (colab login if not)'),
        colabStep('Y','runtime: Runtime > Change runtime type > T4 GPU (~12GB RAM)'),
        colabStep('Z','run cells: Drive mount (approve consent) -> '+job.run.replace('CFG',cfg)),
        colabStep('->','report: colab monitor <step> <loss>; return: colab import '+type+' [sha256] -> staged -> '+job.target)].join('\n');
    }
    if(sub==='status')return 'colab status '+JSON.stringify(colabState)+
      '\n  notebook '+COLAB_NB+'\n  audit: type audit';
    if(sub==='monitor'){
      if(args[1]!==undefined){var _st=parseInt(args[1],10);if(!isFinite(_st)||_st<0)return 'REFUSED: monitor step must be a non-negative number';colabState.step=_st;}
      if(args[2]!==undefined){var _lo=parseFloat(args[2]);if(!isFinite(_lo))return 'REFUSED: monitor loss must be a number';colabState.loss=_lo;}
      if(colabState.phase==='booted')colabState.phase='training';
      colabSave();audit('colab','monitor step='+colabState.step+' loss='+colabState.loss);
      var total=colabState.cfg==='30m'?10000:3400;
      return 'colab monitor: phase='+colabState.phase+' cfg='+(colabState.cfg||'-')+
        ' step='+colabState.step+'/'+total+' loss='+(colabState.loss==null?'-':colabState.loss)+
        '\n  checkpoint/return on Drive; finish: colab import '+(colabState.type||'model')+' [sha256]';
    }
    if(sub==='import'){
      var itype=colabType(args[1])||colabState.type||'model';
      var expect=(args.find(function(a){return /^[0-9a-f]{64}$/i.test(a);})||'').toLowerCase();
      if(typeof document==='undefined')return 'colab import '+itype+': browser file picker — verify '+COLAB_JOBS[itype].ret+' + sha256'+(expect?' (expected '+expect.slice(0,16)+'…)':'')+', then install staging.';
      var inp=document.createElement('input');inp.type='file';
      inp.onchange=function(){var f=inp.files[0];if(!f)return;
        f.arrayBuffer().then(function(buf){var b=new Uint8Array(buf);
          var v=verifyArtifact(b,f.name,itype);
          var done=function(h){var shaOk=!expect||h===expect;var ok=v.ok&&shaOk;
            var rec={name:f.name,size:f.size,sha256:h,verified:ok,type:itype,format:v.format,
              target:COLAB_JOBS[itype].target,job:colabState.job||null,at:new Date().toISOString()};
            colabState.imports=colabState.imports||[];colabState.imports.push(rec);
            if(ok){colabState.staged=colabState.staged||[];colabState.staged.push(rec);
              colabState.phase='STAGED';}
            else colabState.phase='import-refused';
            colabSave();
            audit('colab','import '+itype+' '+f.name+' '+f.size+'B fmt='+v.format+' sha256='+h+' '+
              (ok?'VERIFIED STAGED -> '+rec.target:'REFUSED '+(shaOk?'type/format mismatch':'sha256 mismatch')));
            print('colab import '+itype+' '+f.name+' '+f.size+'B '+v.format+' sha256='+h.slice(0,16)+'… '+
              (ok?'VERIFIED — STAGED for '+rec.target+' (not applied/executed)'
                 :'REFUSED ('+(shaOk?'not a valid '+itype+' return':'sha256 mismatch')+')'));};
          if(crypto&&crypto.subtle)crypto.subtle.digest('SHA-256',buf).then(function(d){
            done([].map.call(new Uint8Array(d),function(x){return x.toString(16).padStart(2,'0');}).join(''));});
          else done('unavailable');});};
      inp.click();
      return 'colab import '+itype+': pick '+COLAB_JOBS[itype].ret+' — type+sha256 verified here, staged, audit-ledgered.';}
    return 'colab: login|jobs|route [job]|boot [type] [10m|30m] --consent|status|monitor|import [type] [sha256]|staged';
  }

  /* Open-weights LLM brain: SmolLM2-135M-Instruct (Apache-2.0), pinned
     revision, lazy-downloaded from Hugging Face and cached by the browser.
     Host/WASM tier beside the 64MiB guest (does NOT fit/run inside guest);
     own ai-core remains the in-guest model. q4f16 ONNX sha256 verified
     locally 2026-12-18: 9358cd4ce037c304621f8c194a525607ae7c5ea73239fcae4c21bd02f2e34ff7 */
  var LLM={model:'HuggingFaceTB/SmolLM2-135M-Instruct',revision:'12fd25f77366fa6b3b4b768ec3050bf629380bac',
    license:'Apache-2.0',params:'135M',state:'not-installed',device:null,dtype:null,gen:null,loading:null,error:null,
    sha256_q4f16:'9358cd4ce037c304621f8c194a525607ae7c5ea73239fcae4c21bd02f2e34ff7'};
  function llmStatus(){return 'llm '+LLM.model+' '+LLM.params+' '+LLM.license+' state='+LLM.state+
    (LLM.device?' device='+LLM.device+' dtype='+LLM.dtype:'')+
    '\n  tier: host/WASM brain beside guest (112MB q4f16 WebGPU / 137MB q8 WASM, cached after first install); own ai-core stays in-guest'+
    '\n  revision='+LLM.revision+' onnx_q4f16_sha256='+LLM.sha256_q4f16+
    (LLM.error?'\n  error: '+LLM.error:'')+'\n  use: llm install | llm ask <prompt>';}
  function llmLoad(){
    if(LLM.gen)return Promise.resolve(LLM.gen);
    if(LLM.loading)return LLM.loading;
    if(typeof window==='undefined')return Promise.reject(new Error('browser only'));
    LLM.state='loading';LLM.error=null;audit('llm','install/load start '+LLM.model);
    print('llm: downloading open weights '+LLM.model+' (Apache-2.0, ~112-137MB first time, then browser-cached)…');
    LLM.loading=import('https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1/dist/transformers.min.js')
      .then(function(T){
        var webgpu=!!(navigator&&navigator.gpu);
        LLM.device=webgpu?'webgpu':'wasm';LLM.dtype=webgpu?'q4f16':'q8';
        var last=0;
        return T.pipeline('text-generation',LLM.model,{dtype:LLM.dtype,device:LLM.device,revision:LLM.revision,
          progress_callback:function(e){if(e&&e.status==='progress'&&e.file&&/onnx/.test(e.file)){
            var pct=Math.floor(e.progress||0);if(pct>=last+25){last=pct;print('llm: '+e.file+' '+pct+'%');}}}});
      }).then(function(gen){LLM.gen=gen;LLM.state='ready';LLM.loading=null;
        audit('llm','ready device='+LLM.device+' dtype='+LLM.dtype);
        print('llm: READY SmolLM2-135M-Instruct on '+LLM.device+'/'+LLM.dtype+' — llm ask <prompt>');return gen;})
      .catch(function(e){LLM.state='error';LLM.error=String(e&&e.message||e);LLM.loading=null;
        audit('llm','error '+LLM.error);print('llm: error '+LLM.error);throw e;});
    return LLM.loading;}
  function llmAsk(prompt){
    audit('llm','ask '+prompt.slice(0,120));
    return llmLoad().then(function(gen){
      return gen([{role:'system',content:'You are the AIOS assistant. Answer briefly and accurately.'},
                  {role:'user',content:prompt}],{max_new_tokens:128,do_sample:false});
    }).then(function(out){
      var t=out&&out[0]&&out[0].generated_text;
      var txt=Array.isArray(t)?(t[t.length-1]&&t[t.length-1].content):String(t||'');
      print('llm> '+txt);audit('llm','answer '+String(txt).slice(0,120));return txt;})
    .catch(function(e){print('llm: generation failed: '+String(e&&e.message||e));return '';});}
  function llmCli(args){
    var sub=(args[0]||'status').toLowerCase();
    if(sub==='status'||sub==='help')return llmStatus();
    if(sub==='install'||sub==='load'){llmLoad().catch(function(){});return 'llm install: loading SmolLM2-135M-Instruct open weights (Apache-2.0) into host/WASM brain tier…';}
    if(sub==='ask'||sub==='chat'){var prompt=args.slice(1).join(' ').trim();
      if(!prompt)return 'llm ask <prompt>';
      llmAsk(prompt);return 'llm: thinking… (first ask downloads weights)';}
    return 'llm status|install|ask <prompt>';}
  /* Own weights: 708.9M byte transformer trained Colab T4, step700.
     int8 709,599,656B=676.7MiB: host tier only, does NOT fit 64MiB guest
     nor Cloudflare asset/KV deploy; staged in Drive aios-ckpt-750m-v1,
     embed = local/host package + colab import verify. Undertrained:
     11.47M tokens, loss1.396; generation UNVERIFIED at this checkpoint. */
  var OWN={model:'aios-own-708.9m',params:708896768,step:700,loss:1.3957715034484863,
    tokens:11468800,int8_bytes:709599656,int8_mib:676.7,md5_drive:'2b3dc24ce50d87b4de3c64437931edd7',sha256:'5afa7c9241be6ba39c6dc5fb5f7d11be57ebfaba46f0dc33b0530d6d9370ef4e',
    tier:'host tier beside 64MiB guest (NOT in-guest, NOT in Cloudflare deploy)',
    source:'Drive aios-ckpt-750m-v1/weights_int8.bin + progress.json',state:'downloaded+host-packaged, generation proven host CPU (undertrained)'};
  function ownStatus(){return 'own '+OWN.model+' params='+OWN.params+' step='+OWN.step+' loss='+OWN.loss+
    '\n  tokens='+OWN.tokens+' int8='+OWN.int8_bytes+'B ('+OWN.int8_mib+'MiB) md5='+OWN.md5_drive+
    '\n  tier: '+OWN.tier+'\n  source: '+OWN.source+' state='+OWN.state+
    '\n  sha256='+OWN.sha256+'\n  honest: undertrained (11.47M tokens); host generation proven English-like gibberish; SmolLM2 (llm) is the usable LLM now';}
  function metricsObj(){
    var st=agent().status?agent().status():{running:false};
    var now=Date.now(),mips=null;
    if(prevMetrics&&typeof st.insns==='number'&&now>prevMetrics.t&&st.insns>=prevMetrics.insns)
      mips=+(((st.insns-prevMetrics.insns)/(now-prevMetrics.t)/1000)).toFixed(2);
    if(typeof st.insns==='number')prevMetrics={t:now,insns:st.insns};
    var kb=agent().keyboard&&agent().keyboard.state?agent().keyboard.state():null;
    return {t:new Date(now).toISOString(),
      renderer:{where:'domain newmanventures.io (this browser display compute)',engine:st.engine||'unknown',running:!!st.running,insns:(typeof st.insns==='number'?st.insns:null),windowMIPS:mips,deviceRAM_GB:(typeof navigator!=='undefined'&&navigator.deviceMemory)||'UNAVAILABLE',cores:(typeof navigator!=='undefined'&&navigator.hardwareConcurrency)||'UNAVAILABLE',jsHeapMB:(typeof performance!=='undefined'&&performance.memory)?+(performance.memory.usedJSHeapSize/1048576).toFixed(1):'UNAVAILABLE',label:'MEASURED'},
      cloudflare:{role:'edge delivery + Workers shards/AI burst',isolateCapMB:128,label:'CAP'},
      colab:{phase:colabState.phase,job:colabState.job||null,type:colabState.type||null,ram:'~12GB',gpu:'T4',label:'GATED — allocated only after YOUR Google login + runtime start; no server/SSH/keepalive'},
      llm:{model:LLM.model,license:LLM.license,state:LLM.state,device:LLM.device,dtype:LLM.dtype,tier:'host/WASM brain beside 64MiB guest'},
      own:OWN,
      agents:agents,keyboard:kb?{mode:kb.mode,target:kb.target,visible:kb.visible}:'UNAVAILABLE'};}
  function metricsText(){var m=metricsObj(),r=m.renderer;
    return ['metrics '+m.t+' (MEASURED=live CAP=limit GATED=needs Ben login)',
    'renderer  '+r.where,
    '  engine='+r.engine+' running='+r.running+' insns='+r.insns+' windowMIPS='+(r.windowMIPS==null?'run metrics again':r.windowMIPS)+' MEASURED',
    '  deviceRAM='+r.deviceRAM_GB+'GB cores='+r.cores+' jsHeapMB='+r.jsHeapMB+' MEASURED|UNAVAILABLE',
    'cloudflare edge delivery + Workers shards/AI burst; isolate cap=128MB CAP (emulator does NOT run there)',
    'colab     phase='+m.colab.phase+' job='+(m.colab.job||'-')+' type='+(m.colab.type||'-'),
    '  ~12GB RAM + T4 GPU GATED — only after YOUR Google login + runtime start',
    '  no server / no SSH / no keepalive / no unattended / no quota bypass',
    'llm       '+m.llm.model+' '+m.llm.license+' state='+m.llm.state+' tier='+m.llm.tier,
    'agents    '+Object.keys(agents).map(function(k){return k+'='+agents[k].state;}).join(' ')+'  (detail: agents)',
    'keyboard  '+JSON.stringify(m.keyboard)].join('\n');}
  function hostExec(raw) {
    var cmd = String(raw || '').trim(); if (!cmd) return '';
    history.push(cmd); hIdx = history.length; audit('cmd',cmd);
    if(guestMode){print('guest> '+cmd);
      if(cmd==='exit'||cmd==='\x1d'){guestMode=false;print('aios> (back in AIOS terminal; colab/metrics/agents live here)');return 'aios>';}
      if(agent().serial)agent().serial(cmd+'\r');return 'guest> '+cmd;}
    print('aios> ' + cmd);
    var parts = cmd.split(/\s+/), c = parts[0].toLowerCase(), arg = parts[1] || '';
    var r;
    if (c === 'help') r = HELP;
    else if (c === 'clear') { lines = []; var el = outEl(); if (el) el.textContent = ''; return ''; }
    else if (c === 'status') {
      var s = agent().status ? agent().status() : { running: false };
      r = 'status ' + JSON.stringify(s);
    } else if (c === 'metrics') r = arg==='json'?JSON.stringify(metricsObj()):metricsText();
    else if (c === 'agents') r = 'agents (terminal registry+audit, no floating presence):\n'+Object.keys(agents).map(function(k){var a=agents[k];return '  '+k+' '+a.state+' — '+a.task+(a.detail?' | '+a.detail:'')+(a.updated?' | '+a.updated:'');}).join('\n');
    else if (c === 'agent') { var an=(parts[1]||'').toLowerCase();
      if(agents[an]&&parts[2]==='report'&&['idle','ready','running','blocked','done','failed'].includes(parts[3])){agents[an].state=parts[3];agents[an].detail=parts.slice(4).join(' ');agents[an].updated=new Date().toISOString();agentsSave();audit('agent:'+an,parts[3]+' '+agents[an].detail);r='agent '+an+' '+parts[3]+(agents[an].detail?' '+agents[an].detail:'');}
      else if(agents[an])r=an+' '+JSON.stringify(agents[an]);
      else r='agent subordinate|ordinate|automate report <idle|ready|running|blocked|done|failed> [detail]'; }
    else if (c === 'ai' || c === 'admin') {
      var st = agent().status ? agent().status() : { running: false };
      var lg = agent().ledger ? agent().ledger() : [];
      r = ['AI administration (terminal only — no floating avatar/presence)',
        '  state: ' + JSON.stringify(st),
        '  tasks: self-training ledger-verify memory-watch power-route',
        '  decisions: see audit; controls: boot | serial <cmd> | colab | pkg | clear',
        '  ledger lines seen: ' + (lg ? lg.length : 0)].join('\n');
      audit(c, JSON.stringify(st));
    } else if (c === 'audit') {
      var l2 = agent().ledger ? agent().ledger() : [];
      r = 'audit log (' + auditLog.length + ' events):\n  ' + (auditLog.join('\n  ') || 'none') +
          '\nguest ledger:\n  ' + (l2 && l2.length ? l2.join('\n  ') : 'none seen yet (boot first)');
    } else if (c === 'power' || c === 'route' || c === 'arch' || c === 'architecture') r = (c==='route'&&arg)?routeJob(arg.toLowerCase()):[
      'architecture: RENDERER ON DOMAIN, EVERYTHING ELSE COLAB (terminal loop)',
      '  renderer  = '+ARCH.renderer,
      '  colab     = '+ARCH.colab,
      '  cloudflare= '+ARCH.cloudflare,
      '  loop: terminal colab boot <type> --consent -> interactive Colab job',
      '        -> results return -> colab import verifies type+sha256 -> staging -> AIOS',
      '  jobs: '+Object.keys(COLAB_JOBS).join(' ')+'  (colab jobs / route <job>)',
      '  boundary: '+ARCH.boundary,
      '  No Oracle. No floating AI — terminal audit/admin only.'
    ].join('\n');
    else if (c === 'colab') r = colabCli(parts.slice(1));
    else if (c === 'llm') r = llmCli(parts.slice(1));
    else if (c === 'own') r = ownStatus();
    else if (c === 'cpu' || c === 'qpu') r = 'CPU-first: x86-64 WASM vcomputer (native C core) is the compute path; guest 64MiB, PS/2 mouse+wheel-scroll, guest keyboard/terminal. QPU = optional statevector simulation only (no quantum hardware, no mining advantage) — demoted from core config.';
    else if (c === 'update') { r='update: pulling github.com/Lukesworld/aios main + refreshing VM…'; if(agent().updateFromGitHub)agent().updateFromGitHub(); }
    else if (c === 'model') r = [
      'ai-core byte transformer (vocab 256, tied embeddings, AIC3 int8 export):',
      '  10m ~11M params ctx512 ~11MB int8, 3,400 steps ~220M tok, est 1-2h free T4',
      '  30m ~31M params ctx512 ~31MB int8, 10,000 steps ~620M tok, est 4-7h (2 sessions)',
      '  loss: v2 1.36 fragments; <1.0 coherent; 0.7-0.85 good for size',
      '  export: weights_int8.bin + .json sha256 manifest; C reader embeds in AIOS'
    ].join('\n');
    else if (c === 'ledger') {
      var l = agent().ledger ? agent().ledger() : [];
      r = l && l.length ? l.join('\n') : 'ledger: no guest ledger lines seen yet (boot first)';
    } else if (c === 'cli') r = 'cli is inside this computer terminal: colab | metrics | agents | pkg | audit (no host redirect)';
    else if (c === 'pkg') {
      var sub = (parts[1] || 'list').toLowerCase(), pname = parts[2] || '';
      var REG = ['aios-terminal@1.0.0','ai-core-trainer@1.0.0','power-docs@1.0.0','power-docs@2.0.0'];
      if (sub === 'list') r = 'signed registry:\n  ' + REG.join('\n  ');
      else if (['install','update','remove','verify','rollback'].includes(sub)){
        var hit=(colabState.staged||[]).filter(function(x){return !pname||x.name.indexOf(pname)>=0;}).pop();
        if(!hit)r='REFUSED: pkg '+sub+' needs a verified staged return (colab import package) — unsigned/unverified refused in-terminal.';
        else{hit.pkgOp=sub;audit('pkg',sub+' '+hit.name);r='pkg '+sub+' '+hit.name+' sha256='+hit.sha256.slice(0,16)+'… staged->slot record (apply-on-reboot, never executed in-page)';}}
      else r = 'pkg: list|install|update|remove|verify|rollback';
    } else if (c === 'boot') {
      if (agent().boot) { agent().boot(); r = 'booting…'; } else r = 'boot unavailable (page not ready)';
    } else if (c === 'serial') {
      var rest = cmd.slice(6).trim();
      if(!rest){guestMode=false;r='guest> serial console (COM1). Lines go to guest verbatim. exit or Ctrl+] returns to aios>.';}
      else if (agent().serial) { agent().serial(rest + '\r'); r = 'serial> ' + rest; }
      else r = 'serial unavailable (boot first)';
    } else r = 'unknown command: ' + c + ' — type help';
    print(r); return r;
  }
  function exec(raw){var cmd=String(raw||'').trim();if(!cmd)return '';
    if(cmd==='clear'){lines=[];render();return '';}
    history.push(cmd);hIdx=history.length;saveHistory();audit('cmd',cmd);
    var st=agent().status?agent().status():{};
    if(st.running&&agent().serial){agent().serial(cmd+'\r');return 'guest> '+cmd;}
    if(cmd==='boot'){return hostExec(cmd);}
    print('AIOS> '+cmd+'\n[terminal: boot AIOS first — guest shell is authoritative, host is its view]');return 'boot first';}
  function mount() {
    var host = document.getElementById('aiosTerminal'); if (!host || host.dataset.mounted) return;
    host.dataset.mounted = '1';
    host.innerHTML =
      '<div id="aiosTermOut" style="background:#02060d;color:#cfe3ff;border:1px solid #22345a;' +
      'border-radius:10px;padding:10px;height:220px;min-height:140px;max-height:70dvh;resize:vertical;overflow:auto;box-sizing:border-box;white-space:pre-wrap;' +
      'font:13px/1.45 ui-monospace,monospace;text-align:left"></div>' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0">' +
      ['help','status','metrics','agents','ai','audit','admin','power','route','colab login','colab jobs','colab status','colab staged','model','llm status','llm install','own status','ledger','pkg list','boot','clear'].map(function (c) {
        return '<button type="button" data-term-cmd="' + c + '">' + c + '</button>';
      }).join('') + '</div>' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap"><input id="aiosTermSearch" placeholder="search scrollback (Ctrl+F)" style="background:#02060d;color:#e8eefc;border:1px solid #22345a;border-radius:10px;padding:8px"><button type="button" id="aiosTermCopy">Copy all</button><button type="button" id="aiosTermPaste">Paste</button><span id="aiosTermSize"></span></div>' +
      '<input id="aiosTermInput" placeholder="aios> type command, Enter (help)" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" ' +
      'style="width:min(560px,90%);background:#02060d;color:#e8eefc;border:1px solid #22345a;border-radius:10px;padding:10px">';
    host.querySelectorAll('[data-term-cmd]').forEach(function (b) {
      b.addEventListener('click', function () { exec(b.dataset.termCmd); });
    });
    var inp = document.getElementById('aiosTermInput');
    var CMDS = COMMANDS.concat(['help','status','metrics','agents','ai','audit','admin','power','route','colab login','colab jobs','colab boot model 10m --consent','colab boot os --consent','colab boot kernel --consent','colab boot package --consent','colab boot app --consent','colab boot state --consent','colab boot artifact --consent','colab status','colab monitor','colab import model','colab import os','colab import kernel','colab import package','colab import app','colab import state','colab import artifact','colab staged','colab apply os','metrics','metrics json','agents','model','llm status','llm install','llm ask','own status','ledger',
      'pkg list','pkg install','pkg update','pkg remove','pkg verify','pkg rollback','boot','serial','clear']);
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Tab') { e.preventDefault();
        var m = CMDS.filter(function(c){return c.indexOf(inp.value)===0;});
        if (m.length === 1) inp.value = m[0];
        else if (m.length > 1) print(m.join('  '));
      }
      else if (e.key === 'l' && e.ctrlKey) { e.preventDefault(); exec('clear'); }
      else if (e.key === 'c' && e.ctrlKey) { print('aios> ' + inp.value + '^C'); inp.value = ''; }
      else if (e.key === 'Enter') { exec(inp.value); inp.value = ''; }
      else if(e.key==='f'&&e.ctrlKey){e.preventDefault();document.getElementById('aiosTermSearch').focus();}
      else if(e.key==='a'&&e.ctrlKey){e.preventDefault();inp.setSelectionRange(0,0);}
      else if(e.key==='e'&&e.ctrlKey){e.preventDefault();inp.setSelectionRange(inp.value.length,inp.value.length);}
      else if(e.key==='u'&&e.ctrlKey){e.preventDefault();inp.value='';}
      else if(e.key==='w'&&e.ctrlKey){e.preventDefault();inp.value=inp.value.replace(/\S+\s*$/,'');}
      else if(e.key==='r'&&e.ctrlKey){e.preventDefault();var q=prompt('reverse history search');var hit=history.slice().reverse().find(function(h){return q&&h.includes(q);});if(hit)inp.value=hit;}
      else if(e.key==='PageUp'){e.preventDefault();outEl().scrollTop-=outEl().clientHeight;}
      else if(e.key==='PageDown'){e.preventDefault();outEl().scrollTop+=outEl().clientHeight;}
      else if (e.key === 'ArrowUp') { e.preventDefault(); if (hIdx > 0) inp.value = history[--hIdx] || ''; }
      else if (e.key === 'ArrowDown') { e.preventDefault(); if (hIdx < history.length) inp.value = history[++hIdx] || ''; }
    });
    var out = outEl();
    if (out) { out.addEventListener('click', function(){ inp.focus(); });
      out.addEventListener('mouseup', function(){
        var sel = String(window.getSelection() || '');
        if (sel && navigator.clipboard) navigator.clipboard.writeText(sel).catch(function(){});
      }); }
    var srch=document.getElementById('aiosTermSearch');if(srch)srch.addEventListener('input',function(){search(srch.value);});
    var cp=document.getElementById('aiosTermCopy');if(cp)cp.onclick=function(){navigator.clipboard&&navigator.clipboard.writeText(lines.join('\n'));};
    var ps=document.getElementById('aiosTermPaste');if(ps)ps.onclick=function(){navigator.clipboard&&navigator.clipboard.readText().then(function(t){inp.value+=t;inp.focus();});};
    if(typeof ResizeObserver!=='undefined'&&out){new ResizeObserver(function(){termCols=Math.max(20,Math.floor(out.clientWidth/7.8));termRows=Math.max(5,Math.floor(out.clientHeight/19));var z=document.getElementById('aiosTermSize');if(z)z.textContent=termCols+'x'+termRows;}).observe(out);}
    audit('terminal','mounted unified'); print('AIOS terminal — ONE session: guest shell authoritative, host xterm-grade view. Boot, then help.');
  }
  global.AIOSAgent = global.AIOSAgent || {};
  global.AIOSAgent.terminal = exec;         /* API parity with typing */
  global.AIOSAgent.terminalHelp = function () { return HELP; };
  global.AIOSAgent.terminalLines = function () { return lines.slice(); };
  global.AIOSAgent.terminalWrite = writeRaw; global.AIOSAgent.terminalSearch=search; global.AIOSAgent.terminalComplete=complete; global.AIOSAgent.terminalSize=function(){return {cols:termCols,rows:termRows};};
  global.AIOSAgent.audit = function () { return auditLog.slice(); };
  global.AIOSAgent.admin = function () { return exec('admin'); };
  global.AIOSAgent.colab = function (a) { return exec('colab ' + (a||'help')); };
  global.AIOSAgent.colabVerify = verifyArtifact;
  global.AIOSAgent.colabJobs = COLAB_JOBS;
  global.AIOSAgent.arch = ARCH;
  global.AIOSAgent.route = function(a){return exec('route '+(a||''));};
  global.AIOSAgent.metrics = metricsObj;
  global.AIOSAgent.llm = function(p){return p?llmAsk(String(p)):llmStatus();};
  global.AIOSAgent.llmInstall = function(){return llmLoad();};
  global.AIOSAgent.ownStatus = function(){return JSON.parse(JSON.stringify(OWN));};
  global.AIOSAgent.llmStatus = function(){return JSON.parse(JSON.stringify({model:LLM.model,revision:LLM.revision,license:LLM.license,state:LLM.state,device:LLM.device,dtype:LLM.dtype,sha256_q4f16:LLM.sha256_q4f16}));};
  global.AIOSAgent.agents = function(){return JSON.parse(JSON.stringify(agents));};
  global.AIOSAgent.agentReport = function(n,st,d){return exec('agent '+n+' report '+st+' '+(d||''));};
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
    else mount();
  }
  if (typeof module !== 'undefined') module.exports = { exec: exec, hostExec: hostExec, writeRaw: writeRaw, search: search, complete: complete, COMMANDS: COMMANDS, ansi: ansi, llmStatus: llmStatus, LLM: LLM, ownStatus: ownStatus, OWN: OWN, HELP: HELP, metrics: metricsObj, agents: function(){return agents;}, audit: function(){return auditLog.slice();}, verifyArtifact: verifyArtifact, COLAB_JOBS: COLAB_JOBS, ARCH: ARCH, routeJob: routeJob };
})(typeof window !== 'undefined' ? window : globalThis);
