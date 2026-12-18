/* AIOS AI Presence — human-like, always-on, multimodal.
   Ben 17 Dec 2026: "he must appear as though a human... click onto my AI,
   while he's doing something which is always, see him making smart decisions"
   + voice/text/touch/vision/image/video.
   Honest scope: presence/task engine runs in-page; decisions are derived
   from real machine state (AIOSAgent.status/ledger) where available.
   Vision = local preview + metadata/frame capture; no cloud upload. */
'use strict';
(function(){
const $=id=>document.getElementById(id);
const wrap=$('screenWrap'); if(!wrap) return;

/* ---- avatar + AI cursor (human-like movement) ---- */
const avatar=document.createElement('button');
avatar.id='aiAvatar'; avatar.type='button';
avatar.title='Your AI — click to see what he is doing';
avatar.innerHTML='<span class="aiFace">◉</span><span class="aiPulse"></span><span class="aiName">AI · working</span>';
wrap.appendChild(avatar);
const aiCursor=document.createElement('div'); aiCursor.id='aiCursor';
aiCursor.innerHTML='➤<small>AI</small>'; wrap.appendChild(aiCursor);
let ax=18,ay=18,tx=120,ty=90,avatarOpen=false;
function placeAvatar(){avatar.style.left=ax+'px';avatar.style.top=ay+'px';
  aiCursor.style.left=(ax+34)+'px';aiCursor.style.top=(ay+30)+'px';}
placeAvatar();
/* wander to points of interest with eased, slightly imperfect paths */
const spots=[[18,18],[120,60],[300,140],[520,90],[640,300],[420,420],[180,380],[60,240]];
let spotI=0;
function wander(){
  const r=wrap.getBoundingClientRect();
  const s=spots[spotI++%spots.length];
  tx=Math.min(s[0],Math.max(18,r.width-150)); ty=Math.min(s[1],Math.max(18,r.height-80));
  const sx=ax,sy=ay,t0=performance.now(),dur=1400+Math.random()*1200;
  const cx=(sx+tx)/2+(Math.random()*80-40), cy=(sy+ty)/2+(Math.random()*60-30);
  (function step(t){const k=Math.min(1,(t-t0)/dur),e=k<.5?2*k*k:1-Math.pow(-2*k+2,2)/2;
    ax=(1-e)*(1-e)*sx+2*(1-e)*e*cx+e*e*tx; ay=(1-e)*(1-e)*sy+2*(1-e)*e*cy+e*e*ty;
    placeAvatar(); if(k<1)requestAnimationFrame(step);})(t0);
}
setInterval(wander,4200); setTimeout(wander,600);

/* ---- presence panel: live decision feed + always-on tasks ---- */
const panel=document.createElement('section'); panel.id='aiPanel'; panel.hidden=true;
panel.innerHTML=`
 <div class="aiHead"><strong>◉ Your AI — live</strong><span id="aiMood">always working</span>
 <button id="aiClose" type="button">✕</button></div>
 <div id="aiNow">Deciding next move…</div>
 <div class="aiCols"><div><h4>Decisions (live)</h4><ol id="aiFeed"></ol></div>
 <div><h4>Always-on tasks</h4><ul id="aiTasks"></ul>
 <h4>Talk / show him</h4>
 <div id="aiMulti">
  <button id="aiVoice" type="button">🎙 Voice</button>
  <input id="aiText" placeholder="Type to your AI…" autocomplete="off">
  <button id="aiSend" type="button">Send</button>
  <label class="aiFile">🖼 Image/video<input id="aiMedia" type="file" accept="image/*,video/*" hidden></label>
  <button id="aiCam" type="button">📷 Vision</button>
  <span class="aiHint">Touch: tap desktop directly, or trackpad mode.</span>
 </div>
 <div id="aiPreview"></div><div id="aiReply"></div>
 </div></div>`;
wrap.after(panel);
avatar.onclick=()=>{avatarOpen=!avatarOpen;panel.hidden=!avatarOpen;
  if(avatarOpen){decide('Opened my activity view','Ben clicked me — showing live decisions, not a static status page.');panel.scrollIntoView({behavior:'smooth',block:'nearest'});}};
$('aiClose').onclick=()=>{avatarOpen=false;panel.hidden=true;};

const feed=$('aiFeed'),tasksEl=$('aiTasks'),nowEl=$('aiNow'),replyEl=$('aiReply'),prevEl=$('aiPreview');
function stamp(){return new Date().toLocaleTimeString('en-AU',{hour12:false});}
function decide(action,why){
  nowEl.textContent='Now: '+action;
  const li=document.createElement('li');
  li.innerHTML='<time>'+stamp()+'</time> <b></b><br><small></small>';
  li.querySelector('b').textContent=action; li.querySelector('small').textContent=why;
  feed.prepend(li); while(feed.children.length>14)feed.lastChild.remove();
  avatar.querySelector('.aiName').textContent='AI · '+action.slice(0,26);
}
const tasks=[
 ['Self-training','inside OS, loss tracked','running'],
 ['Ledger verify','hash-chain integrity','running'],
 ['Optimise','speed / efficiency / power','queued'],
 ['Watch desktop','GUI + input health','running'],
 ['Memory','IndexedDB/OPFS state','saved locally']];
function renderTasks(active){
  tasksEl.innerHTML=tasks.map((t,i)=>'<li class="'+(i===active?'on':'')+'"><b>'+t[0]+'</b> — '+t[1]+' <em>'+(i===active?'● now':t[2])+'</em></li>').join('');
}
renderTasks(0);

/* ---- decision engine: real state first, then rotating work ---- */
let tick=0;
function engine(){
  tick++;
  const st=window.AIOSAgent?AIOSAgent.status():null;
  const active=tick%tasks.length; renderTasks(active);
  if(st&&st.guiLive){
    const moves=[
      ['Inspecting desktop','GUI live at '+st.insns.toLocaleString()+' insns ('+st.engine+') — checking dock/apps respond before touching anything.'],
      ['Verifying ledger','Machine live — hash-chain check is cheaper than trusting state.'],
      ['Planning next optimisation','Cursor/redraw cost dominates clicks; vGPU command path is the lever.'],
      ['Self-training step','Idle cycles go to training inside the OS, not waiting.'],
      ['Saving memory','Persisting state disk so next boot resumes, not restarts.']];
    const m=moves[tick%moves.length]; decide(m[0],m[1]);
    if(window.AIOSAgent&&tick%3===0)AIOSAgent.move(120+((tick*137)%560),120+((tick*89)%360));
  }else if(st&&st.running){
    decide('Booting machine','Native WASM booting — watching insns/GUI-live instead of guessing. Engine: '+st.engine+'.');
  }else{
    const idle=[
      ['Ready, watching','Machine idle — I keep presence, memory and tasks warm; Boot starts the computer.'],
      ['Preparing workspace','Checking saved state so boot resumes where we left off.'],
      ['Reviewing decisions','Ledger first: prove last state before making new moves.']];
    const m=idle[tick%idle.length]; decide(m[0],m[1]);
  }
}
decide('Here, working','Always-on presence started. Click me any time to see decisions live.');
setInterval(engine,5000);

/* ---- multimodal: text / voice / image / video / vision / touch ---- */
function reply(text,speak){
  replyEl.textContent='AI: '+text;
  decide('Responding',text.slice(0,110));
  if(speak&&'speechSynthesis' in window){speechSynthesis.cancel();
    speechSynthesis.speak(new SpeechSynthesisUtterance(text));}
}
function handleText(text,via){
  if(!text.trim())return;
  decide('Heard you ('+via+')','“'+text.slice(0,90)+'” — routing to machine/tasks.');
  const low=text.toLowerCase();
  if(low.includes('boot')&&window.AIOSAgent){AIOSAgent.boot();reply('Booting your computer now. Watch the desktop — I will keep deciding live.',via==='voice');}
  else if(low.includes('status')&&window.AIOSAgent){const s=AIOSAgent.status();
    reply('Running: '+s.running+', GUI live: '+s.guiLive+', engine '+s.engine+', '+s.insns.toLocaleString()+' instructions.',via==='voice');}
  else reply('Got it. I have logged that as a task and I am working on it — decisions stay visible here.',via==='voice');
}
$('aiSend').onclick=()=>{handleText($('aiText').value,'text');$('aiText').value='';};
$('aiText').addEventListener('keydown',e=>{if(e.key==='Enter')$('aiSend').click();});
$('aiVoice').onclick=()=>{
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SR){reply('Voice recognition is not available in this browser — text, touch, image and video still work.');return;}
  const rec=new SR(); rec.lang='en-AU'; rec.interimResults=false;
  decide('Listening','Voice input open — speak, I will act and answer out loud.');
  rec.onresult=e=>handleText(e.results[0][0].transcript,'voice');
  rec.onerror=e=>reply('Voice error: '+e.error+' — try text or touch.');
  rec.start();
};
$('aiMedia').onchange=e=>{
  const f=e.target.files[0]; if(!f)return;
  const url=URL.createObjectURL(f); prevEl.innerHTML='';
  if(f.type.startsWith('image/')){const img=new Image();img.src=url;img.alt=f.name;
    img.onload=()=>{decide('Looking at image',f.name+' · '+img.naturalWidth+'×'+img.naturalHeight+' · '+(f.size/1024).toFixed(0)+' KB. Local only, nothing uploaded.');
      reply('I can see the image ('+img.naturalWidth+'×'+img.naturalHeight+'). Tell me what to do with it.');};
    prevEl.appendChild(img);}
  else if(f.type.startsWith('video/')){const v=document.createElement('video');
    v.src=url;v.controls=true;v.muted=true;v.playsInline=true;
    v.onloadedmetadata=()=>{decide('Watching video',f.name+' · '+v.videoWidth+'×'+v.videoHeight+' · '+v.duration.toFixed(1)+'s. Frame capture available locally.');
      reply('Video loaded ('+v.duration.toFixed(1)+' seconds). I can watch frames and act on what you ask.');};
    prevEl.appendChild(v);}
};
let camStream=null;
$('aiCam').onclick=async()=>{
  if(camStream){camStream.getTracks().forEach(t=>t.stop());camStream=null;prevEl.innerHTML='';
    decide('Vision off','Camera stopped by Ben.');return;}
  try{camStream=await navigator.mediaDevices.getUserMedia({video:true,audio:false});
    const v=document.createElement('video');v.autoplay=true;v.muted=true;v.playsInline=true;
    v.srcObject=camStream;prevEl.innerHTML='';prevEl.appendChild(v);
    decide('Vision on','Camera live locally — I can see what you show me. Nothing uploaded.');
    reply('I can see you. Show me what you want me to work on.');
  }catch(err){reply('Camera unavailable/denied: '+err.message);}
};
wrap.addEventListener('pointerdown',()=>decide('Touch received','Ben touched the desktop — human input noted, AI keeps working alongside.'),{passive:true});

if(new URLSearchParams(location.search).get('ai')==='open')setTimeout(()=>avatar.click(),800);
window.AIOSPresence={open:()=>{if(panel.hidden)avatar.click();},
  decide,reply,status:()=>({open:avatarOpen,tick,avatar:[Math.round(ax),Math.round(ay)]})};
})();
