/* AIOS VComputer v1 — JavaScript port of vcomputer.py + e1000.py + devices.py.
 * x86 16/32/64 emulator subset with virtual devices, built to host AIOS.
 * Runs in browser AND Node: no Node-only APIs in core.
 *   const m = new Machine({disk: Uint8Array, vesaMax: [1280,1024]});
 *   m.load(0x7c00, bootImg); m.run(2000000); // budget for THIS call
 *   m.serialOut (string), m.insns, m.getFramebuffer(), m.pushSerial("help\n"),
 *   m.pushKey(scancode), m.pushMouse([b0,b1,b2]), m.disk (persist this)
 * Registers are JS Numbers backed by exact lo/hi 32-bit shadow pairs, so
 * 64-bit constants/arithmetic (e.g. magic-division multipliers) stay exact;
 * 64-bit mul/div/imul use BigInt on the exact operands. Address arithmetic
 * in ModRM decoding uses the Number value (guest pointers are low). NAT/port-forward
 * from e1000.py are NOT ported (no sockets in browser); the self-serving
 * virtual LAN (DHCP/ARP/ICMP/DNS/HTTP) is fully ported.
 */
'use strict';
(function (global) {
const RAX=0,RCX=1,RDX=2,RBX=3,RSP=4,RBP=5,RSI=6,RDI=7;
const CF=1,PF=4,AF=16,ZF=64,SF=128,TF=256,IF=512,DF=1024,OF=2048;
const PARITY=new Uint8Array(256);
for(let i=0;i<256;i++){let c=0,x=i;while(x){c^=x&1;x>>=1;}PARITY[i]=c^1;}
const FB_ADDR=0xFD000000, FB_W=1280, FB_H=1024, FB_PITCH=FB_W*4;
const MODES={0x11b:[1280,1024],0x118:[1024,768],0x115:[800,600],0x13:[320,200]};
const E1000_BAR=0xFEBC0000;
const PCI_DEVICES={0:[0x8086,0x1237,0x0600,0],1:[0x1234,0x1111,0x0300,0xFD000000],
 2:[0x8086,0x7020,0x0C03,0xC001],3:[0x8086,0x100E,0x0200,0xFEBC0000],
 4:[0x8086,0x2415,0x0401,0xC101],5:[0x8086,0x7000,0x0601,0],6:[0x8086,0x7010,0x0101,0]};
const COM_PORTS={0x3F8:0,0x2F8:1,0x3E8:2,0x2E8:3};
const SEG_ES=0,SEG_CS=1,SEG_SS=2,SEG_DS=3,SEG_FS=4,SEG_GS=5;
const M32=4294967296, M64=18446744073709551616;
class Stop extends Error{constructor(reason){super(reason);this.reason=reason;}}
function q(){return{a:[],h:0};}
function qpush(qu,v){qu.a.push(v);}
function qpop(qu){return qu.h<qu.a.length?qu.a[qu.h++]:0;}
function qlen(qu){return qu.a.length-qu.h;}
function lo32(v){return (v>=0&&v<M32)?v:((v%M32)+M32)%M32;}
function hi32(v){return (v>=0&&v<M32)?0:((Math.floor(v/M32)%M32)+M32)%M32;}
function join64(lo,hi){return hi===0?lo:hi<2147483648?hi*M32+lo:(hi-M32)*M32+lo;}
function norm64(v){if(v<9223372036854775808&&v>=-9223372036854775808)return v;
 v%=M64;if(v>=9223372036854775808)v-=M64;else if(v<-9223372036854775808)v+=M64;return v;}
const SZ_MASK=[0,255,65535,0,4294967295],SZ_SIGN=[0,128,32768,0,2147483648];
const SSE_SET=new Set([0x10,0x11,0x28,0x29,0x6F,0x7F,0xEF,0x57,0x2A,0x2C,0x2D,0x58,0x59,0x5C,0x5E,0x5F,0xC6,0xFE,0x6E,0x7E,0xD6,0x12,0x13,0x16,0x17,0x51,0x54,0x55,0x56,0x5A,0x2E,0x2F,0x14,0x15,0xDB,0xDF,0xE7,0xF7,0x6C,0x6D,0x60,0x61,0x62,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6A,0x6B,0x70,0x71,0x72,0x73,0x74,0x75,0x76,0xD1,0xD2,0xD3,0xD4,0xD5,0xD7,0xD8,0xD9,0xDA,0xDC,0xDD,0xDE,0xE0,0xE1,0xE2,0xE3,0xE4,0xE5,0xE8,0xE9,0xEA,0xEB,0xEC,0xED,0xEE,0xF1,0xF2,0xF3,0xF4,0xF5,0xF6,0xF8,0xF9,0xFA,0xFB,0xFC,0xFD,0x50]);
const LANE_SZ={0x74:1,0x75:2,0x76:4,0xD8:1,0xD9:2,0xDA:1,0xDC:1,0xDD:2,0xDE:1,0xE8:1,0xE9:2,0xEA:1,0xEB:4,0xEC:1,0xED:2,0xEE:1,0xF8:1,0xF9:2,0xFA:1,0xFB:4,0xFC:1,0xFD:2,0xFE:4,0xD4:8,0xF4:2,0xE4:2,0xE5:2,0xF5:2};
function wrap(v,mod){return mod>=M64?norm64(v):((v%mod)+mod)%mod;}
const RM16=[[RBX,RSI],[RBX,RDI],[RBP,RSI],[RBP,RDI],[RSI,-1],[RDI,-1],[RBP,-1],[RBX,-1]];

/* ---------------- e1000 NIC + self-serving virtual LAN ---------------- */
const MAC=[0x52,0x54,0x00,0x12,0x34,0x56], SRV_MAC=[0x52,0x54,0x00,0x12,0x34,0x02];
const GUEST_IP=[10,0,2,15],GW_IP=[10,0,2,2],DNS_IP=[10,0,2,3],HTTP_IP=[10,0,2,100];
function csum(d){let s=0;for(let i=0;i+1<d.length;i+=2)s+=(d[i]<<8)|d[i+1];
 if(d.length%2)s+=d[d.length-1]<<8;while(s>>16)s=(s&0xFFFF)+(s>>16);return(~s)&0xFFFF;}
function be16(d,o){return(d[o]<<8)|d[o+1];}
function be32(d,o){return d[o]*16777216+(d[o+1]<<16)+(d[o+2]<<8)+d[o+3];}
class E1000{
 constructor(machine){this.m=machine;this.regs=new Map();this.rx_head=0;this.tx_head=0;
  this.tcp=new Map();this.frames_tx=0;this.frames_rx=0;this.log=[];this.nat_log=[];}
 read(off,n){let v;
  if(off===0x08)v=0x80080783;
  else if(off===0x5400)v=MAC[0]|(MAC[1]<<8)|(MAC[2]<<16)|(MAC[3]<<24);
  else if(off===0x5404)v=(MAC[4]|(MAC[5]<<8)|(1<<31))>>>0;
  else if(off===0x2810)v=this.rx_head;
  else if(off===0x3810)v=this.tx_head;
  else v=this.regs.get(off&~3)||0;
  return Math.floor((v>>>0)/Math.pow(2,8*(off&3)))%(Math.pow(2,8*n));}
 write(off,val,n){off&=~3;
  if(off===0x00&&(val&(1<<26))){this.regs.clear();return;}
  this.regs.set(off,val>>>0);
  if(off===0x3818)this._tx_kick(val>>>0);}
 _ring(base){return (this.regs.get(base)||0)+(this.regs.get(base+4)||0)*M32;}
 _tx_kick(tail){const base=this._ring(0x3800),length=this.regs.get(0x3808)||0;
  const ndesc=Math.max(1,Math.floor(length/16));let guard=0;
  while(this.tx_head!==tail%ndesc&&guard++<100000){
   const addr=this.m.rd(base+this.tx_head*16,8);
   const flen=this.m.rd(base+this.tx_head*16+8,2);
   const frame=this.m.physReadBytes(addr,flen);
   this.m.wr(base+this.tx_head*16+12,1,1);
   this.tx_head=(this.tx_head+1)%ndesc;this.frames_tx++;this._lan(frame);}}
 deliver(frame){const base=this._ring(0x2800),length=this.regs.get(0x2808)||0;
  if(!base||!length)return;const ndesc=Math.floor(length/16);
  const idx=this.rx_head%ndesc;
  const addr=this.m.rd(base+idx*16,8);if(!addr)return;
  let f=frame;if(f.length<60){f=new Uint8Array(60);f.set(frame);}
  this.m.physWriteBytes(addr,f);
  this.m.wr(base+idx*16+8,f.length,2);
  this.m.wr(base+idx*16+12,0x03,1);
  this.rx_head=(idx+1)%ndesc;this.frames_rx++;}
 _eth(dst,src,typ,payload){const f=new Uint8Array(14+payload.length);
  f.set(dst,0);f.set(src,6);f[12]=typ>>8;f[13]=typ&255;f.set(payload,14);this.deliver(f);}
 _ip(src,dst,proto,payload,dstMac){const hdr=new Uint8Array(20);
  hdr[0]=0x45;const tot=20+payload.length;hdr[2]=tot>>8;hdr[3]=tot&255;
  hdr[4]=0x42;hdr[5]=0x42;hdr[6]=0x40;hdr[8]=64;hdr[9]=proto;
  hdr.set(src,12);hdr.set(dst,16);const c=csum(hdr);hdr[10]=c>>8;hdr[11]=c&255;
  const p=new Uint8Array(20+payload.length);p.set(hdr);p.set(payload,20);
  this._eth(dstMac||MAC,SRV_MAC,0x0800,p);}
 _udp(src,dst,sport,dport,data,dstMac){const seg=new Uint8Array(8+data.length);
  seg[0]=sport>>8;seg[1]=sport&255;seg[2]=dport>>8;seg[3]=dport&255;
  const l=8+data.length;seg[4]=l>>8;seg[5]=l&255;seg.set(data,8);
  const pseudo=new Uint8Array(12+seg.length);pseudo.set(src,0);pseudo.set(dst,4);
  pseudo[9]=17;pseudo[10]=l>>8;pseudo[11]=l&255;pseudo.set(seg,12);
  const c=csum(pseudo);seg[6]=c>>8;seg[7]=c&255;
  this._ip(src,dst,17,seg,dstMac);}
 _lan(frame){if(frame.length<14)return;
  const dst=frame.subarray(0,6),src=frame.subarray(6,12),typ=be16(frame,12);
  const p=frame.subarray(14);
  if(typ===0x0806&&p.length>=28){const oper=be16(p,6),spa=p.subarray(14,18),tpa=p.subarray(24,28);
   if(oper===1){const r=new Uint8Array(28);
    r[1]=1;r[2]=0x08;r[4]=6;r[5]=4;r[7]=2;r.set(SRV_MAC,8);r.set(tpa,14);
    r.set(src,18);r.set(spa,24);this._eth(src,SRV_MAC,0x0806,r);this.log.push('arp');}
   return;}
  if(typ!==0x0800||p.length<20)return;
  const ihl=(p[0]&0xF)*4,proto=p[9],sip=p.subarray(12,16),dip=p.subarray(16,20);
  const body=p.subarray(ihl,be16(p,2));
  if(proto===1&&body.length>=8&&body[0]===8){
   const reply=new Uint8Array(body);reply[0]=0;reply[2]=0;reply[3]=0;
   const c=csum(reply);reply[2]=c>>8;reply[3]=c&255;
   this._ip(dip,sip,1,reply);this.log.push('icmp');return;}
  if(proto===17&&body.length>=8){const sport=be16(body,0),dport=be16(body,2),data=body.subarray(8);
   if(dport===67)this._dhcp(data,src);
   else if(dport===53)this._dns(data,sip,sport);
   return;}
  if(proto===6&&body.length>=20)this._tcp(sip,dip,body);}
 _dhcp(d,guestMac){if(d.length<240)return;
  const xid=d.subarray(4,8),chaddr=d.subarray(28,44);let msg=null,i=240;
  while(i<d.length){const opt=d[i++];if(opt===255)break;if(opt===0)continue;
   if(i>=d.length)break;const olen=d[i++];
   if(opt===53&&olen)msg=d[i];i+=olen;}
  const rt=msg===1?2:msg===3?5:0;if(!rt)return;
  const b=new Uint8Array(240);b[0]=2;b[1]=1;b[2]=6;b.set(xid,4);
  b.set(GUEST_IP,16);b.set(GW_IP,20);b.set(chaddr,28);b.set([99,130,83,99],236);
  const opts=[53,1,rt,54,4,...GW_IP,1,4,255,255,255,0,3,4,...GW_IP,6,4,...DNS_IP,51,4,0,0,0x0e,0x10,255];
  const payload=new Uint8Array(240+opts.length);payload.set(b);payload.set(opts,240);
  this._udp(GW_IP,[255,255,255,255],67,68,payload,[255,255,255,255,255,255]);
  this.log.push(rt===2?'dhcp-offer':'dhcp-ack');}
 _dns(d,sip,sport){if(d.length<12)return; /* no NAT in browser: virtual answer */
  const qd=be16(d,4);let i=12;
  for(let k=0;k<qd;k++){while(i<d.length&&d[i])i+=d[i]+1;i+=5;}
  const question=d.subarray(12,i);
  const resp=new Uint8Array(12+question.length+16);
  resp.set(d.subarray(0,2),0);resp[2]=0x81;resp[3]=0x80;
  resp[4]=qd>>8;resp[5]=qd&255;resp[7]=1;resp.set(question,12);
  let o=12+question.length;resp[o]=0xC0;resp[o+1]=0x0C;
  resp[o+3]=1;resp[o+5]=1;resp[o+8]=1;resp[o+9]=44;resp[o+11]=4; /* type,class,ttl300,rdlen */
  resp.set(HTTP_IP,o+12);
  this._udp(DNS_IP,sip,53,sport,resp);this.log.push('dns');}
 _tcp(sip,dip,seg){
  const known=[GW_IP,DNS_IP,HTTP_IP,GUEST_IP].some(ip=>ip.every((v,i)=>v===dip[i]));
  if(!known){this.nat_log.push('nat unavailable in JS port: tcp to '+Array.from(dip).join('.'));return;}
  const sport=be16(seg,0),dport=be16(seg,2),seq=be32(seg,4);
  const doff=(seg[12]>>4)*4,flags=seg[13],data=seg.subarray(doff);
  const key=Array.from(sip).join('.')+':'+sport+':'+dport;
  let st=this.tcp.get(key);if(!st){st={seq:1000,ack:0};this.tcp.set(key,st);}
  const send=(fl,payload)=>{
   payload=payload||new Uint8Array(0);
   const hdr=new Uint8Array(20);
   hdr[0]=dport>>8;hdr[1]=dport&255;hdr[2]=sport>>8;hdr[3]=sport&255;
   const s=st.seq,a=st.ack;
   hdr[4]=s>>>24;hdr[5]=s>>>16;hdr[6]=s>>>8;hdr[7]=s&255;
   hdr[8]=a>>>24;hdr[9]=a>>>16;hdr[10]=a>>>8;hdr[11]=a&255;
   hdr[12]=5<<4;hdr[13]=fl;hdr[14]=8192>>8;hdr[15]=8192&255;
   const pseudo=new Uint8Array(12+20+payload.length);
   pseudo.set(dip,0);pseudo.set(sip,4);pseudo[9]=6;
   const l=20+payload.length;pseudo[10]=l>>8;pseudo[11]=l&255;
   pseudo.set(hdr,12);pseudo.set(payload,32);
   const c=csum(pseudo);hdr[16]=c>>8;hdr[17]=c&255;
   const segOut=new Uint8Array(20+payload.length);segOut.set(hdr);segOut.set(payload,20);
   this._ip(dip,sip,6,segOut);
   st.seq=(st.seq+payload.length+((fl&0x03)?1:0))%M32;};
  if(flags&0x02){st.seq=1000;st.ack=(seq+1)%M32;send(0x12);this.log.push('tcp-syn');return;}
  if(data.length){st.ack=(seq+data.length)%M32;send(0x10);
   const body='AIOS VComputer virtual LAN HTTP server\n'+
    'This page was served by our own virtual computer,\nnot QEMU, not the host network.\n';
   const resp='HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\nContent-Length: '+
    body.length+'\r\n\r\n'+body;
   const bytes=new Uint8Array(resp.length);
   for(let i=0;i<resp.length;i++)bytes[i]=resp.charCodeAt(i)&255;
   send(0x18,bytes);send(0x11);this.log.push('http');}
  else if(flags&0x01){st.ack=(seq+1)%M32;send(0x11);}}
}

/* ---------------- Machine ---------------- */
class Machine{
 constructor(opts){
  opts=opts||{};
  const ramMb=opts.ramMb||opts.ram_mb||64;
  this.ram=new Uint8Array(ramMb*1024*1024);this.ramLen=this.ram.length;
  this.fb=new Uint8Array(FB_PITCH*FB_H);
  this.reg=new Float64Array(16);
  this._regLo=new Uint32Array(16);this._regHi=new Uint32Array(16);
  this._sv=new Uint8Array(16);this._exLo=0;this._exHi=0;this._exFlag=false;
  this.xmm=new Uint8Array(16*16);
  this._xmmDV=new DataView(this.xmm.buffer);
  this._tmp128=new Uint8Array(16);this._tmpDV=new DataView(this._tmp128.buffer);
  this.rip=0x7c00;this.rflags=2;this.mode=16;
  this.seg=new Int32Array(6);this.segBase=new Float64Array(6);
  this.cr=new Float64Array(9);this.cr[0]=0x10;
  this.msr=new Map([[0xC0000080,0]]);
  this.gdtr=[0,0];this.idtr=[0,0];
  let disk=opts.disk;
  if(disk&&disk.length)this.disk=disk instanceof Uint8Array?disk:new Uint8Array(disk);
  else this.disk=new Uint8Array(1024*512);
  this._serial=[];                       /* COM1 out bytes */
  this.comOut=[this._serial,[],[],[]];
  this.comIn=[q(),q(),q(),q()];
  this.serialIn=q();
  if(opts.serialIn)this.pushSerial(opts.serialIn);
  this.kbd=q();this.mouse=q();this.mouseData=q();
  this.ps2Cmd=null;this.ps2Cfg=0x47;
  this.ticks=0;this.insns=0;this._lastTick=-1;
  this.pitReload=0;this.pitCount=0;
  this.picMask=[0xFF,0xFF];
  this.ata={sec:0,lba:0,cmd:0,buf:new Uint8Array(0),pos:0,status:0x40,err:0};
  this.pciAddr=0;this.nicTx=[];this.nicRx=q();
  this.trace=!!opts.trace;this.traceLog=[];
  this.halted=false;this.stopReason=null;this.powerOff=false;
  this.vesaMode=null;
  this.vesaMax=opts.vesaMax||opts.vesa_max||[1280,1024];
  this.rtcReg=0;this.port92=0;
  this.lptOut=[];this.usbRegs=new Map();this.audioRegs=new Map();
  this.apicRegs=new Map([[0x20,0],[0x30,0x00050014]]);
  this.ioapicRegs=new Map([[0,0],[1,0x00170020]]);
  this.deviceLog=[];
  this.fbAddr=FB_ADDR;this.fbBpp=32;
  this._r=0;this._k=0;this._v=0;this._ripRel=false;
  this._tmpB=new Uint8Array(16);this._tmpBDV=new DataView(this._tmpB.buffer);
  this._mulLo=0;this._mulHi=0;this._mulHiLo=0;this._mulHiHi=0;
  this.nic=new E1000(this);
 }
 get serialOut(){let s='';const a=this._serial;
  for(let i=0;i<a.length;i+=8192)s+=String.fromCharCode.apply(null,a.slice(i,i+8192));
  return s;}
 get serialOutBytes(){return new Uint8Array(this._serial);}
 get fbWidth(){return this.vesaMode?MODES[this.vesaMode][0]:FB_W;}
 get fbHeight(){return this.vesaMode?MODES[this.vesaMode][1]:FB_H;}
 get fbPitch(){return this.fbWidth*4;}
 getFramebuffer(){const w=this.fbWidth,h=this.fbHeight,pitch=w*4;
  return{data:this.fb.subarray(0,pitch*h),width:w,height:h,pitch:pitch,bpp:32,addr:FB_ADDR};}
 pushSerial(data){if(typeof data==='string'){for(let i=0;i<data.length;i++)qpush(this.serialIn,data.charCodeAt(i)&255);}
  else for(let i=0;i<data.length;i++)qpush(this.serialIn,data[i]&255);}
 pushKey(scancode){qpush(this.kbd,scancode&255);}
 pushMouse(bytes){for(let i=0;i<bytes.length;i++)qpush(this.mouseData,bytes[i]&255);}
 pushMousePacket(bytes){this.pushMouse(bytes);}

 /* memory */
 physReadBytes(addr,n){addr=norm64(addr);const out=new Uint8Array(n);
  for(let i=0;i<n;i++)out[i]=this.rd(addr+i,1);return out;}
 physWriteBytes(addr,data){addr=norm64(addr);const len=data.length;
  if(addr+len<=this.ramLen){this.ram.set(data,addr);return;}
  if(addr>=FB_ADDR&&addr+len<=FB_ADDR+this.fb.length){this.fb.set(data,addr-FB_ADDR);return;}
  for(let i=0;i<len;i++)this.wr(addr+i,data[i],1);}
 rd(addr,n){if(n<8)this._exFlag=false;
  if(addr>=0&&addr+n<=this.ramLen){const r=this.ram;
   if(n===1)return r[addr];
   if(n===2)return r[addr]|(r[addr+1]<<8);
   if(n===4)return (r[addr]|(r[addr+1]<<8)|(r[addr+2]<<16)|(r[addr+3]<<24))>>>0;
   if(n===8)this._exLo=(r[addr]|(r[addr+1]<<8)|(r[addr+2]<<16)|(r[addr+3]<<24))>>>0;this._exHi=(r[addr+4]|(r[addr+5]<<8)|(r[addr+6]<<16)|(r[addr+7]<<24))>>>0;this._exFlag=true;return join64((r[addr]|(r[addr+1]<<8)|(r[addr+2]<<16)|(r[addr+3]<<24))>>>0,
     (r[addr+4]|(r[addr+5]<<8)|(r[addr+6]<<16)|(r[addr+7]<<24))>>>0);
   let v=0;for(let i=n-1;i>=0;i--)v=v*256+r[addr+i];return v;}
  addr=norm64(addr);
  if(addr>=FB_ADDR&&addr+n<=FB_ADDR+this.fb.length){const r=this.fb,o=addr-FB_ADDR;
   if(n===1)return r[o];
   if(n===2)return r[o]|(r[o+1]<<8);
   if(n===4)return (r[o]|(r[o+1]<<8)|(r[o+2]<<16)|(r[o+3]<<24))>>>0;
   if(n===8)this._exLo=(r[o]|(r[o+1]<<8)|(r[o+2]<<16)|(r[o+3]<<24))>>>0;this._exHi=(r[o+4]|(r[o+5]<<8)|(r[o+6]<<16)|(r[o+7]<<24))>>>0;this._exFlag=true;return join64((r[o]|(r[o+1]<<8)|(r[o+2]<<16)|(r[o+3]<<24))>>>0,
     (r[o+4]|(r[o+5]<<8)|(r[o+6]<<16)|(r[o+7]<<24))>>>0);
   let v=0;for(let i=n-1;i>=0;i--)v=v*256+r[o+i];return v;}
  if(addr>=E1000_BAR&&addr<E1000_BAR+0x20000)return this.nic.read(addr-E1000_BAR,n);
  if(addr>=0xFEE00000&&addr<0xFEE01000)
   return ((this.apicRegs.get(addr-0xFEE00000)||0)>>>0)%Math.pow(2,8*n);
  if(addr>=0xFEC00000&&addr<0xFEC01000)
   return ((this.ioapicRegs.get(Math.floor((addr-0xFEC00000)/16))||0)>>>0)%Math.pow(2,8*n);
  let v=0;for(let i=n-1;i>=0;i--){const a=addr+i;let b=0;
   if(a>=FB_ADDR&&a<FB_ADDR+this.fb.length)b=this.fb[a-FB_ADDR];
   else if(a<this.ramLen)b=this.ram[a];
   else if(a>=E1000_BAR&&a<E1000_BAR+0x20000)b=this.nic.read(a-E1000_BAR,1);
   v=v*256+b;}
  return v;}
 wr(addr,val,n){
  if(this._exFlag&&val===join64(this._exLo,this._exHi)){
   if(n===8)val=join64(this._exLo,this._exHi);
   else if(n===4)val=this._exLo;
   else if(n===2)val=this._exLo&0xFFFF;
   else if(n===1)val=this._exLo&255;}
  const exLo=this._exLo,exHi=this._exHi,exF=this._exFlag&&val===join64(exLo,exHi);
  this._exFlag=false;
  if(addr>=0&&addr+n<=this.ramLen){const r=this.ram;
   if(n===1){r[addr]=val&255;return;}
   if(n===2){r[addr]=val&255;r[addr+1]=(val>>8)&255;return;}
   if(n===4){r[addr]=val&255;r[addr+1]=(val>>8)&255;r[addr+2]=(val>>16)&255;r[addr+3]=(val>>>24)&255;return;}
   if(n===8){let lo=exF?exLo:lo32(val),hi=exF?exHi:hi32(val);
    r[addr]=lo&255;r[addr+1]=(lo>>8)&255;r[addr+2]=(lo>>16)&255;r[addr+3]=(lo>>>24)&255;
    r[addr+4]=hi&255;r[addr+5]=(hi>>8)&255;r[addr+6]=(hi>>16)&255;r[addr+7]=(hi>>>24)&255;return;}
   let v=norm64(val);for(let i=0;i<n;i++){r[addr+i]=v%256;v=Math.floor(v/256);}return;}
  addr=norm64(addr);
  if(addr>=FB_ADDR&&addr+n<=FB_ADDR+this.fb.length){const r=this.fb,o=addr-FB_ADDR;
   if(exF&&n===8){r[o]=exLo&255;r[o+1]=(exLo>>8)&255;r[o+2]=(exLo>>16)&255;r[o+3]=(exLo>>>24)&255;
    r[o+4]=exHi&255;r[o+5]=(exHi>>8)&255;r[o+6]=(exHi>>16)&255;r[o+7]=(exHi>>>24)&255;return;}
   let v=norm64(val);for(let i=0;i<n;i++){r[o+i]=v%256;v=Math.floor(v/256);}return;}
  if(addr>=E1000_BAR&&addr<E1000_BAR+0x20000){this.nic.write(addr-E1000_BAR,val,n);return;}
  if(addr>=0xFEE00000&&addr<0xFEE01000){this.apicRegs.set(addr-0xFEE00000,val>>>0);return;}
  if(addr>=0xFEC00000&&addr<0xFEC01000){
   this.ioapicRegs.set(Math.floor((addr-0xFEC00000)/16),val>>>0);return;}
  let v=norm64(val);
  for(let i=0;i<n;i++){const a=addr+i,b=v%256;v=Math.floor(v/256);
   if(a>=FB_ADDR&&a<FB_ADDR+this.fb.length)this.fb[a-FB_ADDR]=b;
   else if(a<this.ramLen)this.ram[a]=b;}}
 load(addr,data){this.physWriteBytes(addr,data instanceof Uint8Array?data:new Uint8Array(data));}
 physCopy(dst,src,len){
  if(src+len<=this.ramLen&&dst+len<=this.ramLen&&src>=0&&dst>=0){
   this.ram.copyWithin(dst,src,src+len);return;}
  if(src+len<=this.ramLen&&dst>=FB_ADDR&&dst+len<=FB_ADDR+this.fb.length){
   this.fb.set(this.ram.subarray(src,src+len),dst-FB_ADDR);return;}
  if(src>=FB_ADDR&&src+len<=FB_ADDR+this.fb.length&&dst+len<=this.ramLen){
   this.ram.set(this.fb.subarray(src-FB_ADDR,src-FB_ADDR+len),dst);return;}
  if(src>=FB_ADDR&&dst>=FB_ADDR&&src+len<=FB_ADDR+this.fb.length&&dst+len<=FB_ADDR+this.fb.length){
   this.fb.copyWithin(dst-FB_ADDR,src-FB_ADDR,src-FB_ADDR+len);return;}
  const data=this.physReadBytes(src,len);this.physWriteBytes(dst,data);}
 physFill(dst,pat,len){ /* pat: Uint8Array pattern */
  const inRam=dst>=0&&dst+len<=this.ramLen;
  const inFb=dst>=FB_ADDR&&dst+len<=FB_ADDR+this.fb.length;
  if(inRam||inFb){const arr=inRam?this.ram:this.fb,o=inRam?dst:dst-FB_ADDR;
   if(pat.length===1){arr.fill(pat[0],o,o+len);return;}
   for(let i=0;i<len;i+=pat.length)
    arr.set(pat.subarray(0,Math.min(pat.length,len-i)),o+i);
   return;}
  for(let i=0;i<len;i++)this.wr(dst+i,pat[i%pat.length],1);}

 /* registers */
 getReg(i,size,rex){
  if(size===8){const lo=this._sv[i]?this._regLo[i]:lo32(this.reg[i]);
   const hi=this._sv[i]?this._regHi[i]:hi32(this.reg[i]);
   this._exLo=lo;this._exHi=hi;this._exFlag=true;return this.reg[i];}
  this._exFlag=false;
  const lo=this._sv[i]?this._regLo[i]:lo32(this.reg[i]);
  if(size===4)return lo;
  if(size===1&&i>=4&&i<8&&!rex)
   return ((this._sv[i-4]?this._regLo[i-4]:lo32(this.reg[i-4]))>>8)&255;
  return lo&SZ_MASK[size];}
 setFull(i,val){this.reg[i]=val;this._regLo[i]=lo32(val);
  this._regHi[i]=hi32(val);this._sv[i]=1;}
 setReg(i,size,val,rex){
  if(size===4){this.reg[i]=val>>>0;this._regLo[i]=this.reg[i];
   this._regHi[i]=0;this._sv[i]=1;this._exFlag=false;return;}
  if(size===8){this.reg[i]=norm64(val);
   if(this._exFlag&&val===join64(this._exLo,this._exHi)){
    this._regLo[i]=this._exLo;this._regHi[i]=this._exHi;}
   else{this._regLo[i]=lo32(val);this._regHi[i]=hi32(val);}
   this._sv[i]=1;this._exFlag=false;return;}
  this._exFlag=false;
  if(size===1&&i>=4&&i<8&&!rex){
   const curLo=this._sv[i-4]?this._regLo[i-4]:lo32(this.reg[i-4]);
   const curHi=this._sv[i-4]?this._regHi[i-4]:hi32(this.reg[i-4]);
   const lo=((curLo&~0xFF00)|((val&255)<<8))>>>0;
   this.reg[i-4]=join64(lo,curHi);this._regLo[i-4]=lo;
   this._regHi[i-4]=curHi;this._sv[i-4]=1;return;}
  const curLo=this._sv[i]?this._regLo[i]:lo32(this.reg[i]);
  const curHi=this._sv[i]?this._regHi[i]:hi32(this.reg[i]);
  const lo=((curLo&~SZ_MASK[size])|(val&SZ_MASK[size]))>>>0;
  this.reg[i]=join64(lo,curHi);this._regLo[i]=lo;
  this._regHi[i]=curHi;this._sv[i]=1;}
 push(val,size){size=size||(this.mode===64?8:this.mode===32?4:2);
  const mask=this.mode===64?null:this.mode===32?M32:65536;
  this.setFull(RSP,mask?(this.reg[RSP]-size+mask)%mask:norm64(this.reg[RSP]-size));
  this.wr(this.segBase[SEG_SS]+this.reg[RSP],val,size);}
 pop(size){size=size||(this.mode===64?8:this.mode===32?4:2);
  const v=this.rd(this.segBase[SEG_SS]+this.reg[RSP],size);
  const mask=this.mode===64?null:this.mode===32?M32:65536;
  this.setFull(RSP,mask?(this.reg[RSP]+size)%mask:norm64(this.reg[RSP]+size));
  return v;}

 /* flags */
 setSZP(res,size){
  this.rflags&=~(SF|ZF|PF);
  if(size===8){const lo=lo32(res),hi=hi32(res);
   if(lo===0&&hi===0)this.rflags|=ZF;
   if(hi>>>31)this.rflags|=SF;
   if(PARITY[lo&255])this.rflags|=PF;
   return join64(lo,hi);}
  res=(size===4?res>>>0:res&SZ_MASK[size]);
  if(res===0)this.rflags|=ZF;
  if(res&SZ_SIGN[size])this.rflags|=SF;
  if(PARITY[res&255])this.rflags|=PF;
  return res;}
 alu(op,a,b,size,aLo,aHi,bLo,bHi){
  const cf=(this.rflags&CF)?1:0;
  if(size===8){
   if(aLo===undefined){aLo=lo32(a);aHi=hi32(a);}if(bLo===undefined){bLo=lo32(b);bHi=hi32(b);}
   let lo,hi;
   if(op===0||op===2){const c=op===2?cf:0;let l=aLo+bLo+c;
    const carry=l>=M32?1:0;lo=l%M32;let h=aHi+bHi+carry;
    this.rflags&=~(CF|OF|AF);
    if(h>=M32)this.rflags|=CF;hi=h%M32;
    if(((aHi^hi)&(bHi^hi))>>>31)this.rflags|=OF;
    if((aLo^bLo^lo)&16)this.rflags|=AF;}
   else if(op===5||op===7||op===3){const c=op===3?cf:0;let l=aLo-bLo-c;
    const borrow=l<0?1:0;lo=((l%M32)+M32)%M32;let h=aHi-bHi-borrow;
    this.rflags&=~(CF|OF|AF);
    if(h<0)this.rflags|=CF;hi=((h%M32)+M32)%M32;
    if(((aHi^bHi)&(aHi^hi))>>>31)this.rflags|=OF;
    if((aLo^bLo^lo)&16)this.rflags|=AF;}
   else{this.rflags&=~(CF|OF|AF);
    if(op===1){lo=(aLo|bLo)>>>0;hi=(aHi|bHi)>>>0;}
    else if(op===4){lo=(aLo&bLo)>>>0;hi=(aHi&bHi)>>>0;}
    else{lo=(aLo^bLo)>>>0;hi=(aHi^bHi)>>>0;}}
   const res=join64(lo,hi);
   this.rflags&=~(SF|ZF|PF);
   if(lo===0&&hi===0)this.rflags|=ZF;
   if(hi>>>31)this.rflags|=SF;
   if(PARITY[lo&255])this.rflags|=PF;
   this._exLo=lo;this._exHi=hi;this._exFlag=true;
   return res;}
  this._exFlag=false;const mask=SZ_MASK[size],sign=SZ_SIGN[size];
  a=size===4?a>>>0:a&mask;b=size===4?b>>>0:b&mask;let r;
  if(op===0||op===2){r=a+b+(op===2?cf:0);
   this.rflags&=~(CF|OF|AF);
   if(r>mask)this.rflags|=CF;
   if(((a^r)&(b^r)&sign)!==0)this.rflags|=OF;
   if((a^b^r)&16)this.rflags|=AF;}
  else if(op===5||op===7||op===3){r=a-b-(op===3?cf:0);
   this.rflags&=~(CF|OF|AF);
   if(r<0)this.rflags|=CF;
   if(((a^b)&(a^r)&sign)!==0)this.rflags|=OF;
   if((a^b^r)&16)this.rflags|=AF;}
  else if(op===1){r=(a|b)>>>0;this.rflags&=~(CF|OF|AF);}
  else if(op===4){r=(a&b)>>>0;this.rflags&=~(CF|OF|AF);}
  else{r=(a^b)>>>0;this.rflags&=~(CF|OF|AF);}
  return this.setSZP(r,size);}
 cond(c){const f=this.rflags;
  switch(c){
   case 0:return !!(f&OF);case 1:return !(f&OF);
   case 2:return !!(f&CF);case 3:return !(f&CF);
   case 4:return !!(f&ZF);case 5:return !(f&ZF);
   case 6:return !!(f&(CF|ZF));case 7:return !(f&(CF|ZF));
   case 8:return !!(f&SF);case 9:return !(f&SF);
   case 10:return !!(f&PF);case 11:return !(f&PF);
   case 12:return !!(f&SF)!==!!(f&OF);
   case 13:return !!(f&SF)===!!(f&OF);
   case 14:return !!(f&ZF)||(!!(f&SF)!==!!(f&OF));
   default:return !(f&ZF)&&(!!(f&SF)===!!(f&OF));}}

 /* port IO */
 portIn(port,size){
  if(port>=0x3F8&&port<=0x3FF){const o=port-0x3F8;
   if(o===0)return qpop(this.serialIn);
   if(o===5)return 0x20|(qlen(this.serialIn)?1:0);
   if(o===6)return 0xB0;return 0;}
  if((port>=0x1F0&&port<=0x1F7)||port===0x3F6)return this.ataIn(port,size);
  if(port===0x60){if(qlen(this.mouseData))return qpop(this.mouseData);
   return qpop(this.kbd);}
  if(port===0x64)return (qlen(this.kbd)||qlen(this.mouseData))?1:0;
  for(const baseS in COM_PORTS){const base=+baseS,idx=COM_PORTS[baseS];
   if(base<=port&&port<=base+7&&idx){const o=port-base;
    if(o===0)return qpop(this.comIn[idx]);
    if(o===5)return 0x20|(qlen(this.comIn[idx])?1:0);
    if(o===6)return 0xB0;return 0;}}
  if(port===0x379)return 0x90;
  if(port>=0xC000&&port<=0xC01F)return this.usbRegs.get(port)||0;
  if(port>=0xC100&&port<=0xC13F)return this.audioRegs.get(port)||0;
  if(port>=0x170&&port<=0x177)
   return port===0x177?0x40:port===0x174?0x14:port===0x175?0xEB:0;
  if(port>=0x3F8&&port<=0x3FF){const o=port-0x3F8;
   if(o===0)return qpop(this.serialIn);
   if(o===5)return 0x20|(qlen(this.serialIn)?1:0);
   if(o===6)return 0xB0;return 0;}
  if(port===0x92)return this.port92;
  if(port===0x60){if(qlen(this.mouseData))return qpop(this.mouseData);
   return qpop(this.kbd);}
  if(port===0x64)return (qlen(this.kbd)||qlen(this.mouseData))?1:0;
  if(port===0x20||port===0xA0)return 0;
  if(port===0x21||port===0xA1)return this.picMask[port===0x21?0:1];
  if(port===0x40)return this.ticks&0xFF;
  if(port===0x71){const now=new Date();
   const vals={0:now.getUTCSeconds(),2:now.getUTCMinutes(),4:now.getUTCHours(),
    7:now.getUTCDate(),8:now.getUTCMonth()+1,9:now.getUTCFullYear()%100}; /* RTC=UTC, guest adds AWST */
   const v=vals[this.rtcReg]||0;return (Math.floor(v/10)<<4)|(v%10);}
  if((port>=0x1F0&&port<=0x1F7)||port===0x3F6)return this.ataIn(port,size);
  if(port===0xCF8)return this.pciAddr;
  if(port>=0xCFC&&port<=0xCFF)return this.pciIn(port-0xCFC,size);
  if(port===0x300)return qlen(this.nicRx)&0xFF;
  if(port===0x301)return qpop(this.nicRx);
  return Math.pow(2,8*size)-1;}
 portOut(port,val,size){
  if(port>=0x3F8&&port<=0x3FF){
   if(port===0x3F8)for(let i=0;i<size;i++)this._serial.push(Math.floor(val/Math.pow(2,8*i))&255);
   return;}
  if((port>=0x1F0&&port<=0x1F7)||port===0x3F6){this.ataOut(port,val,size);return;}
  for(const baseS in COM_PORTS){const base=+baseS,idx=COM_PORTS[baseS];
   if(base<=port&&port<=base+7&&idx){
    if(port===base)this.comOut[idx].push(val&255);return;}}
  if(port===0x378){this.lptOut.push(val&255);return;}
  if(port>=0xC000&&port<=0xC01F){this.usbRegs.set(port,val&255);return;}
  if(port>=0xC100&&port<=0xC13F){this.audioRegs.set(port,val&255);return;}
  if((port===0x604||port===0xB004)&&((val&0x2000)||val===0x3400)){
   this.powerOff=true;throw new Stop('ACPI power off');}
  if(port>=0x3F8&&port<=0x3FF){
   if(port===0x3F8)for(let i=0;i<size;i++)this._serial.push(Math.floor(val/Math.pow(2,8*i))&255);
   return;}
  if(port===0x92){this.port92=val&255;return;}
  if(port===0x64){this.ps2Cmd=val&255;
   if(val===0x20)qpush(this.mouseData,this.ps2Cfg);return;}
  if(port===0x60){
   if(this.ps2Cmd===0x60)this.ps2Cfg=val&255;
   else qpush(this.mouseData,0xFA);
   this.ps2Cmd=null;return;}
  if(port===0x21||port===0xA1){this.picMask[port===0x21?0:1]=val&255;return;}
  if(port===0x70){this.rtcReg=val&0x7F;return;}
  if((port>=0x1F0&&port<=0x1F7)||port===0x3F6){this.ataOut(port,val,size);return;}
  if(port===0xCF8){this.pciAddr=val>>>0;return;}
  if(port===0x301){this.nicTx.push(val&255);qpush(this.nicRx,val&255);return;}
  /* PIT/PIC/VGA/etc: accept silently */}
 ataIn(port,size){const a=this.ata;
  if(port===0x1F0){let v=0;
   for(let i=0;i<size;i++)v+=(a.pos+i<a.buf.length?a.buf[a.pos+i]:0)*Math.pow(2,8*i);
   a.pos+=size;
   if(a.pos>=a.buf.length&&a.buf.length)a.status=0x40;
   return v;}
  if(port===0x1F7||port===0x3F6)return a.status;
  if(port===0x1F1)return a.err;
  if(port===0x1F2)return a.sec;
  if(port===0x1F3)return a.lba&255;
  if(port===0x1F4)return (a.lba>>8)&255;
  if(port===0x1F5)return (a.lba>>16)&255;
  if(port===0x1F6)return 0xE0|((a.lba>>>24)&0xF);
  return 0;}
 ataOut(port,val,size){const a=this.ata;
  if(port===0x1F0){ /* data port: honour operand size (outw=2 bytes) */
   for(let i=0;i<(size||1);i++){if(a.pos<a.buf.length)a.buf[a.pos]=Math.floor(val/Math.pow(2,8*i))&255;a.pos++;}
   if(a.pos>=a.buf.length&&a.cmd===0x30){const o=a.lba*512;
    if(o+a.buf.length>this.disk.length){
     const nd=new Uint8Array(o+a.buf.length);nd.set(this.disk);this.disk=nd;}
    this.disk.set(a.buf,o);a.status=0x40;}
   return;}
  if(port===0x1F2)a.sec=val;
  else if(port===0x1F3)a.lba=(a.lba&~0xFF)|val;
  else if(port===0x1F4)a.lba=(a.lba&~0xFF00)|(val<<8);
  else if(port===0x1F5)a.lba=(a.lba&~0xFF0000)|(val<<16);
  else if(port===0x1F6)a.lba=(a.lba&0xFFFFFF)|((val&0xF)<<24);
  else if(port===0x1F7){a.cmd=val;const n=a.sec||256;
   if(val===0xEC){const buf=new Uint8Array(512);
    buf[0]=0x40;const secs=Math.floor(this.disk.length/512);
    buf[120]=secs&255;buf[121]=(secs>>8)&255;buf[122]=(secs>>16)&255;buf[123]=(secs>>>24)&255;
    buf[107]=0x40; /* word53 = 0x4000 */
    a.buf=buf;a.pos=0;a.status=0x48;}
   else if(val===0x20||val===0x21){const o=a.lba*512;
    a.buf=new Uint8Array(n*512);
    if(o<this.disk.length)a.buf.set(this.disk.subarray(o,o+n*512));
    a.pos=0;a.status=0x48;}
   else if(val===0x30||val===0x31){a.buf=new Uint8Array(n*512);a.pos=0;a.status=0x48;}
   else if(val===0xE7||val===0xEA)a.status=0x40;
   else{a.status=0x41;a.err=0x04;}}}
 pciIn(off,size){
  const bus=(this.pciAddr>>>16)&255,dev=(this.pciAddr>>>11)&0x1F,
        fn=(this.pciAddr>>>8)&7,reg=(this.pciAddr&0xFC)+off;
  if(bus||fn||!PCI_DEVICES[dev])return Math.pow(2,8*size)-1;
  const d=PCI_DEVICES[dev],cfg=new Uint8Array(64).fill(0);
  cfg[0]=d[0]&255;cfg[1]=d[0]>>8;cfg[2]=d[1]&255;cfg[3]=d[1]>>8;
  const bar=d[3]>>>0;cfg[0x10]=bar&255;cfg[0x11]=(bar>>8)&255;
  cfg[0x12]=(bar>>16)&255;cfg[0x13]=(bar>>>24)&255;
  cfg[0x0B]=(d[2]>>8)&255;cfg[0x0A]=d[2]&255;
  let v=0;for(let i=size-1;i>=0;i--)v=v*256+(reg+i<64?cfg[reg+i]:255);
  return v;}

 /* BIOS */
 biosInt(num){
  if(num===0x10){const ax=this.getReg(RAX,2);
   if(ax===0x4F01){const mode=this.getReg(RCX,2)&0x1FF;
    if(!MODES[mode]){this.setReg(RAX,2,0x014F);return;}
    const w=MODES[mode][0],h=MODES[mode][1];
    if(w>this.vesaMax[0]||h>this.vesaMax[1]){this.setReg(RAX,2,0x014F);return;}
    const addr=this.segBase[SEG_ES]+this.getReg(RDI,2);
    const info=new Uint8Array(256);
    info[0]=0xBB;info[1]=0x00;
    const pitch=w*4;info[0x10]=pitch&255;info[0x11]=pitch>>8;
    info[0x12]=w&255;info[0x13]=w>>8;info[0x14]=h&255;info[0x15]=h>>8;
    info[0x19]=32;
    info[0x28]=FB_ADDR&255;info[0x29]=(FB_ADDR>>8)&255;
    info[0x2A]=(FB_ADDR>>16)&255;info[0x2B]=(FB_ADDR>>>24)&255;
    this.physWriteBytes(addr,info);this.setReg(RAX,2,0x004F);return;}
   if(ax===0x4F02){const mode=this.getReg(RBX,2)&0x1FF;
    if(MODES[mode]){this.vesaMode=mode;this.setReg(RAX,2,0x004F);}
    else this.setReg(RAX,2,0x014F);return;}
   if(ax===0x4F00){const addr=this.segBase[SEG_ES]+this.getReg(RDI,2);
    const info=new Uint8Array(256);info.set([0x56,0x45,0x53,0x41]);
    this.physWriteBytes(addr,info);this.setReg(RAX,2,0x004F);return;}
   if((ax>>8)===0x0E){this._serial.push(ax&255);return;}
   return;}
  if(num===0x13){this.rflags&=~CF;this.setReg(RAX,1,0,true);return;}
  if(num===0x16){this.setReg(RAX,2,qlen(this.kbd)?qpop(this.kbd):0x1C0D);return;}
  if(num===0x1A){this.setReg(RCX,2,Math.floor(this.ticks/65536)&0xFFFF);
   this.setReg(RDX,2,this.ticks&0xFFFF);return;}}

 /* CPU core */
 fetch(n){if(n<8)this._exFlag=false;const a=this.segBase[SEG_CS]+this.rip;let v;
  if(a>=0&&a+n<=this.ramLen){const r=this.ram;
   if(n===1)v=r[a];
   else if(n===2)v=r[a]|(r[a+1]<<8);
   else if(n===4)v=(r[a]|(r[a+1]<<8)|(r[a+2]<<16)|(r[a+3]<<24))>>>0;
   else if(n===8){this._exLo=(r[a]|(r[a+1]<<8)|(r[a+2]<<16)|(r[a+3]<<24))>>>0;this._exHi=(r[a+4]|(r[a+5]<<8)|(r[a+6]<<16)|(r[a+7]<<24))>>>0;this._exFlag=true;v=join64((r[a]|(r[a+1]<<8)|(r[a+2]<<16)|(r[a+3]<<24))>>>0,
     (r[a+4]|(r[a+5]<<8)|(r[a+6]<<16)|(r[a+7]<<24))>>>0);}
   else{v=0;for(let i=n-1;i>=0;i--)v=v*256+r[a+i];}}
  else v=this.rd(a,n);
  this.rip+=n;
  if(this.mode===32)this.rip%=M32;else if(this.mode===16)this.rip%=65536;
  return v;}
 fetchS(n){const v=this.fetch(n);
  return n===1?(v>=128?v-256:v):n===2?(v>=32768?v-65536:v):
   n===4?(v>=2147483648?v-M32:v):v;}
 decodeRM(addrSize,rex,immLen){
  this._ripRel=false;
  const modrm=this.fetch(1);
  const mod=modrm>>6;let reg=(modrm>>3)&7;const rm=modrm&7;
  if(rex&4)reg+=8;this._r=reg;
  if(mod===3){this._k=0;this._v=rm+((rex&1)?8:0);return;}
  this._k=1;
  if(addrSize===2){
   const a=RM16[rm][0],b=RM16[rm][1];let addr;
   if(mod===0&&rm===6)addr=this.fetch(2);
   else{addr=(this.reg[a]&0xFFFF)+(b>=0?(this.reg[b]&0xFFFF):0);
    if(mod===1)addr+=this.fetchS(1);else if(mod===2)addr+=this.fetchS(2);}
   const seg=(a===RBP&&!(mod===0&&rm===6))?SEG_SS:SEG_DS;
   this._v=(this.segBase[seg]+(((addr%65536)+65536)%65536))%0x100000;
   return;}
  let base=-1,index=-1,scale=1,disp=0;
  if(rm===4){const sib=this.fetch(1);
   scale=1<<(sib>>6);let idx=(sib>>3)&7,bas=sib&7;
   if(rex&2)idx+=8;if(rex&1)bas+=8;
   if(idx!==4||(rex&2))index=idx;
   if(mod===0&&(bas&7)===5)disp=this.fetchS(4);
   else base=bas;}
  else if(mod===0&&rm===5){disp=this.fetchS(4);
   if(this.mode===64){this._ripRel=true;
    this._v=norm64(this.rip+(immLen||0)+disp);return;}
   this._v=disp>>>0;return;}
  else base=rm+((rex&1)?8:0);
  if(mod===1)disp+=this.fetchS(1);
  else if(mod===2)disp+=this.fetchS(4);
  let addr=disp;
  if(base>=0)addr+=this.reg[base];
  if(index>=0)addr+=this.reg[index]*scale;
  if(addrSize===4)addr=((addr%M32)+M32)%M32;
  const seg=(base===RBP||base===RSP)?SEG_SS:SEG_DS;
  this._v=norm64(this.segBase[seg]+addr);}
 rmRead(size,rex){return this._k===0?this.getReg(this._v,size,rex):this.rd(this._v,size);}
 rmWrite(size,data,rex){
  if(this._k===0)this.setReg(this._v,size,data,rex);
  else this.wr(this._v,data,size);}
 deliverIrq(irq){const vec=irq<8?irq+0x20:irq-8+0x28;
  const base=this.idtr[0];if(!base)return false;
  const ent=this.physReadBytes(base+vec*16,16);
  const off=(ent[0]|(ent[1]<<8))+((ent[6]|(ent[7]<<8))<<16)+
   ((ent[8]|(ent[9]<<8)|(ent[10]<<16)|(ent[11]<<24))>>>0)*M32;
  const sel=ent[2]|(ent[3]<<8);
  if(!sel)return false;
  this.push(this.rflags,8);this.push(this.seg[SEG_CS],8);this.push(this.rip,8);
  this.rflags&=~IF;this.rip=off;return true;}
 run(maxInsns,opts){
  opts=opts||{};
  const budget=maxInsns===undefined?20000000:maxInsns;
  const end=this.insns+budget;
  const timeLimitMs=opts.timeLimitMs!==undefined?opts.timeLimitMs:
   (opts.timeLimit!==undefined?opts.timeLimit*1000:0);
  const stopOnSerial=opts.stopOnSerial||null;
  const t0=Date.now();
  try{
   while(this.insns<end){
    if(this.insns&&this.insns%20000===0&&this._lastTick!==this.insns){
     this._lastTick=this.insns;this.ticks++;
     /* IRQ12 mouse first (was never delivered: guest cursor frozen) */
     if(qlen(this.mouseData)&&this.mode===64&&(this.rflags&IF)&&!(this.picMask[0]&4)&&!(this.picMask[1]&0x10))
      this.deliverIrq(12);
     else if(qlen(this.kbd)&&this.mode===64&&(this.rflags&IF)&&!(this.picMask[0]&2))
      this.deliverIrq(1);
     else if(this.mode===64&&(this.rflags&IF)&&!(this.picMask[0]&1))this.deliverIrq(0);
     if(timeLimitMs&&Date.now()-t0>timeLimitMs)throw new Stop('time limit');
     if(stopOnSerial&&this.serialOut.indexOf(stopOnSerial)>=0)
      throw new Stop('serial marker');}
    this.step();this.insns++;}
   throw new Stop('instruction limit');
  }catch(e){
   if(e instanceof Stop){this.stopReason=e.reason;
    if(e.reason.indexOf('HLT')===0)this.halted=true;
    return this.stopReason;}
   throw e;}}

 shiftOp(sub,val,cnt,sz,valLo,valHi){const bits=8*sz,mod=Math.pow(2,bits),mask=mod-1;
  if(sz<8)val=((val%mod)+mod)%mod;let res=val;
  if(sz===8&&(sub===4||sub===5||sub===7)){
   let lo=valLo!==undefined?valLo:lo32(val),hi=valHi!==undefined?valHi:hi32(val),cf=0;
   const bitAt=i=>i<32?(lo>>>i)&1:(hi>>>(i-32))&1;
   if(sub===4){cf=cnt<=64?bitAt(64-cnt):0;
    if(cnt>=64){lo=0;hi=0;}
    else if(cnt===0){}
    else if(cnt<32){hi=((hi<<cnt)|(lo>>>(32-cnt)))>>>0;lo=(lo<<cnt)>>>0;}
    else if(cnt===32){hi=lo;lo=0;}
    else{hi=(lo<<(cnt-32))>>>0;lo=0;}}
   else if(sub===5){cf=cnt<=64?bitAt(cnt-1):0;
    if(cnt>=64){lo=0;hi=0;}
    else if(cnt===0){}
    else if(cnt<32){lo=((lo>>>cnt)|(hi<<(32-cnt)))>>>0;hi=hi>>>cnt;}
    else if(cnt===32){lo=hi;hi=0;}
    else{lo=hi>>>(cnt-32);hi=0;}}
   else{const sign=hi>>>31;cf=cnt>=64?sign:bitAt(cnt-1);
    if(cnt>=64){lo=sign?4294967295:0;hi=lo;}
    else if(cnt===0){}
    else if(cnt<32){lo=((lo>>>cnt)|(hi<<(32-cnt)))>>>0;
     hi=((hi>>cnt)|(sign?((4294967295<<(32-cnt))>>>0):0))>>>0;}
    else if(cnt===32){lo=hi;hi=sign?4294967295:0;}
    else{lo=((hi>>(cnt-32))|(sign?((4294967295<<(64-cnt))>>>0):0))>>>0;
     hi=sign?4294967295:0;}}
   res=join64(lo,hi);this._exLo=lo;this._exHi=hi;this._exFlag=true;this.setSZP(res,8);
   this.rflags=(this.rflags&~CF)|(cf?CF:0);return res;}
  if(sub===0||sub===1){const c=cnt%bits;
   if(c){if(sz===8){const lo=valLo!==undefined?valLo:lo32(val),hi=valHi!==undefined?valHi:hi32(val);let nlo,nhi;
     if(sub===0){ /* rol */
      if(c<32){nhi=((hi<<c)|(lo>>>(32-c)))>>>0;nlo=((lo<<c)|(hi>>>(32-c)))>>>0;}
      else if(c===32){nhi=lo;nlo=hi;}
      else{const d=c-32;nhi=((lo<<d)|(hi>>>(32-d)))>>>0;nlo=((hi<<d)|(lo>>>(32-d)))>>>0;}}
     else{ /* ror */
      if(c<32){nhi=((hi>>>c)|(lo<<(32-c)))>>>0;nlo=((lo>>>c)|(hi<<(32-c)))>>>0;}
      else if(c===32){nhi=lo;nlo=hi;}
      else{const d=c-32;nhi=((lo>>>d)|(hi<<(32-d)))>>>0;nlo=((hi>>>d)|(lo<<(32-d)))>>>0;}}
     res=join64(nlo,nhi);this._exLo=nlo;this._exHi=nhi;this._exFlag=true;}
    else if(sub===0)res=(((val<<c)|(val>>>(bits-c)))>>>0)&mask;
    else res=(((val>>>c)|(val<<(bits-c)))>>>0)&mask;}
   this.rflags=(this.rflags&~CF)|(sub===0?(lo32(res)&1):(sz===8?(hi32(res)>>>31):(res>=Math.pow(2,bits-1)?1:0)));
   return res;}
  if(sub===4){ /* shl */
   this.rflags=(this.rflags&~CF)|
    ((cnt<=bits&&Math.floor(val/Math.pow(2,bits-cnt))%2)?CF:0);
   res=cnt>=bits?0:(val*Math.pow(2,cnt))%mod;
   this.setSZP(res,sz);return res;}
  if(sub===5){ /* shr */
   this.rflags=(this.rflags&~CF)|
    ((cnt<=bits&&Math.floor(val/Math.pow(2,cnt-1))%2)?CF:0);
   res=cnt>=bits?0:Math.floor(val/Math.pow(2,cnt));
   this.setSZP(res,sz);return res;}
  if(sub===7){ /* sar */
   const sv=val>=Math.pow(2,bits-1)?val-mod:val;
   res=((Math.floor(sv/Math.pow(2,Math.min(cnt,bits+1))))%mod+mod)%mod;
   if(cnt>=bits)res=sv<0?mask:0;
   this.setSZP(res,sz);
   this.rflags=(this.rflags&~CF)|(((sv<0&&cnt>=bits)||
    (cnt<bits&&Math.floor(((sv%mod)+mod)%mod/Math.pow(2,cnt-1))%2))?CF:0);
   return res;}
  throw new Stop('unsupported shift sub '+sub);}
 step(){
  const pc0=this.rip;
  if(this.trace&&this.traceLog.length<5000)
   this.traceLog.push(this.mode+'b 0x'+(this.segBase[SEG_CS]+pc0).toString(16));
  let rex=0,op66=false,op67=false,rep=false,repne=false,segOvr=0;
  const ram=this.ram,csBase=this.segBase[SEG_CS];let b;
  for(;;){const a=csBase+this.rip;
   if(a>=0&&a<this.ramLen){b=ram[a];this.rip++;
    if(this.mode===32)this.rip%=M32;else if(this.mode===16)this.rip%=65536;}
   else b=this.fetch(1);
   if(b===0x66)op66=true;
   else if(b===0x67)op67=true;
   else if(b===0xF3)rep=true;
   else if(b===0xF2)repne=true;
   else if(b===0xF0){}
   else if(b===0x2E||b===0x36||b===0x3E||b===0x26||b===0x64||b===0x65)segOvr=b;
   else if(this.mode===64&&b>=0x40&&b<=0x4F)rex=(b&0xF)|0x10;
   else break;}
  const op=b;
  let dsize=this.mode===16?2:4;
  if(op66)dsize=dsize===2?4:2;
  if(rex&8)dsize=8;
  let asize=this.mode===16?2:this.mode===64?8:4;
  if(op67)asize=asize===2?4:asize===4?2:4;
  const R=rex!==0;
  const ripMod=this.mode===64?M64:this.mode===32?M32:65536;
  /* two-byte */
  if(op===0x0F){const op2=this.fetch(1);
   if(op2===0x05)throw new Stop('syscall (unsupported)');
   if(op2===0x0B)throw new Stop('UD2 at 0x'+pc0.toString(16));
   if(op2===0x1F||op2===0x1E){this.decodeRM(asize,rex);return;}
   if(op2===0x20||op2===0x22){this.decodeRM(asize,rex);const crn=this._r&7;
    if(op2===0x20)this.setReg(this._k===0?this._v:0,8,this.cr[crn],R);
    else this.cr[crn]=this.rmRead(8,R);return;}
   if(op2===0x21||op2===0x23){this.decodeRM(asize,rex);return;}
   if(op2===0x30){this.msr.set(this.getReg(RCX,4),
     this.getReg(RDX,4)*M32+this.getReg(RAX,4));return;}
   if(op2===0x32){const v=this.msr.get(this.getReg(RCX,4))||0;
    this.setReg(RAX,4,v);this.setReg(RDX,4,Math.floor(v/M32));return;}
   if(op2===0x31){const t=this.insns*10;
    this.setReg(RAX,4,t);this.setReg(RDX,4,Math.floor(t/M32));return;}
   if(op2===0xA2){const leaf=this.getReg(RAX,4);
    if(leaf===0x80000001){this.setReg(RDX,4,1<<29);this.setReg(RCX,4,0);}
    else if(leaf===0x80000000)this.setReg(RAX,4,0x80000001);
    else{this.setReg(RAX,4,1);this.setReg(RBX,4,0x756e6547);
     this.setReg(RCX,4,0x6c65746e);this.setReg(RDX,4,0x49656e69);}
    return;}
   if(op2>=0x40&&op2<=0x4F){this.decodeRM(asize,rex);
    if(this.cond(op2&0xF))this.setReg(this._r,dsize,this.rmRead(dsize,R),R);return;}
   if(op2>=0x80&&op2<=0x8F){
    const rel=this.fetchS(this.mode!==16||op66?4:2);
    if(this.cond(op2&0xF))this.rip=wrap(this.rip+rel,ripMod);
    return;}
   if(op2>=0x90&&op2<=0x9F){this.decodeRM(asize,rex);
    this.rmWrite(1,this.cond(op2&0xF)?1:0,R);return;}
   if(op2===0xB6||op2===0xB7||op2===0xBE||op2===0xBF){
    const src=(op2===0xB6||op2===0xBE)?1:2;
    this.decodeRM(asize,rex);let val=this.rmRead(src,R);
    if((op2===0xBE||op2===0xBF)&&val>=Math.pow(2,8*src-1))val-=Math.pow(2,8*src);
    this.setReg(this._r,dsize>2?dsize:this.mode!==16?4:2,val,R);return;}
   if(op2===0xAF){this.decodeRM(asize,rex);
    const a=this.getReg(this._r,dsize,R),aLo=this._exLo,aHi=this._exHi;
    const b2=this.rmRead(dsize,R),bLo=this._exLo,bHi=this._exHi;
    const mod=Math.pow(2,8*dsize);
    const sa=dsize===8?a:(a>=mod/2?a-mod:a),sb=dsize===8?b2:(b2>=mod/2?b2-mod:b2);
    const res=sa*sb;
    if(dsize===8){const m64=(1n<<64n)-1n;
     const ba=BigInt(aLo)+(BigInt(aHi)<<32n),bb=BigInt(bLo)+(BigInt(bHi)<<32n);
     const sgn=x=>x>=(1n<<63n)?x-(1n<<64n):x;
     const br=(sgn(ba)*sgn(bb))&m64;
     this._exLo=Number(br&0xFFFFFFFFn);this._exHi=Number(br>>32n);this._exFlag=true;}
    this.setReg(this._r,dsize,res,R);this.setSZP(res,dsize);
    this.rflags&=~(CF|OF);
    if(dsize===8){if(!(res>=-mod/2&&res<mod/2)&&!(res>=0&&res<mod))this.rflags|=CF|OF;}
    else{const trunc=((res%mod)+mod)%mod;
     if(res!==trunc&&!(res>=-mod/2&&res<mod/2))this.rflags|=CF|OF;}
    return;}
   if(op2===0xA3||op2===0xAB||op2===0xB3||op2===0xBB||op2===0xBA){
    let bit,sub;
    if(op2===0xBA){this.decodeRM(asize,rex,1);const imm=this.fetch(1);
     sub=this._r&7;bit=imm%(8*dsize);}
    else{this.decodeRM(asize,rex);const gv=this.getReg(this._r,dsize,R);
     bit=dsize===8?(this._exLo&63):gv%(8*dsize);}
    let val=this.rmRead(dsize,R);const vLo=this._exLo,vHi=this._exHi;
    const bitVal=dsize===8?
     (bit<32?(vLo>>>bit)&1:(vHi>>>(bit-32))&1):
     Math.floor(val/Math.pow(2,bit))%2;
    if(bitVal)this.rflags|=CF;else this.rflags&=~CF;
    const doSet=op2===0xAB||(op2===0xBA&&sub===5);
    const doClr=op2===0xB3||(op2===0xBA&&sub===6);
    const doTgl=op2===0xBB||(op2===0xBA&&sub===7);
    if(doSet||doClr||doTgl){
     if(dsize===8){let lo=vLo,hi=vHi;
      if(bit<32){if(doSet)lo=(lo|(1<<bit))>>>0;else if(doClr)lo=(lo&~(1<<bit))>>>0;
       else lo=(lo^(1<<bit))>>>0;}
      else{const d=bit-32;
       if(doSet)hi=(hi|(1<<d))>>>0;else if(doClr)hi=(hi&~(1<<d))>>>0;
       else hi=(hi^(1<<d))>>>0;}
      val=join64(lo,hi);this._exLo=lo;this._exHi=hi;this._exFlag=true;}
     else{if(doSet)val=(val+Math.pow(2,bit))%Math.pow(2,8*dsize);
      else if(doClr)val=val-Math.pow(2,bit)*(bitVal?1:0);
      else val=bitVal?val-Math.pow(2,bit):val+Math.pow(2,bit);}
     this.rmWrite(dsize,val,R);}
    return;}
   if(op2===0xA4||op2===0xA5||op2===0xAC||op2===0xAD){
    this.decodeRM(asize,rex);
    const cnt=((op2===0xA4||op2===0xAC)?this.fetch(1):this.getReg(RCX,1,R))&63;
    const val=this.rmRead(dsize,R),vLo=this._exLo,vHi=this._exHi;
    const src=this.getReg(this._r,dsize,R),sLo=this._exLo,sHi=this._exHi;
    const bits=8*dsize,mod=Math.pow(2,bits);
    if(cnt){let res;
     if(dsize===8){const m64=(1n<<64n)-1n;
      const bv=BigInt(vLo)+(BigInt(vHi)<<32n),bs=BigInt(sLo)+(BigInt(sHi)<<32n);
      let br;
      if(op2===0xA4||op2===0xA5)br=((bv<<BigInt(cnt))|(cnt<64?bs>>BigInt(64-cnt):0n))&m64;
      else br=((bv>>BigInt(cnt))|(cnt<64?(bs<<(BigInt(64-cnt)))&m64:0n))&m64;
      res=Number(br>=(1n<<63n)?br-(1n<<64n):br);
      this._exLo=Number(br&0xFFFFFFFFn);this._exHi=Number(br>>32n);this._exFlag=true;}
     else if(op2===0xA4||op2===0xA5)
      res=(val*Math.pow(2,cnt)+(cnt<bits?Math.floor(src/Math.pow(2,bits-cnt)):0))%mod;
     else
      res=(Math.floor(val/Math.pow(2,cnt))+
       (cnt<bits?(src%Math.pow(2,cnt))*Math.pow(2,bits-cnt):0))%mod;
     this.rmWrite(dsize,res,R);this.setSZP(res,dsize);}
    return;}
   if(op2===0xB0||op2===0xB1){const sz=op2===0xB0?1:dsize;
    this.decodeRM(asize,rex);const cur=this.rmRead(sz,R),cLo=this._exLo,cHi=this._exHi;
    const acc=this.getReg(RAX,sz,R),aLo=this._exLo,aHi=this._exHi;
    this.alu(7,acc,cur,sz,aLo,aHi,cLo,cHi);
    if(sz===8?(aLo===cLo&&aHi===cHi):acc===cur)this.rmWrite(sz,this.getReg(this._r,sz,R),R);
    else{this._exLo=cLo;this._exHi=cHi;this._exFlag=sz===8;this.setReg(RAX,sz,cur,R);}return;}
   if(op2===0xC0||op2===0xC1){const sz=op2===0xC0?1:dsize;
    this.decodeRM(asize,rex);const cur=this.rmRead(sz,R),cLo=this._exLo,cHi=this._exHi;
    const gv=this.getReg(this._r,sz,R),gLo=this._exLo,gHi=this._exHi;
    const res=this.alu(0,cur,gv,sz,cLo,cHi,gLo,gHi);
    this.rmWrite(sz,res,R);
    this._exLo=cLo;this._exHi=cHi;this._exFlag=sz===8;
    this.setReg(this._r,sz,cur,R);return;}
   if(op2>=0xC8&&op2<=0xCF){const i=(op2&7)+((rex&1)?8:0);
    const v=this.getReg(i,4,R);
    this.setReg(i,4,(((v&255)<<24)|((v&0xFF00)<<8)|((v>>8)&0xFF00)|((v>>>24)&255))>>>0,R);
    return;}
   if(SSE_SET.has(op2)){this.sse(op2,op66,rep,repne,asize,rex,pc0);return;}
   if(op2===0xAE){this.decodeRM(asize,rex);return;}
   if(op2===0x00||op2===0x01){this.decodeRM(asize,rex);const sub=this._r&7;
    if(op2===0x01&&(sub===2||sub===3)){
     const addr=this._k===1?this._v:0;
     const limit=this.rd(addr,2);
     const base=this.rd(addr+2,this.mode===64?8:4);
     if(sub===2)this.gdtr=[base,limit];else this.idtr=[base,limit];}
    return;}
   throw new Stop('unsupported opcode 0f '+op2.toString(16)+' at '+this.mode+'b 0x'+pc0.toString(16));}
  /* ALU pattern 00-3D */
  if(op<0x40&&(op&7)<6){
   const aluop=op>>3,form=op&7;
   if(form<=3){const sz=(form===0||form===2)?1:dsize;
    this.decodeRM(asize,rex);
    if(form<=1){const av=this.rmRead(sz,R),aLo=this._exLo,aHi=this._exHi;
     const bv=this.getReg(this._r,sz,R),bLo=this._exLo,bHi=this._exHi;
     const res=this.alu(aluop,av,bv,sz,aLo,aHi,bLo,bHi);
     if(aluop!==7)this.rmWrite(sz,res,R);}
    else{const av=this.getReg(this._r,sz,R),aLo=this._exLo,aHi=this._exHi;
     const bv=this.rmRead(sz,R),bLo=this._exLo,bHi=this._exHi;
     const res=this.alu(aluop,av,bv,sz,aLo,aHi,bLo,bHi);
     if(aluop!==7)this.setReg(this._r,sz,res,R);}
    return;}
   const sz=form===4?1:dsize;
   const imm=this.fetchS(Math.min(sz,4));
   const av=this.getReg(RAX,sz,R),aLo=this._exLo,aHi=this._exHi;
   const res=this.alu(aluop,av,imm,sz,aLo,aHi,lo32(imm),hi32(imm));
   if(aluop!==7)this.setReg(RAX,sz,res,R);
   return;}
  if(this.mode!==64&&op>=0x40&&op<=0x47){const i=op&7;
   const cf=this.rflags&CF;
   const av=this.getReg(i,dsize,R),aLo=this._exLo,aHi=this._exHi;
   const res=this.alu(0,av,1,dsize,aLo,aHi,1,0);
   this.rflags=(this.rflags&~CF)|cf;this.setReg(i,dsize,res,R);return;}
  if(this.mode!==64&&op>=0x48&&op<=0x4F){const i=op&7;
   const cf=this.rflags&CF;
   const av=this.getReg(i,dsize,R),aLo=this._exLo,aHi=this._exHi;
   const res=this.alu(5,av,1,dsize,aLo,aHi,1,0);
   this.rflags=(this.rflags&~CF)|cf;this.setReg(i,dsize,res,R);return;}
  if(op>=0x50&&op<=0x57){const idx=(op&7)+((rex&1)?8:0);
   this.push(this.getReg(idx,this.mode===64?8:this.mode===32?4:2));return;}
  if(op>=0x58&&op<=0x5F){this.setReg((op&7)+((rex&1)?8:0),8,this.pop());return;}
  if(op===0x60&&this.mode!==64){const sz=this.mode===16?2:4,sp=this.reg[RSP];
   for(const i of[RAX,RCX,RDX,RBX])this.push(this.getReg(i,sz),sz);
   this.push(sp,sz);
   for(const i of[RBP,RSI,RDI])this.push(this.getReg(i,sz),sz);
   return;}
  if(op===0x61&&this.mode!==64){const sz=this.mode===16?2:4;
   this.setReg(RDI,8,this.pop(sz));this.setReg(RSI,8,this.pop(sz));
   this.setReg(RBP,8,this.pop(sz));this.pop(sz);
   this.setReg(RBX,8,this.pop(sz));this.setReg(RDX,8,this.pop(sz));
   this.setReg(RCX,8,this.pop(sz));this.setReg(RAX,8,this.pop(sz));return;}
  if(op===0x63&&this.mode===64){this.decodeRM(asize,rex);
   let val=this.rmRead(4,R);if(val>=2147483648)val-=M32;
   this.setReg(this._r,8,val,R);return;}
  if(op===0x68){this.push(this.fetchS(dsize<8?dsize:4));return;}
  if(op===0x6A){this.push(this.fetchS(1));return;}
  if(op===0x69||op===0x6B){
   const ilen=op===0x69?(dsize>=4?4:2):1;
   this.decodeRM(asize,rex,ilen);const imm=this.fetchS(ilen);
   const a=this.rmRead(dsize,R),aLo=this._exLo,aHi=this._exHi,mod=Math.pow(2,8*dsize);
   const sa=dsize===8?a:(a>=mod/2?a-mod:a),res=sa*imm;
   if(dsize===8){const m64=(1n<<64n)-1n;
    const ba=BigInt(aLo)+(BigInt(aHi)<<32n);
    const sgn=x=>x>=(1n<<63n)?x-(1n<<64n):x;
    const br=(sgn(ba)*BigInt(imm))&m64;
    this._exLo=Number(br&0xFFFFFFFFn);this._exHi=Number(br>>32n);this._exFlag=true;}
   this.setReg(this._r,dsize,res,R);this.setSZP(res,dsize);return;}
  if(op>=0x70&&op<=0x7F){const rel=this.fetchS(1);
   if(this.cond(op&0xF))this.rip=wrap(this.rip+rel,ripMod);
   return;}
  if(op===0x80||op===0x81||op===0x83){
   const sz=op===0x80?1:dsize;
   const ilen=(op===0x80||op===0x83)?1:(dsize>=4?4:2);
   this.decodeRM(asize,rex,ilen);const sub=this._r&7;
   let imm=this.fetch(ilen);
   if(op===0x83&&imm>=128)imm-=256;
   const av=this.rmRead(sz,R),aLo=this._exLo,aHi=this._exHi;
   const res=this.alu(sub,av,imm,sz,aLo,aHi,lo32(imm),hi32(imm));
   if(sub!==7)this.rmWrite(sz,res,R);
   return;}
  if(op===0x84||op===0x85){const sz=op===0x84?1:dsize;
   this.decodeRM(asize,rex);
   const av=this.rmRead(sz,R),aLo=this._exLo,aHi=this._exHi;
   const bv=this.getReg(this._r,sz,R),bLo=this._exLo,bHi=this._exHi;
   this.alu(4,av,bv,sz,aLo,aHi,bLo,bHi);return;}
  if(op===0x86||op===0x87){const sz=op===0x86?1:dsize;
   this.decodeRM(asize,rex);
   const a=this.rmRead(sz,R),aLo=this._exLo,aHi=this._exHi;
   const b2=this.getReg(this._r,sz,R),bLo=this._exLo,bHi=this._exHi;
   this._exLo=bLo;this._exHi=bHi;this._exFlag=sz===8;
   this.rmWrite(sz,b2,R);
   this._exLo=aLo;this._exHi=aHi;this._exFlag=sz===8;
   this.setReg(this._r,sz,a,R);return;}
  if(op===0x88||op===0x89||op===0x8A||op===0x8B){
   const sz=(op===0x88||op===0x8A)?1:dsize;
   this.decodeRM(asize,rex);
   if(op===0x88||op===0x89)this.rmWrite(sz,this.getReg(this._r,sz,R),R);
   else this.setReg(this._r,sz,this.rmRead(sz,R),R);
   return;}
  if(op===0x8C){this.decodeRM(asize,rex);
   const idx=this._r&7;this.rmWrite(2,idx<6?this.seg[idx]:0,R);return;}
  if(op===0x8E){this.decodeRM(asize,rex);
   const idx=this._r&7,sel=this.rmRead(2,R);
   if(idx<6){this.seg[idx]=sel;
    this.segBase[idx]=this.mode===16?sel*16:0;}
   return;}
  if(op===0x8D){this.decodeRM(asize,rex);
   this.setReg(this._r,dsize,this._v-this.segBase[SEG_DS],R);return;}
  if(op===0x8F){this.decodeRM(asize,rex);
   this.rmWrite(dsize,this.pop(),R);return;}
  if(op===0x90)return;
  if(op>=0x91&&op<=0x97){const i=(op&7)+((rex&1)?8:0);
   const a=this.getReg(RAX,dsize,R),aLo=this._exLo,aHi=this._exHi;
   const bv=this.getReg(i,dsize,R),bLo=this._exLo,bHi=this._exHi;
   this._exLo=bLo;this._exHi=bHi;this._exFlag=dsize===8;
   this.setReg(RAX,dsize,bv,R);
   this._exLo=aLo;this._exHi=aHi;this._exFlag=dsize===8;
   this.setReg(i,dsize,a,R);return;}
  if(op===0x98){
   if(dsize===2){const v=this.getReg(RAX,1,R);
    this.setReg(RAX,2,v-(v>=128?256:0),R);}
   else if(dsize===4){const v=this.getReg(RAX,2,R);
    this.setReg(RAX,4,v-(v>=32768?65536:0),R);}
   else{const v=this.getReg(RAX,4,R);
    this.setReg(RAX,8,v-(v>=2147483648?M32:0),R);}
   return;}
  if(op===0x99){const v=this.getReg(RAX,dsize,R);
   this.setReg(RDX,dsize,(dsize===8?v<0:v>=Math.pow(2,8*dsize-1))?-1:0,R);return;}
  if(op===0x9C){this.push(this.rflags);return;}
  if(op===0x9D){this.rflags=(this.pop()&0x3F7FD5)|2;return;}
  if(op>=0xA0&&op<=0xA3){const sz=(op===0xA0||op===0xA2)?1:dsize;
   const addr=this.fetch(asize);
   if(op===0xA0||op===0xA1)this.setReg(RAX,sz,this.rd(this.segBase[SEG_DS]+addr,sz),R);
   else this.wr(this.segBase[SEG_DS]+addr,this.getReg(RAX,sz,R),sz);
   return;}
  if(op===0xA4||op===0xA5||op===0xAA||op===0xAB||op===0xAC||op===0xAD||op===0xAE||op===0xAF){
   this.stringOp(op,dsize,asize,rep,repne);return;}
  if(op===0xA8||op===0xA9){const sz=op===0xA8?1:dsize;
   const imm=this.fetchS(Math.min(sz,4));
   const av=this.getReg(RAX,sz,R),aLo=this._exLo,aHi=this._exHi;
   this.alu(4,av,imm,sz,aLo,aHi,lo32(imm),hi32(imm));return;}
  if(op>=0xB0&&op<=0xB7){
   this.setReg((op&7)+((rex&1)?8:0),1,this.fetch(1),R);return;}
  if(op>=0xB8&&op<=0xBF){
   this.setReg((op&7)+((rex&1)?8:0),dsize,this.fetch(dsize),R);return;}
  if(op===0xC0||op===0xC1||op===0xD0||op===0xD1||op===0xD2||op===0xD3){
   const sz=(op===0xC0||op===0xD0||op===0xD2)?1:dsize;
   this.decodeRM(asize,rex,(op===0xC0||op===0xC1)?1:0);
   const sub=this._r&7;
   let cnt=(op===0xC0||op===0xC1)?this.fetch(1):
    (op===0xD0||op===0xD1)?1:this.getReg(RCX,1,R);
   cnt&=this.mode===64?63:31;
   const val=this.rmRead(sz,R),vLo=this._exLo,vHi=this._exHi;
   if(cnt)this.rmWrite(sz,this.shiftOp(sub,val,cnt,sz,vLo,vHi),R);
   return;}
  if(op===0xC2||op===0xC3){const imm=op===0xC2?this.fetch(2):0;
   this.rip=this.pop();
   if(imm)this.setFull(RSP,norm64(this.reg[RSP]+imm));
   return;}
  if(op===0xC6||op===0xC7){const sz=op===0xC6?1:dsize;
   const ilen=sz<8?sz:4;
   this.decodeRM(asize,rex,ilen);let imm=this.fetch(ilen);
   if(sz===8&&imm>=2147483648)imm-=M32;
   this.rmWrite(sz,imm,R);return;}
  if(op===0xC8){this.fetch(2);this.fetch(1);
   this.push(this.getReg(RBP,8));this.setFull(RBP,this.reg[RSP]);return;}
  if(op===0xC9){this.setFull(RSP,this.reg[RBP]);this.setReg(RBP,8,this.pop());return;}
  if(op===0xCC)throw new Stop('INT3 at 0x'+pc0.toString(16));
  if(op===0xCD){const num=this.fetch(1);
   if(this.mode===16)this.biosInt(num);
   else throw new Stop('INT 0x'+num.toString(16)+' in '+this.mode+'b mode at 0x'+pc0.toString(16));
   return;}
  if(op===0xCF){this.rip=this.pop();
   this.seg[SEG_CS]=this.pop();
   this.rflags=(this.pop()&0x3F7FD5)|2;return;}
  if(op>=0xE0&&op<=0xE3){const rel=this.fetchS(1);
   if(op!==0xE3){
    const mask=this.mode===64?M64:this.mode===32?M32:65536;
    this.setFull(RCX,wrap(this.reg[RCX]-1,mask));}
   const cmask=asize===2?65536:asize===4?M32:M64;
   let take=(this.reg[RCX]%cmask)!==0;
   if(op===0xE3)take=!take;
   if(op===0xE0)take=take&&!(this.rflags&ZF);
   if(op===0xE1)take=take&&!!(this.rflags&ZF);
   if(take)this.rip=wrap(this.rip+rel,this.mode===64?M64:M32);
   return;}
  if(op===0xE4||op===0xE5||op===0xE6||op===0xE7||op===0xEC||op===0xED||op===0xEE||op===0xEF){
   const sz=(op===0xE4||op===0xE6||op===0xEC||op===0xEE)?1:dsize;
   const port=(op>=0xE4&&op<=0xE7)?this.fetch(1):this.getReg(RDX,2);
   if(op===0xE4||op===0xE5||op===0xEC||op===0xED)
    this.setReg(RAX,sz,this.portIn(port,sz),R);
   else this.portOut(port,this.getReg(RAX,sz,R),sz);
   return;}
  if(op===0xE8){const rel=this.fetchS(this.mode!==16?4:2);
   this.push(this.rip);
   this.rip=wrap(this.rip+rel,ripMod);return;}
  if(op===0xE9){const rel=this.fetchS(this.mode!==16?4:2);
   this.rip=wrap(this.rip+rel,ripMod);return;}
  if(op===0xEA){let off,sel;
   if(this.mode===16){off=this.fetch(2);sel=this.fetch(2);}
   else{off=this.fetch(4);sel=this.fetch(2);}
   this.farJump(sel,off,pc0);return;}
  if(op===0xEB){const rel=this.fetchS(1);
   this.rip=wrap(this.rip+rel,ripMod);return;}
  if(op===0xF4){
   if(this.rflags&IF){this.ticks++;
    if(this.mode===64&&!(this.picMask[0]&1)&&this.deliverIrq(0))return;}
   throw new Stop('HLT at '+this.mode+'b 0x'+pc0.toString(16));}
  if(op===0xF5){this.rflags^=CF;return;}
  if(op===0xF6||op===0xF7){const sz=op===0xF6?1:dsize;
   this.decodeRM(asize,rex);const sub=this._r&7;
   if(sub===0&&this._k===1&&this._ripRel)this._v+=sz;
   const val=this.rmRead(sz,R),vLo=this._exLo,vHi=this._exHi;
   if(sub===0){const imm=this.fetch(sz);
    this.alu(4,val,imm,sz,vLo,vHi,lo32(imm),hi32(imm));return;}
   if(sub===2){if(sz===8){this._exLo=(~vLo)>>>0;this._exHi=(~vHi)>>>0;this._exFlag=true;}
    this.rmWrite(sz,sz===8?join64((~vLo)>>>0,(~vHi)>>>0):~val,R);return;}
   if(sub===3){const res=this.alu(5,0,val,sz,0,0,vLo,vHi);
    this.rmWrite(sz,res,R);if(val)this.rflags|=CF;return;}
   if(sub===4||sub===5){const a=this.getReg(RAX,sz,R),aLo=this._exLo,aHi=this._exHi;
    let lo,hi;
    if(sz===8||sz===4){ /* exact via BigInt (rare vs imul low) */
     const mask=(1n<<BigInt(8*sz))-1n;
     let ba=sz===8?(BigInt(aLo)+(BigInt(aHi)<<32n)):(BigInt(Math.trunc(a))&mask);
     let bv=sz===8?(BigInt(vLo)+(BigInt(vHi)<<32n)):(BigInt(Math.trunc(val))&mask);
     if(sub===5){const mod=1n<<BigInt(8*sz),half=1n<<BigInt(8*sz-1);
      if(ba>=half)ba-=mod;if(bv>=half)bv-=mod;}
     const res=ba*bv;
     const sgn=x=>Number(x>=(1n<<BigInt(8*sz-1))?x-(1n<<BigInt(8*sz)):x);
     lo=sgn(res&mask);hi=sgn((res>>BigInt(8*sz))&mask);
     if(sz===8){this._mulLo=Number(res&mask&0xFFFFFFFFn);
      this._mulHi=Number((res&mask)>>32n);
      const hr=(res>>64n)&mask;
      this._mulHiLo=Number(hr&0xFFFFFFFFn);this._mulHiHi=Number(hr>>32n);}
     this.setSZP(lo,sz);}
    else{let sa=a,sb=val;const mod=Math.pow(2,8*sz);
     if(sub===5){if(sa>=mod/2)sa-=mod;if(sb>=mod/2)sb-=mod;}
     const res=sa*sb;lo=((res%mod)+mod)%mod;hi=Math.floor(res/mod);
     this.setSZP(res,sz);}
    if(sz===1)this.setReg(RAX,2,lo,R);
    else if(sz===8){
     this._exLo=this._mulLo;this._exHi=this._mulHi;this._exFlag=true;
     this.setReg(RAX,sz,lo,R);
     this._exLo=this._mulHiLo;this._exHi=this._mulHiHi;this._exFlag=true;
     this.setReg(RDX,sz,hi,R);}
    else{this.setReg(RAX,sz,lo,R);this.setReg(RDX,sz,hi,R);}
    return;}
   if(sub===6||sub===7){
    if(val===0)throw new Stop('divide by zero at 0x'+pc0.toString(16));
    if(sz===1){const dvd=this.getReg(RAX,2,R);let q,rem;
     if(sub===7){const sd=dvd>=32768?dvd-65536:dvd,sv=val>=128?val-256:val;
      q=Math.trunc(sd/sv);rem=sd-q*sv;}
     else{q=Math.floor(dvd/val);rem=dvd%val;}
     this.setFull(RAX,(this.reg[RAX]-(this.reg[RAX]%65536))+(((rem&255)<<8)|(q&255)));}
    else{ /* BigInt exact for 32/64 div */
     const bits=BigInt(8*sz),mask=(1n<<bits)-1n;
     const dxv=this.getReg(RDX,sz,R),dxLo=this._exLo,dxHi=this._exHi;
     const axv=this.getReg(RAX,sz,R),axLo=this._exLo,axHi=this._exHi;
     let dvd=sz===8?(((BigInt(dxLo)+(BigInt(dxHi)<<32n))<<64n)|
       (BigInt(axLo)+(BigInt(axHi)<<32n))):
       (((BigInt(Math.trunc(dxv))&mask)<<bits)|(BigInt(Math.trunc(axv))&mask));
     let sv=sz===8?(BigInt(vLo)+(BigInt(vHi)<<32n)):(BigInt(Math.trunc(val))&mask);
     if(sub===7){const mod=1n<<(bits*2n),half=1n<<(bits*2n-1n);
      if(dvd>=half)dvd-=mod;
      if(sv>=(1n<<(bits-1n)))sv-=(1n<<bits);}
     const q=dvd/sv,rem=dvd-q*sv;
     const sgn=x=>{x&=mask;return Number(x>=(1n<<(bits-1n))?x-(1n<<bits):x);};
     if(sz===8){const qq=q&mask,rr=((rem% (mask+1n))+(mask+1n))%(mask+1n);
      this._exLo=Number(qq&0xFFFFFFFFn);this._exHi=Number(qq>>32n);this._exFlag=true;
      this.setReg(RAX,sz,sgn(q),R);
      this._exLo=Number(rr&0xFFFFFFFFn);this._exHi=Number(rr>>32n);this._exFlag=true;
      this.setReg(RDX,sz,sgn(rem),R);}
     else{this.setReg(RAX,sz,sgn(q),R);this.setReg(RDX,sz,sgn(rem),R);}}
    return;}
   throw new Stop('unsupported F6/F7 sub '+sub+' at 0x'+pc0.toString(16));}
  if(op===0xF8){this.rflags&=~CF;return;}
  if(op===0xF9){this.rflags|=CF;return;}
  if(op===0xFA){this.rflags&=~IF;return;}
  if(op===0xFB){this.rflags|=IF;return;}
  if(op===0xFC){this.rflags&=~DF;return;}
  if(op===0xFD){this.rflags|=DF;return;}
  if(op===0xFE||op===0xFF){const sz=op===0xFE?1:dsize;
   this.decodeRM(asize,rex);const sub=this._r&7;
   if(sub===0||sub===1){const cf=this.rflags&CF;
    const av=this.rmRead(sz,R),aLo=this._exLo,aHi=this._exHi;
    const res=this.alu(sub===0?0:5,av,1,sz,aLo,aHi,1,0);
    this.rflags=(this.rflags&~CF)|cf;
    this.rmWrite(sz,res,R);return;}
   if(op===0xFF&&sub===2){
    const target=this.rmRead(this.mode===64?8:sz,R);
    this.push(this.rip);this.rip=target;return;}
   if(op===0xFF&&sub===4){
    this.rip=this.rmRead(this.mode===64?8:sz,R);return;}
   if(op===0xFF&&(sub===3||sub===5)){
    const addr=this._v,osz=this.mode!==16?4:2;
    const off=this.rd(addr,osz),sel=this.rd(addr+osz,2);
    if(sub===3){this.push(this.seg[SEG_CS]);this.push(this.rip);}
    this.farJump(sel,off,pc0);return;}
   if(op===0xFF&&sub===6){this.push(this.rmRead(sz,R));return;}
   throw new Stop('unsupported FE/FF sub '+sub+' at 0x'+pc0.toString(16));}
  throw new Stop('unsupported opcode '+op.toString(16)+' at '+this.mode+'b 0x'+pc0.toString(16));
 }

 farJump(sel,off,pc0){
  this.seg[SEG_CS]=sel;
  if(this.mode===16&&(this.cr[0]&1)){
   const desc=this.physReadBytes(this.gdtr[0]+sel,8);
   const db=(desc[6]>>6)&1,L=(desc[6]>>5)&1;
   this.mode=L?64:db?32:16;this.segBase[SEG_CS]=0;}
  else if(this.mode===32){
   const desc=this.physReadBytes(this.gdtr[0]+sel,8);
   if((desc[6]>>5)&1)this.mode=64;
   this.segBase[SEG_CS]=0;}
  else this.segBase[SEG_CS]=this.mode===16?sel*16:0;
  this.rip=off;}
 stringOp(op,dsize,asize,rep,repne){
  const sz=(op===0xA4||op===0xAA||op===0xAC||op===0xAE)?1:dsize;
  const step=(this.rflags&DF)?-sz:sz;
  const mask=asize===8?M64:Math.pow(2,8*asize);
  const count=(rep||repne)?(this.reg[RCX]%mask):1;
  if(rep&&step>0&&(op===0xA4||op===0xA5)&&count){
   const src=this.segBase[SEG_DS]+this.reg[RSI];
   const dst=this.segBase[SEG_ES]+this.reg[RDI];
   this.physCopy(dst,src,count*sz);
   this.setFull(RSI,(this.reg[RSI]+count*sz)%mask);
   this.setFull(RDI,(this.reg[RDI]+count*sz)%mask);
   this.setFull(RCX,0);return;}
  if(rep&&step>0&&(op===0xAA||op===0xAB)&&count){
   const val=this.getReg(RAX,sz,false);
   const pat=new Uint8Array(sz);
   for(let i=0;i<sz;i++)pat[i]=Math.floor(val/Math.pow(2,8*i))&255;
   this.physFill(this.segBase[SEG_ES]+this.reg[RDI],pat,count*sz);
   this.setFull(RDI,(this.reg[RDI]+count*sz)%mask);
   this.setFull(RCX,0);return;}
  let n=0;
  while(n<count){
   if(op===0xA4||op===0xA5){
    this.wr(this.segBase[SEG_ES]+this.reg[RDI],
     this.rd(this.segBase[SEG_DS]+this.reg[RSI],sz),sz);
    this.setFull(RSI,wrap(this.reg[RSI]+step,mask));
    this.setFull(RDI,wrap(this.reg[RDI]+step,mask));}
   else if(op===0xAA||op===0xAB){
    this.wr(this.segBase[SEG_ES]+this.reg[RDI],this.getReg(RAX,sz,false),sz);
    this.setFull(RDI,wrap(this.reg[RDI]+step,mask));}
   else if(op===0xAC||op===0xAD){
    this.setReg(RAX,sz,this.rd(this.segBase[SEG_DS]+this.reg[RSI],sz),false);
    this.setFull(RSI,wrap(this.reg[RSI]+step,mask));}
   else{ /* scas */
    const av=this.getReg(RAX,sz,false),aLo=this._exLo,aHi=this._exHi;
    const bv=this.rd(this.segBase[SEG_ES]+this.reg[RDI],sz),bLo=this._exLo,bHi=this._exHi;
    this.alu(7,av,bv,sz,aLo,aHi,bLo,bHi);
    this.setFull(RDI,wrap(this.reg[RDI]+step,mask));}
   n++;
   if(rep||repne){
    this.setFull(RCX,wrap(this.reg[RCX]-1,mask));
    if(op===0xAE||op===0xAF){
     if(rep&&!(this.rflags&ZF))break;
     if(repne&&(this.rflags&ZF))break;}}}
  if(rep||repne)this.setFull(RCX,this.reg[RCX]%mask);}
 sse(op2,op66,rep,repne,asize,rex,pc0){
  this.decodeRM(asize,rex);
  const r=this._r,k=this._k,v=this._v,R=rex!==0;
  const xmm=this.xmm,xdv=this._xmmDV,tmp=this._tmp128,tdv=this._tmpDV;
  const out=this._tmpB,odv=this._tmpBDV;
  const rd128=()=>{ /* snapshot source into tmp */
   if(k===0)tmp.set(xmm.subarray(v*16,v*16+16));
   else if(v+16<=this.ramLen)tmp.set(this.ram.subarray(v,v+16));
   else tmp.set(this.physReadBytes(v,16));
   return tmp;};
  const wr128=(data)=>{
   if(k===0)xmm.set(data.subarray(0,16),v*16);
   else this.physWriteBytes(v,data.subarray(0,16));};
  if(op2===0x10||op2===0x28||op2===0x6F){
   if(k===1&&v+16<=this.ramLen)xmm.set(this.ram.subarray(v,v+16),r*16);
   else if(k===0)xmm.set(xmm.subarray(v*16,v*16+16),r*16);
   else xmm.set(rd128(),r*16);
   return;}
  if(op2===0x11||op2===0x29||op2===0x7F){
   if(k===1&&v+16<=this.ramLen)this.ram.set(xmm.subarray(r*16,r*16+16),v);
   else if(k===1&&v>=FB_ADDR&&v+16<=FB_ADDR+this.fb.length)
    this.fb.set(xmm.subarray(r*16,r*16+16),v-FB_ADDR);
   else if(k===0)xmm.set(xmm.subarray(r*16,r*16+16),v*16);
   else wr128(xmm.subarray(r*16,r*16+16));
   return;}
  if(op2===0xEF||op2===0x57){rd128();
   for(let i=0;i<16;i++)xmm[r*16+i]^=tmp[i];return;}
  if(op2===0x58||op2===0x59||op2===0x5C||op2===0x5E||op2===0x5F||op2===0xFE){
   rd128();const dbl=repne;
   const a=dbl?xdv.getFloat64(r*16,true):xdv.getFloat32(r*16,true);
   const b=dbl?tdv.getFloat64(0,true):tdv.getFloat32(0,true);
   let res;
   if(op2===0x58)res=a+b;else if(op2===0x59)res=a*b;
   else if(op2===0x5C||op2===0xFE)res=a-b;
   else if(op2===0x5E)res=b?a/b:Infinity;
   else res=Math.max(a,b);
   if(dbl)xdv.setFloat64(r*16,res,true);else xdv.setFloat32(r*16,res,true);
   return;}
  if(op2===0x2A){const sz=(rex&8)?8:4;
   let val=this.rmRead(sz,R);
   if(val>=Math.pow(2,8*sz-1))val-=Math.pow(2,8*sz);
   if(repne)xdv.setFloat64(r*16,val,true);
   else xdv.setFloat32(r*16,val,true);
   return;}
  if(op2===0x2C||op2===0x2D){rd128();
   const f=repne?tdv.getFloat64(0,true):tdv.getFloat32(0,true);
   this.setReg(r,(rex&8)?8:4,Math.trunc(f),R);return;}
  if(op2===0xC6){this.fetch(1);return;}
  if(op2===0x6E){const sz=(rex&8)?8:4;
   const val=this.rmRead(sz,R);
   xdv.setUint32(r*16,lo32(val),true);
   xdv.setUint32(r*16+4,sz===8?hi32(val):0,true);
   xdv.setUint32(r*16+8,0,true);xdv.setUint32(r*16+12,0,true);
   return;}
  if(op2===0x7E||op2===0xD6){
   const sz=((rex&8)||op2===0xD6)?8:4;
   const val=join64(xdv.getUint32(r*16,true),xdv.getUint32(r*16+4,true));
   this.rmWrite(sz,val,R);return;}
  if(op2===0x12||op2===0x16){const half=op2===0x12?0:8;rd128();
   xmm.set(tmp.subarray(0,8),r*16+half);return;}
  if(op2===0x13||op2===0x17){const half=op2===0x13?0:8;
   if(k===1)this.physWriteBytes(v,xmm.subarray(r*16+half,r*16+half+8));
   return;}
  if(op2===0x54||op2===0x55||op2===0x56||op2===0xDB||op2===0xDF){rd128();
   for(let i=0;i<16;i++){const a=xmm[r*16+i],b=tmp[i];
    xmm[r*16+i]=(op2===0x54||op2===0xDB)?(a&b):
     op2===0x55?((~a)&b):(a|b);}
   return;}
  if(op2===0x51){rd128();
   if(repne){const f=tdv.getFloat64(0,true);
    xdv.setFloat64(r*16,f>=0?Math.sqrt(f):NaN,true);}
   else{const f=tdv.getFloat32(0,true);
    xdv.setFloat32(r*16,f>=0?Math.sqrt(f):NaN,true);}
   return;}
  if(op2===0x5A){rd128();
   if(rep)xdv.setFloat64(r*16,tdv.getFloat32(0,true),true);
   else if(repne)xdv.setFloat32(r*16,tdv.getFloat64(0,true),true);
   return;}
  if(op2===0x2E||op2===0x2F){rd128();
   const a=op66?xdv.getFloat64(r*16,true):xdv.getFloat32(r*16,true);
   const b=op66?tdv.getFloat64(0,true):tdv.getFloat32(0,true);
   this.rflags&=~(CF|ZF|PF|SF|OF|AF);
   if(Number.isNaN(a)||Number.isNaN(b))this.rflags|=ZF|PF|CF;
   else if(a<b)this.rflags|=CF;
   else if(a===b)this.rflags|=ZF;
   return;}
  if(op2===0x14||op2===0x15)return;
  if(op2===0xE7||op2===0xF7){wr128(xmm.subarray(r*16,r*16+16));return;}
  if(op2===0x50){let val=0;
   if(op66)val=((xmm[r*16+7]>>7)&1)|(((xmm[r*16+15]>>7)&1)<<1);
   else for(let i=0;i<4;i++)val|=((xmm[r*16+4*i+3]>>7)&1)<<i;
   this.setReg(r,4,val,R);return;}
  if(op2===0xD7){let val=0;
   for(let i=0;i<16;i++)val|=((xmm[r*16+i]>>7)&1)<<i;
   this.setReg(r,4,val,R);return;}
  /* integer lane ops */
  rd128();
  const lane=(dv,arr,i,sz)=>sz===1?arr[i]:sz===2?dv.getUint16(i,true):
   sz===4?dv.getUint32(i,true):join64(dv.getUint32(i,true),dv.getUint32(i+4,true));
  const lanesA=(sz)=>{const o=[];for(let i=0;i<16;i+=sz)o.push(lane(xdv,xmm,r*16+i,sz));return o;};
  const lanesB=(sz)=>{const o=[];for(let i=0;i<16;i+=sz)o.push(lane(tdv,tmp,i,sz));return o;};
  const pack=(vals,sz,destIdx)=>{
   for(let j=0;j<vals.length;j++){const i=j*sz,mod=Math.pow(2,8*sz);
    const val=sz===8?vals[j]:((vals[j]%mod)+mod)%mod;
    if(sz===1)out[i]=val&255;
    else if(sz===2)odv.setUint16(i,val,true);
    else if(sz===4)odv.setUint32(i,val,true);
    else{odv.setUint32(i,lo32(val),true);odv.setUint32(i+4,hi32(val),true);}}
   xmm.set(out,destIdx*16);};
  if(op2===0x6C||op2===0x6D){
   const la=lanesA(8),lb=lanesB(8);
   pack(op2===0x6C?[la[0],lb[0]]:[la[1],lb[1]],8,r);return;}
  if(op2>=0x60&&op2<=0x6B){
   const sz={0x60:1,0x61:2,0x62:4,0x68:1,0x69:2,0x6A:4}[op2]||2;
   const la=lanesA(sz),lb=lanesB(sz),half=la.length/2;
   const hi=(op2===0x68||op2===0x69||op2===0x6A);
   const sa=hi?la.slice(half):la.slice(0,half);
   const sb=hi?lb.slice(half):lb.slice(0,half);
   const res=[];for(let i=0;i<sa.length;i++){res.push(sa[i]);res.push(sb[i]);}
   pack(res.slice(0,16/sz),sz,r);return;}
  if(op2===0x70){const imm=this.fetch(1),lb=lanesB(4);
   pack([0,1,2,3].map(i=>lb[(imm>>(2*i))&3]),4,r);return;}
  if(op2===0x71||op2===0x72||op2===0x73){
   const imm=this.fetch(1),sub=r&7;
   const sz=op2===0x71?2:op2===0x72?4:8;
   let vals=k===0?(()=>{const o=[];
     for(let i=0;i<16;i+=sz)o.push(lane(xdv,xmm,v*16+i,sz));return o;})():lanesB(sz);
   const mod=Math.pow(2,8*sz);
   if(sub===2)vals=vals.map(x=>Math.floor(x/Math.pow(2,Math.min(imm,8*sz+1))));
   else if(sub===4)vals=vals.map(x=>{
    const sx=x>=mod/2?x-mod:x;
    return Math.floor(sx/Math.pow(2,Math.min(imm,8*sz+1)));});
   else if(sub===6)vals=vals.map(x=>x*Math.pow(2,imm));
   pack(vals,sz,k===0?v:r);return;}
  if(LANE_SZ[op2]!==undefined){
   const sz=LANE_SZ[op2],la=lanesA(sz),lb=lanesB(sz),mask=Math.pow(2,8*sz)-1;
   let res;
   if(op2===0x74||op2===0x75||op2===0x76)res=la.map((x,i)=>x===lb[i]?mask:0);
   else if(op2===0xFC||op2===0xFD||op2===0xFE||op2===0xF8||op2===0xF9||op2===0xFA||op2===0xFB)
    res=la.map((x,i)=>x-lb[i]);
   else if(op2===0xE4||op2===0xF5)res=la.map((x,i)=>(x&0xFFFF)*(lb[i]&0xFFFF));
   else if(op2===0xE5)res=la.map((x,i)=>Math.floor(x*lb[i]/65536));
   else res=la.map((x,i)=>x+lb[i]);
   pack(res,sz,r);return;}
  if(op2===0xD1||op2===0xD2||op2===0xD3||op2===0xE1||op2===0xE2||op2===0xF1||op2===0xF2||op2===0xF3){
   const sz={0xD1:2,0xD2:4,0xD3:8,0xE1:2,0xE2:4,0xF1:2,0xF2:4,0xF3:8}[op2];
   const cnt=tdv.getUint32(0,true)+tdv.getUint32(4,true)*M32;
   const mod=Math.pow(2,8*sz);let vals=lanesA(sz);
   if(op2===0xD1||op2===0xD2||op2===0xD3)
    vals=vals.map(x=>cnt<8*sz?Math.floor(x/Math.pow(2,cnt)):0);
   else if(op2===0xE1||op2===0xE2)
    vals=vals.map(x=>{const sx=x>=mod/2?x-mod:x;
     return Math.floor(sx/Math.pow(2,Math.min(cnt,8*sz+1)));});
   else vals=vals.map(x=>x*Math.pow(2,Math.min(cnt,64)));
   pack(vals,sz,r);return;}
  throw new Stop('unsupported SSE 0f '+op2.toString(16)+' at 0x'+pc0.toString(16));}
 state(){const names=['rax','rcx','rdx','rbx','rsp','rbp','rsi','rdi',
   'r8','r9','r10','r11','r12','r13','r14','r15'];
  const regs={};names.forEach((n,i)=>{
   const lo=this._sv[i]?this._regLo[i]:lo32(this.reg[i]);
   const hi=this._sv[i]?this._regHi[i]:hi32(this.reg[i]);
   regs[n]='0x'+(hi?hi.toString(16)+lo.toString(16).padStart(8,'0'):lo.toString(16));});
  return{mode:this.mode,rip:'0x'+Math.trunc(this.rip).toString(16),
   insns:this.insns,stop:this.stopReason,ticks:this.ticks,regs:regs,
   serialBytes:this._serial.length};}
}
const DEVICE_MAP=[
 ['CPU x86 16/32/64 subset','core','IMPLEMENTED (subset)'],
 ['RAM 64MiB default','memory','IMPLEMENTED'],
 ['COM1 serial','0x3F8','IMPLEMENTED'],['COM2-4 serial','0x2F8/0x3E8/0x2E8','IMPLEMENTED (buffered)'],
 ['LPT1 parallel','0x378','IMPLEMENTED (capture buffer)'],
 ['PS/2 keyboard+mouse','0x60/0x64','IMPLEMENTED (queues)'],
 ['VGA/VESA framebuffer','int10 + 0xFD000000','IMPLEMENTED (1280x1024x32 max)'],
 ['ATA primary disk','0x1F0','IMPLEMENTED (PIO LBA28 R/W/IDENTIFY)'],
 ['e1000 NIC + virtual LAN','PCI 00:03.0 BAR 0xFEBC0000','IMPLEMENTED (DHCP/ARP/ICMP/DNS/HTTP; no NAT in JS)'],
 ['PIT/RTC/PIC','0x40/0x70/0x20','PARTIAL'],['PCI bus','0xCF8/0xCFC','IMPLEMENTED (7 devices)'],
 ['APIC/IOAPIC/USB/audio/ACPI','stubs','STUB']];
const api={Machine:Machine,E1000:E1000,Stop:Stop,DEVICE_MAP:DEVICE_MAP,
 PCI_DEVICES:PCI_DEVICES,FB_ADDR:FB_ADDR,MODES:MODES};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
if(typeof window!=='undefined')window.AIOSMachine=Machine;
global.AIOSMachine=Machine;global.AIOSVComputer=api;
})(typeof globalThis!=='undefined'?globalThis:this);
