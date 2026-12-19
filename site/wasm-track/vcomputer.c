/* AIOS VComputer — native C port of vcomputer.js (itself a port of
 * vcomputer.py + e1000.py + devices.py). x86 16/32/64 emulator subset
 * with virtual devices, built to host AIOS. Freestanding: no libc in
 * core, compiles native (gcc/clang) and wasm32 (clang -nostdlib).
 * Native u64 registers replace the JS lo/hi shadow pairs + BigInt.
 *
 * Host API (wasm exports / native):
 *   vc_init(vesa_w, vesa_h)        reset machine
 *   vc_ram_ptr()                   write guest image at +0x7c00
 *   vc_disk_ptr(), vc_set_disk_len(n)
 *   vc_run(budget) -> reason code  0=budget exhausted, else stop
 *   vc_serial_ptr/len, vc_fb_ptr/w/h, vc_insns_lo/hi, vc_mode()
 *   vc_push_serial(byte), vc_push_key(scancode), vc_push_mouse(byte)
 *   vc_set_rtc(sec,min,hour,day,month,year)
 */
#include <stdint.h>
#include <stddef.h>

#define RAX 0
#define RCX 1
#define RDX 2
#define RBX 3
#define RSP 4
#define RBP 5
#define RSI 6
#define RDI 7
#define CF 1
#define PF 4
#define AF 16
#define ZF 64
#define SF 128
#define TF 256
#define IF 512
#define DF 1024
#define OF 2048
#define FB_ADDR 0xFD000000ULL
#define FB_W 1280
#define FB_H 1024
#define E1000_BAR 0xFEBC0000ULL
#ifndef AIOS_RAM_MB
#define AIOS_RAM_MB 256
#endif
#define RAM_SIZE ((uint32_t)AIOS_RAM_MB*1024u*1024u)
#define DISK_CAP (16u*1024u*1024u)
#define SERIAL_CAP (4u*1024u*1024u)
#define SEG_ES 0
#define SEG_CS 1
#define SEG_SS 2
#define SEG_DS 3

/* stop reasons */
enum { STOP_NONE=0, STOP_BUDGET=1, STOP_HLT=2, STOP_POWEROFF=3,
       STOP_UNSUPPORTED=4, STOP_DIVZERO=5, STOP_INT=6, STOP_UD2=7 };

static uint8_t ram[RAM_SIZE];
static uint8_t fb[FB_W*FB_H*4];
static uint8_t disk[DISK_CAP];
static uint32_t disk_len;
static uint8_t serial_out[SERIAL_CAP];
static uint32_t serial_len;      /* stored */
static uint64_t serial_total;    /* incl. dropped past cap */

static uint64_t reg_[16];
static uint8_t xmm[16*16];
static uint64_t rip;
static uint32_t rflags;
static int mode;                 /* 16/32/64 */
static uint16_t seg[6];
static uint64_t seg_base[6];
static uint64_t cr_[9];
static struct { uint32_t idx; uint64_t val; } msr[16];
static uint64_t gdtr_base, idtr_base;
static uint32_t gdtr_lim, idtr_lim;
static uint64_t insns, ticks;
static int stop_reason;
static uint64_t stop_pc; static uint32_t stop_op;
static int vesa_mode;            /* 0 = none */
static int vesa_max_w, vesa_max_h;
static int rtc_reg, port92_, ps2_cmd, ps2_cfg;
static uint8_t pic_mask[2];
static uint32_t irq12_count,irq12_fail;
static uint32_t pci_addr;
static int rtc_vals[10];         /* sec,min,hour,day,month,year stored BCD-ready */
static uint32_t apic_regs[0x400], ioapic_regs[0x100];
static uint8_t usb_regs[32], audio_regs[64];

/* small byte queues */
typedef struct { uint8_t buf[8192]; uint32_t head, tail; } Queue;
static Queue q_serial_in, q_kbd, q_mouse, q_com_in[4], q_nic_rx;
static void qpush(Queue*q,uint8_t v){ q->buf[q->tail&8191]=v; q->tail++; }
static uint8_t qpop(Queue*q){ return q->head<q->tail ? q->buf[q->head++&8191] : 0; }
static uint32_t qlen(Queue*q){ return q->tail-q->head; }

/* ATA */
static struct { uint32_t sec,lba,cmd,pos,status,err; uint8_t buf[256*512]; uint32_t buflen; } ata;

/* decode state */
static int d_r, d_k; static uint64_t d_v; static int d_rip_rel;

static const uint8_t parity_tab[256] = {
1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,
0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,
0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,
1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,
0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,
1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,
1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1,0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,
0,1,1,0,1,0,0,1,1,0,0,1,0,1,1,0,1,0,0,1,0,1,1,0,0,1,1,0,1,0,0,1};

/* freestanding mem helpers (also satisfy compiler-emitted calls) */
/* volatile pointers: stop compiler turning these loops into recursive
 * memset/memcpy calls (idiom recognition) */
void *memset(void*d,int c,size_t n){
  volatile uint8_t*p=d;
  if(n>=8&&(((uintptr_t)d)&7)==0){
    uint64_t w=(uint8_t)c; w|=w<<8; w|=w<<16; w|=w<<32;
    volatile uint64_t*pw=(volatile uint64_t*)d;
    size_t nw=n/8; while(nw--)*pw++=w;
    p=(volatile uint8_t*)pw; n&=7;
  }
  while(n--)*p++=(uint8_t)c; return d; }
void *memcpy(void*d,const void*s,size_t n){
  volatile uint8_t*p=d; const volatile uint8_t*q=s;
  if(n>=8&&(((uintptr_t)d|(uintptr_t)s)&7)==0){
    volatile uint64_t*pw=(volatile uint64_t*)d;
    const volatile uint64_t*qw=(const volatile uint64_t*)s;
    size_t nw=n/8; while(nw--)*pw++=*qw++;
    p=(volatile uint8_t*)pw; q=(const volatile uint8_t*)qw; n&=7;
  }
  while(n--)*p++=*q++; return d; }
void *memmove(void*d,const void*s,size_t n){
  volatile uint8_t*p=d; const volatile uint8_t*q=s;
  if((const void*)p<(const void*)q){ while(n--)*p++=*q++; }
  else { p+=n; q+=n; while(n--)*--p=*--q; } return d; }
static void mem_zero(void*d,size_t n){ memset(d,0,n); }
static int memcmp_(const void*a,const void*b,size_t n){
  const uint8_t*p=a,*q=b; while(n--){ if(*p!=*q)return *p-*q; p++;q++; } return 0; }

static inline __attribute__((always_inline)) uint64_t sz_mask(int sz){ return sz>=8?~0ULL:((1ULL<<(8*sz))-1); }

/* ---------------- memory ---------------- */
static inline __attribute__((always_inline)) uint64_t rd(uint64_t addr,int n);
static inline __attribute__((always_inline)) void wr(uint64_t addr,uint64_t val,int n);
static uint32_t nic_read(uint32_t off,int n);
static void nic_write(uint32_t off,uint32_t val,int n);

/* Fixed-size little-endian transfers: compilers can lower these to native
 * unaligned loads/stores or WASM memory instructions. Avoid the generic
 * volatile memcpy loop for scalar guest accesses. */
static inline __attribute__((always_inline)) uint64_t vc_load_le(const uint8_t *p,int n){
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
  if(n==2){uint16_t v; __builtin_memcpy(&v,p,2); return v;}
  if(n==4){uint32_t v; __builtin_memcpy(&v,p,4); return v;}
  if(n==8){uint64_t v; __builtin_memcpy(&v,p,8); return v;}
#endif
  if(n==1)return p[0];
  uint64_t v=0; for(int i=n-1;i>=0;i--)v=(v<<8)|p[i]; return v;
}
static inline __attribute__((always_inline)) void vc_store_le(uint8_t *p,uint64_t v,int n){
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
  if(n==2){uint16_t x=(uint16_t)v; __builtin_memcpy(p,&x,2); return;}
  if(n==4){uint32_t x=(uint32_t)v; __builtin_memcpy(p,&x,4); return;}
  if(n==8){__builtin_memcpy(p,&v,8); return;}
#endif
  if(n==1){p[0]=(uint8_t)v;return;}
  for(int i=0;i<n;i++){p[i]=(uint8_t)v;v>>=8;}
}
static inline __attribute__((always_inline)) uint64_t rd(uint64_t addr,int n){
  if(n<1||n>8||addr>UINT64_MAX-(uint64_t)(n-1))return 0;
  if(addr<=RAM_SIZE-(uint64_t)n){
    const uint8_t*r=ram+addr;
    return vc_load_le(r,n);
  }
  if(addr>=FB_ADDR && addr-FB_ADDR<=sizeof(fb)-(uint64_t)n){
    const uint8_t*r=fb+(addr-FB_ADDR);
    return vc_load_le(r,n);
  }
  if(addr>=E1000_BAR && addr<E1000_BAR+0x20000) return nic_read((uint32_t)(addr-E1000_BAR),n);
  if(addr>=0xFEE00000ULL && addr<0xFEE01000ULL)
    return apic_regs[(addr-0xFEE00000ULL)/4] & (uint32_t)sz_mask(n>4?4:n);
  if(addr>=0xFEC00000ULL && addr<0xFEC01000ULL)
    return ioapic_regs[(addr-0xFEC00000ULL)/16] & (uint32_t)sz_mask(n>4?4:n);
  uint64_t v=0;
  for(int i=n-1;i>=0;i--){ uint64_t a=addr+i; uint8_t b=0;
    if(a>=FB_ADDR&&a<FB_ADDR+sizeof(fb))b=fb[a-FB_ADDR];
    else if(a<RAM_SIZE)b=ram[a];
    else if(a>=E1000_BAR&&a<E1000_BAR+0x20000)b=(uint8_t)nic_read((uint32_t)(a-E1000_BAR),1);
    v=(v<<8)|b; }
  return v;
}
static inline __attribute__((always_inline)) void wr(uint64_t addr,uint64_t val,int n){
  if(n<1||n>8||addr>UINT64_MAX-(uint64_t)(n-1))return;
  if(addr<=RAM_SIZE-(uint64_t)n){
    uint8_t*r=ram+addr;
    vc_store_le(r,val,n); return;
  }
  if(addr>=FB_ADDR && addr-FB_ADDR<=sizeof(fb)-(uint64_t)n){
    uint8_t*r=fb+(addr-FB_ADDR);
    vc_store_le(r,val,n); return;
  }
  if(addr>=E1000_BAR && addr<E1000_BAR+0x20000){ nic_write((uint32_t)(addr-E1000_BAR),(uint32_t)val,n); return; }
  if(addr>=0xFEE00000ULL && addr<0xFEE01000ULL){ apic_regs[(addr-0xFEE00000ULL)/4]=(uint32_t)val; return; }
  if(addr>=0xFEC00000ULL && addr<0xFEC01000ULL){ ioapic_regs[(addr-0xFEC00000ULL)/16]=(uint32_t)val; return; }
  for(int i=0;i<n;i++){ uint64_t a=addr+i; uint8_t b=(uint8_t)val; val>>=8;
    if(a>=FB_ADDR&&a<FB_ADDR+sizeof(fb))fb[a-FB_ADDR]=b;
    else if(a<RAM_SIZE)ram[a]=b; }
}
static void phys_read(uint64_t addr,uint8_t*out,uint32_t n){
  if(addr+n<=RAM_SIZE){ memcpy(out,ram+addr,n); return; }
  if(addr>=FB_ADDR&&addr+n<=FB_ADDR+sizeof(fb)){ memcpy(out,fb+(addr-FB_ADDR),n); return; }
  for(uint32_t i=0;i<n;i++)out[i]=(uint8_t)rd(addr+i,1);
}
static void phys_write(uint64_t addr,const uint8_t*data,uint32_t n){
  if(addr+n<=RAM_SIZE){ memcpy(ram+addr,data,n); return; }
  if(addr>=FB_ADDR&&addr+n<=FB_ADDR+sizeof(fb)){ memcpy(fb+(addr-FB_ADDR),data,n); return; }
  for(uint32_t i=0;i<n;i++)wr(addr+i,data[i],1);
}
static void phys_copy(uint64_t dst,uint64_t src,uint64_t len){
  if(src+len<=RAM_SIZE&&dst+len<=RAM_SIZE){ memmove(ram+dst,ram+src,(size_t)len); return; }
  if(src+len<=RAM_SIZE&&dst>=FB_ADDR&&dst+len<=FB_ADDR+sizeof(fb)){
    memcpy(fb+(dst-FB_ADDR),ram+src,(size_t)len); return; }
  if(src>=FB_ADDR&&src+len<=FB_ADDR+sizeof(fb)&&dst+len<=RAM_SIZE){
    memcpy(ram+dst,fb+(src-FB_ADDR),(size_t)len); return; }
  if(src>=FB_ADDR&&dst>=FB_ADDR&&src+len<=FB_ADDR+sizeof(fb)&&dst+len<=FB_ADDR+sizeof(fb)){
    memmove(fb+(dst-FB_ADDR),fb+(src-FB_ADDR),(size_t)len); return; }
  for(uint64_t i=0;i<len;i++)wr(dst+i,rd(src+i,1),1);
}
static void phys_fill(uint64_t dst,const uint8_t*pat,int patlen,uint64_t len){
  uint8_t*arr=0; uint64_t o=0;
  if(dst+len<=RAM_SIZE){arr=ram;o=dst;}
  else if(dst>=FB_ADDR&&dst+len<=FB_ADDR+sizeof(fb)){arr=fb;o=dst-FB_ADDR;}
  if(arr){
    if(patlen==1){ memset(arr+o,pat[0],(size_t)len); return; }
    if(patlen==4){ uint32_t v; memcpy(&v,pat,4);
      uint32_t*p=(uint32_t*)(arr+o); uint64_t cnt=len/4;
      for(uint64_t i=0;i<cnt;i++)p[i]=v;
      for(uint64_t i=cnt*4;i<len;i++)arr[o+i]=pat[i&3];
      return; }
    for(uint64_t i=0;i<len;i++)arr[o+i]=pat[i%patlen];
    return;
  }
  for(uint64_t i=0;i<len;i++)wr(dst+i,pat[i%patlen],1);
}

/* ---------------- registers / flags ---------------- */
static inline __attribute__((always_inline)) uint64_t get_reg(int i,int sz,int rex){
  if(sz==1&&i>=4&&i<8&&!rex) return (reg_[i-4]>>8)&255;
  return reg_[i]&sz_mask(sz);
}
static inline __attribute__((always_inline)) void set_reg(int i,int sz,uint64_t val,int rex){
  if(sz==4){ reg_[i]=(uint32_t)val; return; }
  if(sz==8){ reg_[i]=val; return; }
  if(sz==1&&i>=4&&i<8&&!rex){ reg_[i-4]=(reg_[i-4]&~0xFF00ULL)|((val&255)<<8); return; }
  reg_[i]=(reg_[i]&~sz_mask(sz))|(val&sz_mask(sz));
}
static inline __attribute__((always_inline)) void push_val(uint64_t val,int sz){
  if(!sz)sz=mode==64?8:mode==32?4:2;
  if(mode==64)reg_[RSP]-=sz;
  else if(mode==32)reg_[RSP]=(uint32_t)(reg_[RSP]-sz);
  else reg_[RSP]=(uint16_t)(reg_[RSP]-sz);
  wr(seg_base[SEG_SS]+reg_[RSP],val,sz);
}
static inline __attribute__((always_inline)) uint64_t pop_val(int sz){
  if(!sz)sz=mode==64?8:mode==32?4:2;
  uint64_t v=rd(seg_base[SEG_SS]+reg_[RSP],sz);
  if(mode==64)reg_[RSP]+=sz;
  else if(mode==32)reg_[RSP]=(uint32_t)(reg_[RSP]+sz);
  else reg_[RSP]=(uint16_t)(reg_[RSP]+sz);
  return v;
}
static inline __attribute__((always_inline)) uint64_t set_szp(uint64_t res,int sz){
  res&=sz_mask(sz);
  rflags&=~(SF|ZF|PF);
  if(!res)rflags|=ZF;
  if(res&(1ULL<<(8*sz-1)))rflags|=SF;
  if(parity_tab[res&255])rflags|=PF;
  return res;
}
/* alu op: 0 add 1 or 2 adc 3 sbb 4 and 5 sub 6 xor 7 cmp */
static inline __attribute__((always_inline)) uint64_t alu(int op,uint64_t a,uint64_t b,int sz){
  uint64_t mask=sz_mask(sz), sign=1ULL<<(8*sz-1);
  a&=mask; b&=mask; uint64_t r=0;
  int cf=(rflags&CF)?1:0;
  if(op==0||op==2){
    uint64_t c=op==2?cf:0;
    r=a+b+c;
    rflags&=~(CF|OF|AF);
    if(sz==8 ? (r<a||(c&&r==a)) : (r>mask))rflags|=CF;
    if(((a^r)&(b^r))&sign)rflags|=OF;
    if((a^b^r)&16)rflags|=AF;
  }else if(op==5||op==7||op==3){
    uint64_t c=op==3?cf:0;
    r=a-b-c;
    rflags&=~(CF|OF|AF);
    if(a<b+c||(c&&b==mask))rflags|=CF;
    if(((a^b)&(a^r))&sign)rflags|=OF;
    if((a^b^r)&16)rflags|=AF;
  }else{
    rflags&=~(CF|OF|AF);
    r=op==1?(a|b):op==4?(a&b):(a^b);
  }
  return set_szp(r,sz);
}
static inline __attribute__((always_inline)) int cond_true(int c){
  uint32_t f=rflags;
  switch(c){
    case 0:return !!(f&OF); case 1:return !(f&OF);
    case 2:return !!(f&CF); case 3:return !(f&CF);
    case 4:return !!(f&ZF); case 5:return !(f&ZF);
    case 6:return !!(f&(CF|ZF)); case 7:return !(f&(CF|ZF));
    case 8:return !!(f&SF); case 9:return !(f&SF);
    case 10:return !!(f&PF); case 11:return !(f&PF);
    case 12:return !!(f&SF)!=!!(f&OF);
    case 13:return !!(f&SF)==!!(f&OF);
    case 14:return !!(f&ZF)||(!!(f&SF)!=!!(f&OF));
    default:return !(f&ZF)&&(!!(f&SF)==!!(f&OF));
  }
}
/* 64x64->128 multiply via limbs (no __int128 libcalls on wasm32) */
static void mul128(uint64_t a,uint64_t b,uint64_t*lo,uint64_t*hi){
  uint64_t al=a&0xFFFFFFFFULL, ah=a>>32, bl=b&0xFFFFFFFFULL, bh=b>>32;
  uint64_t ll=al*bl, lh=al*bh, hl=ah*bl, hh=ah*bh;
  uint64_t mid=(ll>>32)+(lh&0xFFFFFFFFULL)+(hl&0xFFFFFFFFULL);
  *lo=(ll&0xFFFFFFFFULL)|(mid<<32);
  *hi=hh+(lh>>32)+(hl>>32)+(mid>>32);
}
/* unsigned 128/64 division, bitwise (rare path) */
static void div128(uint64_t nhi,uint64_t nlo,uint64_t d,uint64_t*q,uint64_t*r){
  uint64_t rem=0, quot=0;
  for(int i=127;i>=0;i--){
    uint64_t bit=i>=64?(nhi>>(i-64))&1:(nlo>>i)&1;
    uint64_t carry=rem>>63;
    rem=(rem<<1)|bit;
    if(carry||rem>=d){ rem-=d; if(i<64)quot|=1ULL<<i; }
  }
  *q=quot; *r=rem;
}

/* ---------------- e1000 NIC + self-serving virtual LAN ---------------- */
static const uint8_t MAC_[6]={0x52,0x54,0x00,0x12,0x34,0x56};
static const uint8_t SRV_MAC[6]={0x52,0x54,0x00,0x12,0x34,0x02};
static const uint8_t GUEST_IP[4]={10,0,2,15},GW_IP[4]={10,0,2,2},
                     DNS_IP[4]={10,0,2,3},HTTP_IP[4]={10,0,2,100};
static uint32_t nic_regs[0x1800];
static uint32_t nic_rx_head,nic_tx_head,nic_frames_tx,nic_frames_rx;
static struct { uint8_t sip[4]; uint16_t sport,dport; uint32_t seq,ack; int used; } tcp_st[16];

static uint16_t csum(const uint8_t*d,uint32_t len){
  uint32_t s=0;
  for(uint32_t i=0;i+1<len;i+=2)s+=(d[i]<<8)|d[i+1];
  if(len&1)s+=d[len-1]<<8;
  while(s>>16)s=(s&0xFFFF)+(s>>16);
  return (uint16_t)~s;
}
static uint16_t be16(const uint8_t*d,uint32_t o){ return (d[o]<<8)|d[o+1]; }
static uint32_t be32(const uint8_t*d,uint32_t o){
  return ((uint32_t)d[o]<<24)|(d[o+1]<<16)|(d[o+2]<<8)|d[o+3]; }
static void nic_lan(const uint8_t*frame,uint32_t len);
static uint64_t nic_ring(uint32_t base){
  return nic_regs[base/4] | ((uint64_t)nic_regs[base/4+1]<<32); }
static void nic_deliver(const uint8_t*frame,uint32_t len){
  uint64_t base=nic_ring(0x2800); uint32_t length=nic_regs[0x2808/4];
  if(!base||!length)return;
  uint32_t ndesc=length/16; if(!ndesc)return;
  uint32_t idx=nic_rx_head%ndesc;
  uint64_t addr=rd(base+idx*16,8); if(!addr)return;
  uint8_t buf[2048]; uint32_t fl=len<60?60:len; if(fl>sizeof(buf))fl=sizeof(buf);
  mem_zero(buf,fl); memcpy(buf,frame,len<fl?len:fl);
  phys_write(addr,buf,fl);
  wr(base+idx*16+8,fl,2);
  wr(base+idx*16+12,0x03,1);
  nic_rx_head=(idx+1)%ndesc; nic_frames_rx++;
}
static void nic_eth(const uint8_t*dst,const uint8_t*src,uint16_t typ,
                    const uint8_t*payload,uint32_t plen){
  uint8_t f[2048]; if(14+plen>sizeof(f))return;
  memcpy(f,dst,6); memcpy(f+6,src,6);
  f[12]=typ>>8; f[13]=typ&255; memcpy(f+14,payload,plen);
  nic_deliver(f,14+plen);
}
static void nic_ip(const uint8_t*src,const uint8_t*dst,uint8_t proto,
                   const uint8_t*payload,uint32_t plen,const uint8_t*dst_mac){
  uint8_t p[2048]; if(20+plen>sizeof(p))return;
  mem_zero(p,20+plen);
  p[0]=0x45; uint32_t tot=20+plen; p[2]=tot>>8; p[3]=tot&255;
  p[4]=0x42; p[5]=0x42; p[6]=0x40; p[8]=64; p[9]=proto;
  memcpy(p+12,src,4); memcpy(p+16,dst,4);
  uint16_t c=csum(p,20); p[10]=c>>8; p[11]=c&255;
  memcpy(p+20,payload,plen);
  nic_eth(dst_mac?dst_mac:MAC_,SRV_MAC,0x0800,p,20+plen);
}
static void nic_udp(const uint8_t*src,const uint8_t*dst,uint16_t sport,uint16_t dport,
                    const uint8_t*data,uint32_t dlen,const uint8_t*dst_mac){
  uint8_t seg[2048]; if(8+dlen>sizeof(seg))return;
  uint32_t l=8+dlen;
  seg[0]=sport>>8;seg[1]=sport&255;seg[2]=dport>>8;seg[3]=dport&255;
  seg[4]=l>>8;seg[5]=l&255;seg[6]=0;seg[7]=0; memcpy(seg+8,data,dlen);
  uint8_t pseudo[12+2048]; mem_zero(pseudo,12);
  memcpy(pseudo,src,4); memcpy(pseudo+4,dst,4);
  pseudo[9]=17; pseudo[10]=l>>8; pseudo[11]=l&255;
  memcpy(pseudo+12,seg,l);
  uint16_t c=csum(pseudo,12+l); seg[6]=c>>8; seg[7]=c&255;
  nic_ip(src,dst,17,seg,l,dst_mac);
}
static uint32_t nic_read(uint32_t off,int n){
  uint32_t v;
  if(off==0x08)v=0x80080783;
  else if(off==0x5400)v=MAC_[0]|(MAC_[1]<<8)|(MAC_[2]<<16)|((uint32_t)MAC_[3]<<24);
  else if(off==0x5404)v=MAC_[4]|(MAC_[5]<<8)|(1u<<31);
  else if(off==0x2810)v=nic_rx_head;
  else if(off==0x3810)v=nic_tx_head;
  else v=(off&~3u)<sizeof(nic_regs)?nic_regs[(off&~3u)/4]:0;
  return (v>>(8*(off&3)))&(uint32_t)sz_mask(n>4?4:n);
}
static void nic_write(uint32_t off,uint32_t val,int n){
  (void)n; off&=~3u;
  if(off==0x00&&(val&(1u<<26))){ mem_zero(nic_regs,sizeof(nic_regs)); return; }
  if(off<sizeof(nic_regs))nic_regs[off/4]=val;
  if(off==0x3818){ /* TX tail kick */
    uint64_t base=nic_ring(0x3800); uint32_t length=nic_regs[0x3808/4];
    uint32_t ndesc=length/16; if(!ndesc)ndesc=1;
    uint32_t guard=0;
    while(nic_tx_head!=val%ndesc&&guard++<100000){
      uint64_t addr=rd(base+nic_tx_head*16,8);
      uint32_t flen=(uint32_t)rd(base+nic_tx_head*16+8,2);
      uint8_t frame[2048]; if(flen>sizeof(frame))flen=sizeof(frame);
      phys_read(addr,frame,flen);
      wr(base+nic_tx_head*16+12,1,1);
      nic_tx_head=(nic_tx_head+1)%ndesc; nic_frames_tx++;
      nic_lan(frame,flen);
    }
  }
}
static void nic_dhcp(const uint8_t*d,uint32_t len){
  if(len<240)return;
  int msg=-1; uint32_t i=240;
  while(i<len){ uint8_t opt=d[i++]; if(opt==255)break; if(opt==0)continue;
    if(i>=len)break; uint8_t olen=d[i++];
    if(opt==53&&olen)msg=d[i]; i+=olen; }
  int rt=msg==1?2:msg==3?5:0; if(!rt)return;
  uint8_t b[240+64]; mem_zero(b,sizeof(b));
  b[0]=2;b[1]=1;b[2]=6; memcpy(b+4,d+4,4);
  memcpy(b+16,GUEST_IP,4); memcpy(b+20,GW_IP,4);
  memcpy(b+28,d+28,16); b[236]=99;b[237]=130;b[238]=83;b[239]=99;
  uint8_t opts[]={53,1,(uint8_t)rt,54,4,10,0,2,2,1,4,255,255,255,0,
                  3,4,10,0,2,2,6,4,10,0,2,3,51,4,0,0,0x0e,0x10,255};
  memcpy(b+240,opts,sizeof(opts));
  static const uint8_t bcast_ip[4]={255,255,255,255};
  static const uint8_t bcast_mac[6]={255,255,255,255,255,255};
  nic_udp(GW_IP,bcast_ip,67,68,b,240+sizeof(opts),bcast_mac);
}
static void nic_dns(const uint8_t*d,uint32_t len,const uint8_t*sip,uint16_t sport){
  if(len<12)return;
  uint16_t qd=be16(d,4); uint32_t i=12;
  for(int k=0;k<qd;k++){ while(i<len&&d[i])i+=d[i]+1; i+=5; }
  if(i>len)return;
  uint8_t resp[1024]; uint32_t qlen=i-12;
  if(12+qlen+16>sizeof(resp))return;
  mem_zero(resp,12+qlen+16);
  resp[0]=d[0];resp[1]=d[1];resp[2]=0x81;resp[3]=0x80;
  resp[4]=qd>>8;resp[5]=qd&255;resp[7]=1;
  memcpy(resp+12,d+12,qlen);
  uint32_t o=12+qlen;
  resp[o]=0xC0;resp[o+1]=0x0C;resp[o+3]=1;resp[o+5]=1;
  resp[o+8]=1;resp[o+9]=44;resp[o+11]=4;
  memcpy(resp+o+12,HTTP_IP,4);
  nic_udp(DNS_IP,sip,53,sport,resp,12+qlen+16,0);
}
static void tcp_send(int st_i,const uint8_t*sip,const uint8_t*dip,
                     uint16_t sport,uint16_t dport,uint8_t flags,
                     const uint8_t*payload,uint32_t plen){
  uint8_t seg[1024]; if(20+plen>sizeof(seg))return;
  mem_zero(seg,20+plen);
  seg[0]=dport>>8;seg[1]=dport&255;seg[2]=sport>>8;seg[3]=sport&255;
  uint32_t s=tcp_st[st_i].seq,a=tcp_st[st_i].ack;
  seg[4]=s>>24;seg[5]=s>>16;seg[6]=s>>8;seg[7]=s;
  seg[8]=a>>24;seg[9]=a>>16;seg[10]=a>>8;seg[11]=a;
  seg[12]=5<<4;seg[13]=flags;seg[14]=8192>>8;seg[15]=8192&255;
  if(plen)memcpy(seg+20,payload,plen);
  uint8_t pseudo[12+1024]; mem_zero(pseudo,12);
  memcpy(pseudo,dip,4); memcpy(pseudo+4,sip,4); pseudo[9]=6;
  uint32_t l=20+plen; pseudo[10]=l>>8; pseudo[11]=l&255;
  memcpy(pseudo+12,seg,l);
  uint16_t c=csum(pseudo,12+l); seg[16]=c>>8; seg[17]=c&255;
  nic_ip(dip,sip,6,seg,l,0);
  tcp_st[st_i].seq+=plen+((flags&0x03)?1:0);
}
static void nic_tcp(const uint8_t*sip,const uint8_t*dip,const uint8_t*seg,uint32_t len){
  int known=0;
  const uint8_t*ips[4]={GW_IP,DNS_IP,HTTP_IP,GUEST_IP};
  for(int k=0;k<4;k++)if(!memcmp_(dip,ips[k],4))known=1;
  if(!known)return; /* no NAT in browser build */
  uint16_t sport=be16(seg,0),dport=be16(seg,2);
  uint32_t seq=be32(seg,4);
  uint32_t doff=(seg[12]>>4)*4; uint8_t flags=seg[13];
  if(doff>len)return;
  const uint8_t*data=seg+doff; uint32_t dlen=len-doff;
  int st=-1;
  for(int k=0;k<16;k++)if(tcp_st[k].used&&tcp_st[k].sport==sport&&
      tcp_st[k].dport==dport&&!memcmp_(tcp_st[k].sip,sip,4))st=k;
  if(st<0){ for(int k=0;k<16;k++)if(!tcp_st[k].used){st=k;break;} if(st<0)st=0;
    tcp_st[st].used=1; memcpy(tcp_st[st].sip,sip,4);
    tcp_st[st].sport=sport; tcp_st[st].dport=dport;
    tcp_st[st].seq=1000; tcp_st[st].ack=0; }
  if(flags&0x02){ tcp_st[st].seq=1000; tcp_st[st].ack=seq+1;
    tcp_send(st,sip,dip,sport,dport,0x12,0,0); return; }
  if(dlen){
    tcp_st[st].ack=seq+dlen;
    tcp_send(st,sip,dip,sport,dport,0x10,0,0);
    static const char body[]="AIOS VComputer virtual LAN HTTP server\n"
      "This page was served by our own virtual computer,\nnot QEMU, not the host network.\n";
    char resp[512]; int rl=0;
    const char*hdr="HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\nContent-Length: ";
    while(hdr[rl]){resp[rl]=hdr[rl];rl++;}
    int bl=sizeof(body)-1; char num[12]; int ni=0,tmp=bl;
    if(!tmp)num[ni++]='0';
    char rev[12]; int ri=0; while(tmp){rev[ri++]='0'+tmp%10;tmp/=10;}
    while(ri)num[ni++]=rev[--ri];
    for(int k=0;k<ni;k++)resp[rl++]=num[k];
    resp[rl++]='\r';resp[rl++]='\n';resp[rl++]='\r';resp[rl++]='\n';
    for(int k=0;k<bl;k++)resp[rl++]=body[k];
    tcp_send(st,sip,dip,sport,dport,0x18,(const uint8_t*)resp,rl);
    tcp_send(st,sip,dip,sport,dport,0x11,0,0);
  }else if(flags&0x01){
    tcp_st[st].ack=seq+1;
    tcp_send(st,sip,dip,sport,dport,0x11,0,0);
  }
}
static void nic_lan(const uint8_t*frame,uint32_t len){
  if(len<14)return;
  const uint8_t*dst=frame,*src=frame+6; (void)dst;
  uint16_t typ=be16(frame,12);
  const uint8_t*p=frame+14; uint32_t plen=len-14;
  if(typ==0x0806&&plen>=28){
    uint16_t oper=be16(p,6);
    if(oper==1){ uint8_t r[28]; mem_zero(r,28);
      r[1]=1;r[2]=0x08;r[4]=6;r[5]=4;r[7]=2;
      memcpy(r+8,SRV_MAC,6); memcpy(r+14,p+24,4);
      memcpy(r+18,src,6); memcpy(r+24,p+14,4);
      nic_eth(src,SRV_MAC,0x0806,r,28); }
    return;
  }
  if(typ!=0x0800||plen<20)return;
  uint32_t ihl=(p[0]&0xF)*4; uint8_t proto=p[9];
  const uint8_t*sip=p+12,*dip=p+16;
  uint32_t tot=be16(p,2); if(tot>plen)tot=plen;
  if(ihl>tot)return;
  const uint8_t*body=p+ihl; uint32_t blen=tot-ihl;
  if(proto==1&&blen>=8&&body[0]==8){
    uint8_t reply[1024]; if(blen>sizeof(reply))return;
    memcpy(reply,body,blen); reply[0]=0;reply[2]=0;reply[3]=0;
    uint16_t c=csum(reply,blen); reply[2]=c>>8;reply[3]=c&255;
    nic_ip(dip,sip,1,reply,blen,0); return;
  }
  if(proto==17&&blen>=8){
    uint16_t sport=be16(body,0),dport=be16(body,2);
    if(dport==67)nic_dhcp(body+8,blen-8);
    else if(dport==53)nic_dns(body+8,blen-8,sip,sport);
    return;
  }
  if(proto==6&&blen>=20)nic_tcp(sip,dip,body,blen);
}

/* ---------------- port IO / ATA / PCI / BIOS ---------------- */
static const uint32_t pci_devices[7][4]={
 {0x8086,0x1237,0x0600,0},{0x1234,0x1111,0x0300,0xFD000000},
 {0x8086,0x7020,0x0C03,0xC001},{0x8086,0x100E,0x0200,0xFEBC0000},
 {0x8086,0x2415,0x0401,0xC101},{0x8086,0x7000,0x0601,0},
 {0x8086,0x7010,0x0101,0}};
static void serial_push(uint8_t b){
  serial_total++;
  if(serial_len<SERIAL_CAP)serial_out[serial_len++]=b;
}
static uint32_t ata_in(uint32_t port,int size){
  if(port==0x1F0){ uint32_t v=0;
    for(int i=0;i<size;i++)
      v|=((ata.pos+(uint32_t)i<ata.buflen?ata.buf[ata.pos+i]:0)<<(8*i));
    ata.pos+=size;
    if(ata.pos>=ata.buflen&&ata.buflen)ata.status=0x40;
    return v; }
  if(port==0x1F7||port==0x3F6)return ata.status;
  if(port==0x1F1)return ata.err;
  if(port==0x1F2)return ata.sec;
  if(port==0x1F3)return ata.lba&255;
  if(port==0x1F4)return (ata.lba>>8)&255;
  if(port==0x1F5)return (ata.lba>>16)&255;
  if(port==0x1F6)return 0xE0|((ata.lba>>24)&0xF);
  return 0;
}
static void ata_out(uint32_t port,uint32_t val,int size){
  if(port==0x1F0){ /* data port: honour operand size (outw=2 bytes) */
    for(int i=0;i<size;i++){if(ata.pos<ata.buflen)ata.buf[ata.pos]=(uint8_t)(val>>(8*i));ata.pos++;}
    if(ata.pos>=ata.buflen&&ata.cmd==0x30){
      uint32_t o=ata.lba*512;
      if(o+ata.buflen>disk_len&&o+ata.buflen<=DISK_CAP)disk_len=o+ata.buflen;
      if(o+ata.buflen<=DISK_CAP)memcpy(disk+o,ata.buf,ata.buflen);
      ata.status=0x40;
    }
    return;
  }
  if(port==0x1F2)ata.sec=val;
  else if(port==0x1F3)ata.lba=(ata.lba&~0xFFu)|val;
  else if(port==0x1F4)ata.lba=(ata.lba&~0xFF00u)|(val<<8);
  else if(port==0x1F5)ata.lba=(ata.lba&~0xFF0000u)|(val<<16);
  else if(port==0x1F6)ata.lba=(ata.lba&0xFFFFFFu)|((val&0xF)<<24);
  else if(port==0x1F7){ ata.cmd=val; uint32_t n=ata.sec?ata.sec:256;
    if(val==0xEC){ mem_zero(ata.buf,512); ata.buflen=512;
      ata.buf[0]=0x40; uint32_t secs=disk_len/512;
      ata.buf[120]=secs;ata.buf[121]=secs>>8;ata.buf[122]=secs>>16;ata.buf[123]=secs>>24;
      ata.buf[107]=0x40; ata.pos=0; ata.status=0x48; }
    else if(val==0x20||val==0x21){ uint32_t o=ata.lba*512;
      ata.buflen=n*512; mem_zero(ata.buf,ata.buflen);
      if(o<disk_len){ uint32_t avail=disk_len-o;
        memcpy(ata.buf,disk+o,avail<ata.buflen?avail:ata.buflen); }
      ata.pos=0; ata.status=0x48; }
    else if(val==0x30||val==0x31){ ata.buflen=n*512;
      mem_zero(ata.buf,ata.buflen); ata.pos=0; ata.status=0x48; }
    else if(val==0xE7||val==0xEA)ata.status=0x40;
    else{ ata.status=0x41; ata.err=0x04; } }
}
static uint32_t pci_in(uint32_t off,int size){
  uint32_t bus=(pci_addr>>16)&255,dev=(pci_addr>>11)&0x1F,
           fn=(pci_addr>>8)&7,reg=(pci_addr&0xFC)+off;
  if(bus||fn||dev>=7)return (uint32_t)sz_mask(size>4?4:size);
  uint8_t cfg[64]; mem_zero(cfg,64);
  const uint32_t*d=pci_devices[dev];
  cfg[0]=d[0];cfg[1]=d[0]>>8;cfg[2]=d[1];cfg[3]=d[1]>>8;
  cfg[0x10]=d[3];cfg[0x11]=d[3]>>8;cfg[0x12]=d[3]>>16;cfg[0x13]=d[3]>>24;
  cfg[0x0B]=d[2]>>8;cfg[0x0A]=d[2];
  uint32_t v=0;
  for(int i=size-1;i>=0;i--)v=(v<<8)|(reg+i<64?cfg[reg+i]:255);
  return v;
}
static const struct{int mode,w,h;} vesa_modes[]={
 {0x11b,1280,1024},{0x118,1024,768},{0x115,800,600},{0x13,320,200}};
static int vesa_lookup(int m,int*w,int*h){
  for(unsigned i=0;i<sizeof(vesa_modes)/sizeof(vesa_modes[0]);i++)
    if(vesa_modes[i].mode==m){*w=vesa_modes[i].w;*h=vesa_modes[i].h;return 1;}
  return 0;
}
static void bios_int(int num){
  if(num==0x10){ uint32_t ax=(uint32_t)get_reg(RAX,2,0);
    if(ax==0x4F01){ int m=(int)get_reg(RCX,2,0)&0x1FF,w,h;
      if(!vesa_lookup(m,&w,&h)||w>vesa_max_w||h>vesa_max_h){
        set_reg(RAX,2,0x014F,0); return; }
      uint64_t addr=seg_base[SEG_ES]+get_reg(RDI,2,0);
      uint8_t info[256]; mem_zero(info,256);
      info[0]=0xBB;
      uint32_t pitch=w*4; info[0x10]=pitch;info[0x11]=pitch>>8;
      info[0x12]=w;info[0x13]=w>>8;info[0x14]=h;info[0x15]=h>>8;
      info[0x19]=32;
      info[0x28]=FB_ADDR&255;info[0x29]=(FB_ADDR>>8)&255;
      info[0x2A]=(FB_ADDR>>16)&255;info[0x2B]=(FB_ADDR>>24)&255;
      phys_write(addr,info,256); set_reg(RAX,2,0x004F,0); return; }
    if(ax==0x4F02){ int m=(int)get_reg(RBX,2,0)&0x1FF,w,h;
      if(vesa_lookup(m,&w,&h)){vesa_mode=m;set_reg(RAX,2,0x004F,0);}
      else set_reg(RAX,2,0x014F,0);
      return; }
    if(ax==0x4F00){ uint64_t addr=seg_base[SEG_ES]+get_reg(RDI,2,0);
      uint8_t info[256]; mem_zero(info,256);
      info[0]='V';info[1]='E';info[2]='S';info[3]='A';
      phys_write(addr,info,256); set_reg(RAX,2,0x004F,0); return; }
    if((ax>>8)==0x0E){ serial_push(ax&255); return; }
    return; }
  if(num==0x13){ rflags&=~CF; set_reg(RAX,1,0,1); return; }
  if(num==0x16){ set_reg(RAX,2,qlen(&q_kbd)?qpop(&q_kbd):0x1C0D,0); return; }
  if(num==0x1A){ set_reg(RCX,2,(ticks/65536)&0xFFFF,0);
    set_reg(RDX,2,ticks&0xFFFF,0); return; }
}
static const uint16_t com_ports[4]={0x3F8,0x2F8,0x3E8,0x2E8};
static uint32_t port_in(uint32_t port,int size){
  if(port>=0x3F8&&port<=0x3FF){ uint32_t o=port-0x3F8;
    if(o==0)return qpop(&q_serial_in);
    if(o==5)return 0x20|(qlen(&q_serial_in)?1:0);
    if(o==6)return 0xB0; return 0; }
  if((port>=0x1F0&&port<=0x1F7)||port==0x3F6)return ata_in(port,size);
  if(port==0x60){ if(qlen(&q_mouse))return qpop(&q_mouse); return qpop(&q_kbd); }
  if(port==0x64)return (qlen(&q_kbd)||qlen(&q_mouse))?1:0;
  for(int idx=1;idx<4;idx++){ uint32_t base=com_ports[idx];
    if(port>=base&&port<=base+7){ uint32_t o=port-base;
      if(o==0)return qpop(&q_com_in[idx]);
      if(o==5)return 0x20|(qlen(&q_com_in[idx])?1:0);
      if(o==6)return 0xB0; return 0; } }
  if(port==0x379)return 0x90;
  if(port>=0xC000&&port<=0xC01F)return usb_regs[port-0xC000];
  if(port>=0xC100&&port<=0xC13F)return audio_regs[port-0xC100];
  if(port>=0x170&&port<=0x177)
    return port==0x177?0x40:port==0x174?0x14:port==0x175?0xEB:0;
  if(port==0x92)return port92_;
  if(port==0x20||port==0xA0)return 0;
  if(port==0x21||port==0xA1)return pic_mask[port==0x21?0:1];
  if(port==0x40)return ticks&0xFF;
  if(port==0x71){ int v=rtc_reg<10?rtc_vals[rtc_reg]:0;
    return ((v/10)<<4)|(v%10); }
  if(port==0xCF8)return pci_addr;
  if(port>=0xCFC&&port<=0xCFF)return pci_in(port-0xCFC,size);
  if(port==0x300)return qlen(&q_nic_rx)&0xFF;
  if(port==0x301)return qpop(&q_nic_rx);
  return (uint32_t)sz_mask(size>4?4:size);
}
/* returns 1 if power-off stop */
static int port_out(uint32_t port,uint64_t val,int size){
  if(port>=0x3F8&&port<=0x3FF){
    if(port==0x3F8)for(int i=0;i<size;i++)serial_push((val>>(8*i))&255);
    return 0; }
  if((port>=0x1F0&&port<=0x1F7)||port==0x3F6){ ata_out(port,(uint32_t)val,size); return 0; }
  for(int idx=1;idx<4;idx++){ uint32_t base=com_ports[idx];
    if(port>=base&&port<=base+7)return 0; }
  if(port==0x378)return 0;
  if(port>=0xC000&&port<=0xC01F){ usb_regs[port-0xC000]=(uint8_t)val; return 0; }
  if(port>=0xC100&&port<=0xC13F){ audio_regs[port-0xC100]=(uint8_t)val; return 0; }
  if((port==0x604||port==0xB004)&&((val&0x2000)||val==0x3400))return 1;
  if(port==0x92){ port92_=val&255; return 0; }
  if(port==0x64){ ps2_cmd=val&255;
    if(val==0x20)qpush(&q_mouse,ps2_cfg); return 0; }
  if(port==0x60){
    if(ps2_cmd==0x60)ps2_cfg=val&255;
    else qpush(&q_mouse,0xFA);
    ps2_cmd=-1; return 0; }
  if(port==0x21||port==0xA1){ pic_mask[port==0x21?0:1]=val&255; return 0; }
  if(port==0x70){ rtc_reg=val&0x7F; return 0; }
  if(port==0xCF8){ pci_addr=(uint32_t)val; return 0; }
  if(port==0x301){ qpush(&q_nic_rx,val&255); return 0; }
  return 0;
}

/* ---------------- CPU decode helpers ---------------- */
static inline __attribute__((always_inline)) uint64_t fetch_(int n){
  uint64_t a=seg_base[SEG_CS]+rip; uint64_t v=rd(a,n);
  rip+=n;
  if(mode==32)rip&=(uint32_t)~0u; else if(mode==16)rip&=0xFFFF;
  return v;
}
static inline __attribute__((always_inline)) int64_t fetch_s(int n){
  uint64_t v=fetch_(n);
  if(n==1)return (int8_t)v;
  if(n==2)return (int16_t)v;
  if(n==4)return (int32_t)v;
  return (int64_t)v;
}
static const int8_t rm16_tab[8][2]={{3,6},{3,7},{5,6},{5,7},{6,-1},{7,-1},{5,-1},{3,-1}};
#ifdef __wasm__
static void decode_rm(
#else
static inline __attribute__((always_inline)) void decode_rm(
#endif
int addr_size,int rex,int imm_len){
  d_rip_rel=0;
  uint32_t modrm=(uint32_t)fetch_(1);
  int mod=modrm>>6, regf=(modrm>>3)&7, rm=modrm&7;
  if(rex&4)regf+=8;
  d_r=regf;
  if(mod==3){ d_k=0; d_v=rm+((rex&1)?8:0); return; }
  d_k=1;
  if(addr_size==2){
    int a=rm16_tab[rm][0], b=rm16_tab[rm][1]; int64_t addr;
    if(mod==0&&rm==6)addr=(int64_t)fetch_(2);
    else{ addr=(reg_[a]&0xFFFF)+(b>=0?(reg_[b]&0xFFFF):0);
      if(mod==1)addr+=fetch_s(1); else if(mod==2)addr+=fetch_s(2); }
    int s=(a==RBP&&!(mod==0&&rm==6))?SEG_SS:SEG_DS;
    d_v=(seg_base[s]+((uint64_t)addr&0xFFFF))&0xFFFFF;
    return;
  }
  int base=-1,index=-1,scale=1; int64_t disp=0;
  if(rm==4){
    uint32_t sib=(uint32_t)fetch_(1);
    scale=1<<(sib>>6); int idx=(sib>>3)&7, bas=sib&7;
    if(rex&2)idx+=8; if(rex&1)bas+=8;
    if(idx!=4||(rex&2))index=idx;
    if(mod==0&&(bas&7)==5)disp=fetch_s(4);
    else base=bas;
  }else if(mod==0&&rm==5){
    disp=fetch_s(4);
    if(mode==64){ d_rip_rel=1; d_v=rip+imm_len+disp; return; }
    d_v=(uint32_t)disp; return;
  }else base=rm+((rex&1)?8:0);
  if(mod==1)disp+=fetch_s(1);
  else if(mod==2)disp+=fetch_s(4);
  uint64_t addr=(uint64_t)disp;
  if(base>=0)addr+=reg_[base];
  if(index>=0)addr+=reg_[index]*scale;
  if(addr_size==4)addr&=(uint32_t)~0u;
  int s=(base==RBP||base==RSP)?SEG_SS:SEG_DS;
  d_v=seg_base[s]+addr;
}
static inline __attribute__((always_inline)) uint64_t rm_read(int sz,int rex){
  return d_k==0?get_reg((int)d_v,sz,rex):rd(d_v,sz);
}
static inline __attribute__((always_inline)) void rm_write(int sz,uint64_t data,int rex){
  if(d_k==0)set_reg((int)d_v,sz,data,rex);
  else wr(d_v,data,sz);
}
static int deliver_irq(int irq){
  int vec=irq<8?irq+0x20:irq-8+0x28; /* IRQ12->vec44 */
  if(!idtr_base)return 0;
  uint8_t ent[16]; phys_read(idtr_base+vec*16,ent,16);
  uint64_t off=(ent[0]|(ent[1]<<8))|((uint64_t)(ent[6]|(ent[7]<<8))<<16)|
    ((uint64_t)((uint32_t)ent[8]|(ent[9]<<8)|(ent[10]<<16)|((uint32_t)ent[11]<<24))<<32);
  uint32_t sel=ent[2]|(ent[3]<<8);
  if(!sel)return 0;
  push_val(rflags,8); push_val(seg[SEG_CS],8); push_val(rip,8);
  rflags&=~IF; rip=off; return 1;
}
static inline __attribute__((always_inline)) uint64_t shift_op(int sub,uint64_t val,int cnt,int sz){
  int bits=8*sz; uint64_t mask=sz_mask(sz);
  val&=mask; uint64_t res=val;
  if(sub==0||sub==1){ /* rol/ror */
    int c=cnt%bits;
    if(c)res=sub==0?((val<<c)|(val>>(bits-c)))&mask
                   :((val>>c)|(val<<(bits-c)))&mask;
    rflags&=~CF;
    if(sub==0?(res&1):(res>>(bits-1))&1)rflags|=CF;
    return res;
  }
  if(sub==4){ /* shl */
    rflags&=~CF;
    if(cnt<=bits&&((val>>(bits-cnt))&1))rflags|=CF;
    res=cnt>=bits?0:(val<<cnt)&mask;
    return set_szp(res,sz);
  }
  if(sub==5){ /* shr */
    rflags&=~CF;
    if(cnt<=bits&&cnt>0&&((val>>(cnt-1))&1))rflags|=CF;
    res=cnt>=bits?0:val>>cnt;
    return set_szp(res,sz);
  }
  if(sub==7){ /* sar */
    int64_t sv;
    if(sz==8)sv=(int64_t)val;
    else if(val&(1ULL<<(bits-1)))sv=(int64_t)val-(int64_t)(1ULL<<bits);
    else sv=(int64_t)val;
    rflags&=~CF;
    if(cnt>=bits){ if(sv<0)rflags|=CF; res=sv<0?mask:0; }
    else{ if((val>>(cnt-1))&1)rflags|=CF; res=(uint64_t)(sv>>cnt)&mask; }
    return set_szp(res,sz);
  }
  return res; /* rcl/rcr unsupported in JS port too */
}
static void far_jump(uint32_t sel,uint64_t off){
  seg[SEG_CS]=(uint16_t)sel;
  if(mode==16&&(cr_[0]&1)){
    uint8_t desc[8]; phys_read(gdtr_base+sel,desc,8);
    int db=(desc[6]>>6)&1,L=(desc[6]>>5)&1;
    mode=L?64:db?32:16; seg_base[SEG_CS]=0;
  }else if(mode==32){
    uint8_t desc[8]; phys_read(gdtr_base+sel,desc,8);
    if((desc[6]>>5)&1)mode=64;
    seg_base[SEG_CS]=0;
  }else seg_base[SEG_CS]=mode==16?sel*16:0;
  rip=off;
}
static void string_op(int op,int dsize,int asize,int rep,int repne){
  int sz=(op==0xA4||op==0xAA||op==0xAC||op==0xAE)?1:dsize;
  int64_t step=(rflags&DF)?-sz:sz;
  uint64_t mask=asize==8?~0ULL:sz_mask(asize);
  uint64_t count=(rep||repne)?(reg_[RCX]&mask):1;
  if(rep&&step>0&&(op==0xA4||op==0xA5)&&count){
    phys_copy(seg_base[SEG_ES]+reg_[RDI],seg_base[SEG_DS]+reg_[RSI],count*sz);
    reg_[RSI]=(reg_[RSI]+count*sz)&mask;
    reg_[RDI]=(reg_[RDI]+count*sz)&mask;
    reg_[RCX]=0; return;
  }
  if(rep&&step>0&&(op==0xAA||op==0xAB)&&count){
    uint64_t val=get_reg(RAX,sz,0);
    uint8_t pat[8]; for(int i=0;i<sz;i++)pat[i]=(val>>(8*i))&255;
    phys_fill(seg_base[SEG_ES]+reg_[RDI],pat,sz,count*sz);
    reg_[RDI]=(reg_[RDI]+count*sz)&mask;
    reg_[RCX]=0; return;
  }
  uint64_t n=0;
  while(n<count){
    if(op==0xA4||op==0xA5){
      wr(seg_base[SEG_ES]+reg_[RDI],rd(seg_base[SEG_DS]+reg_[RSI],sz),sz);
      reg_[RSI]=(reg_[RSI]+step)&mask;
      reg_[RDI]=(reg_[RDI]+step)&mask;
    }else if(op==0xAA||op==0xAB){
      wr(seg_base[SEG_ES]+reg_[RDI],get_reg(RAX,sz,0),sz);
      reg_[RDI]=(reg_[RDI]+step)&mask;
    }else if(op==0xAC||op==0xAD){
      set_reg(RAX,sz,rd(seg_base[SEG_DS]+reg_[RSI],sz),0);
      reg_[RSI]=(reg_[RSI]+step)&mask;
    }else{ /* scas */
      alu(7,get_reg(RAX,sz,0),rd(seg_base[SEG_ES]+reg_[RDI],sz),sz);
      reg_[RDI]=(reg_[RDI]+step)&mask;
    }
    n++;
    if(rep||repne){
      reg_[RCX]=(reg_[RCX]-1)&mask;
      if(op==0xAE||op==0xAF){
        if(rep&&!(rflags&ZF))break;
        if(repne&&(rflags&ZF))break;
      }
    }
  }
  if(rep||repne)reg_[RCX]&=mask;
}

/* SSE subset, semantics mirrored from vcomputer.js */
static int is_sse_op(int op2){
  static const uint8_t ops[]={0x10,0x11,0x28,0x29,0x6F,0x7F,0xEF,0x57,0x2A,0x2C,0x2D,
   0x58,0x59,0x5C,0x5E,0x5F,0xC6,0xFE,0x6E,0x7E,0xD6,0x12,0x13,0x16,0x17,0x51,0x54,
   0x55,0x56,0x5A,0x2E,0x2F,0x14,0x15,0xDB,0xDF,0xE7,0xF7,0x6C,0x6D,0x60,0x61,0x62,
   0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6A,0x6B,0x70,0x71,0x72,0x73,0x74,0x75,0x76,
   0xD1,0xD2,0xD3,0xD4,0xD5,0xD7,0xD8,0xD9,0xDA,0xDC,0xDD,0xDE,0xE0,0xE1,0xE2,0xE3,
   0xE4,0xE5,0xE8,0xE9,0xEA,0xEB,0xEC,0xED,0xEE,0xF1,0xF2,0xF3,0xF4,0xF5,0xF6,0xF8,
   0xF9,0xFA,0xFB,0xFC,0xFD,0x50};
  for(unsigned i=0;i<sizeof(ops);i++)if(ops[i]==op2)return 1;
  return 0;
}
static int lane_sz(int op2){
  switch(op2){
    case 0x74:case 0xD8:case 0xDA:case 0xDC:case 0xDE:case 0xE8:case 0xEC:return 1;
    case 0x75:case 0xD9:case 0xDD:case 0xE9:case 0xED:case 0xF4:case 0xE4:
    case 0xE5:case 0xF5:case 0xFD:return 2;
    case 0x76:case 0xEB:case 0xEE:case 0xFE:return 4;
    case 0xD4:return 8;
    case 0xF8:return 1; case 0xF9:return 2; case 0xFA:return 4; case 0xFB:return 8;
    case 0xFC:return 1;
    default:return 0;
  }
}
static uint64_t lane_get(const uint8_t*arr,int i,int sz){
  uint64_t v=0; memcpy(&v,arr+i,sz); return v;
}
static void lane_put(uint8_t*arr,int i,int sz,uint64_t v){ memcpy(arr+i,&v,sz); }
static int sse_op(int op2,int op66,int rep,int repne,int asize,int rex){
  decode_rm(asize,rex,0);
  int r=d_r,k=d_k,R=rex!=0; uint64_t v=d_v;
  uint8_t tmp[16],out[16];
  /* snapshot source */
  if(k==0)memcpy(tmp,xmm+v*16,16);
  else phys_read(v,tmp,16);
  if(op2==0x10||op2==0x28||op2==0x6F){ memcpy(xmm+r*16,tmp,16); return 0; }
  if(op2==0x11||op2==0x29||op2==0x7F){
    if(k==0)memcpy(xmm+v*16,xmm+r*16,16);
    else phys_write(v,xmm+r*16,16);
    return 0; }
  if(op2==0xEF||op2==0x57){
    for(int i=0;i<16;i++)xmm[r*16+i]^=tmp[i]; return 0; }
  if(op2==0x58||op2==0x59||op2==0x5C||op2==0x5E||op2==0x5F||op2==0xFE){
    if(repne){ double a,b,res; memcpy(&a,xmm+r*16,8); memcpy(&b,tmp,8);
      res=op2==0x58?a+b:op2==0x59?a*b:(op2==0x5C||op2==0xFE)?a-b:
          op2==0x5E?(b?a/b:1.0/0.0):(a>b?a:b);
      memcpy(xmm+r*16,&res,8);
    }else{ float a,b,res; memcpy(&a,xmm+r*16,4); memcpy(&b,tmp,4);
      res=op2==0x58?a+b:op2==0x59?a*b:(op2==0x5C||op2==0xFE)?a-b:
          op2==0x5E?(b?a/b:1.0f/0.0f):(a>b?a:b);
      memcpy(xmm+r*16,&res,4); }
    return 0; }
  if(op2==0x2A){ int sz=(rex&8)?8:4;
    uint64_t uv=rm_read(sz,R);
    int64_t val=sz==8?(int64_t)uv:(int32_t)uv;
    if(repne){ double f=(double)val; memcpy(xmm+r*16,&f,8); }
    else{ float f=(float)val; memcpy(xmm+r*16,&f,4); }
    return 0; }
  if(op2==0x2C||op2==0x2D){
    int64_t val;
    if(repne){ double f; memcpy(&f,tmp,8); val=(int64_t)f; }
    else{ float f; memcpy(&f,tmp,4); val=(int64_t)f; }
    set_reg(r,(rex&8)?8:4,(uint64_t)val,R); return 0; }
  if(op2==0xC6){ fetch_(1); return 0; }
  if(op2==0x6E){ int sz=(rex&8)?8:4;
    uint64_t val=rm_read(sz,R);
    mem_zero(xmm+r*16,16); memcpy(xmm+r*16,&val,sz); return 0; }
  if(op2==0x7E||op2==0xD6){ int sz=((rex&8)||op2==0xD6)?8:4;
    uint64_t val; memcpy(&val,xmm+r*16,8);
    rm_write(sz,val,R); return 0; }
  if(op2==0x12||op2==0x16){ int half=op2==0x12?0:8;
    memcpy(xmm+r*16+half,tmp,8); return 0; }
  if(op2==0x13||op2==0x17){ int half=op2==0x13?0:8;
    if(k==1)phys_write(v,xmm+r*16+half,8); return 0; }
  if(op2==0x54||op2==0x55||op2==0x56||op2==0xDB||op2==0xDF){
    for(int i=0;i<16;i++){ uint8_t a=xmm[r*16+i],b=tmp[i];
      xmm[r*16+i]=(op2==0x54||op2==0xDB)?(a&b):op2==0x55?((~a)&b):(a|b); }
    return 0; }
  if(op2==0x51){
    if(repne){ double f; memcpy(&f,tmp,8);
      double res=f>=0?__builtin_sqrt(f):0.0/0.0; memcpy(xmm+r*16,&res,8); }
    else{ float f; memcpy(&f,tmp,4);
      float res=f>=0?__builtin_sqrtf(f):0.0f/0.0f; memcpy(xmm+r*16,&res,4); }
    return 0; }
  if(op2==0x5A){
    if(rep){ float f; memcpy(&f,tmp,4); double d=f; memcpy(xmm+r*16,&d,8); }
    else if(repne){ double d; memcpy(&d,tmp,8); float f=(float)d;
      memcpy(xmm+r*16,&f,4); }
    return 0; }
  if(op2==0x2E||op2==0x2F){
    double a,b;
    if(op66){ memcpy(&a,xmm+r*16,8); memcpy(&b,tmp,8); }
    else{ float fa,fb; memcpy(&fa,xmm+r*16,4); memcpy(&fb,tmp,4); a=fa;b=fb; }
    rflags&=~(CF|ZF|PF|SF|OF|AF);
    if(a!=a||b!=b)rflags|=ZF|PF|CF;
    else if(a<b)rflags|=CF;
    else if(a==b)rflags|=ZF;
    return 0; }
  if(op2==0x14||op2==0x15)return 0;
  if(op2==0xE7||op2==0xF7){
    if(k==0)memcpy(xmm+v*16,xmm+r*16,16);
    else phys_write(v,xmm+r*16,16);
    return 0; }
  if(op2==0x50){ uint32_t val=0;
    if(op66)val=((xmm[r*16+7]>>7)&1)|(((xmm[r*16+15]>>7)&1)<<1);
    else for(int i=0;i<4;i++)val|=((xmm[r*16+4*i+3]>>7)&1)<<i;
    set_reg(r,4,val,R); return 0; }
  if(op2==0xD7){ uint32_t val=0;
    for(int i=0;i<16;i++)val|=((xmm[r*16+i]>>7)&1)<<i;
    set_reg(r,4,val,R); return 0; }
  if(op2==0x6C||op2==0x6D){
    uint64_t la0=lane_get(xmm+r*16,0,8),la1=lane_get(xmm+r*16,8,8);
    uint64_t lb0=lane_get(tmp,0,8),lb1=lane_get(tmp,8,8);
    lane_put(out,0,8,op2==0x6C?la0:la1);
    lane_put(out,8,8,op2==0x6C?lb0:lb1);
    memcpy(xmm+r*16,out,16); return 0; }
  if(op2>=0x60&&op2<=0x6B){
    int sz=(op2==0x60||op2==0x68)?1:(op2==0x61||op2==0x69)?2:
           (op2==0x62||op2==0x6A)?4:2;
    int cnt=16/sz,half=cnt/2,hi=(op2>=0x68);
    uint64_t res[16]; int ri=0;
    for(int i=0;i<half;i++){
      res[ri++]=lane_get(xmm+r*16,(hi?half+i:i)*sz,sz);
      res[ri++]=lane_get(tmp,(hi?half+i:i)*sz,sz);
    }
    for(int i=0;i<cnt;i++)lane_put(out,i*sz,sz,res[i]);
    memcpy(xmm+r*16,out,16); return 0; }
  if(op2==0x70){ uint32_t imm=(uint32_t)fetch_(1);
    for(int i=0;i<4;i++)
      lane_put(out,i*4,4,lane_get(tmp,((imm>>(2*i))&3)*4,4));
    memcpy(xmm+r*16,out,16); return 0; }
  if(op2==0x71||op2==0x72||op2==0x73){
    uint32_t imm=(uint32_t)fetch_(1); int sub=r&7;
    int sz=op2==0x71?2:op2==0x72?4:8;
    const uint8_t*src=k==0?xmm+v*16:tmp;
    uint64_t vals[8]; int cnt=16/sz;
    for(int i=0;i<cnt;i++)vals[i]=lane_get(src,i*sz,sz);
    for(int i=0;i<cnt;i++){
      if(sub==2)vals[i]=imm>=8*sz?0:vals[i]>>imm;
      else if(sub==4){ int64_t sv=sz==8?(int64_t)vals[i]:
          (vals[i]&(1ULL<<(8*sz-1)))?(int64_t)vals[i]-(int64_t)(1ULL<<(8*sz))
                                   :(int64_t)vals[i];
        vals[i]=(uint64_t)(sv>>(imm>8*sz?8*sz:imm)); }
      else if(sub==6)vals[i]=imm>=64?0:vals[i]<<imm;
    }
    for(int i=0;i<cnt;i++)lane_put(out,i*sz,sz,vals[i]&sz_mask(sz));
    memcpy(xmm+(k==0?(int)v:r)*16,out,16); return 0; }
  int lsz=lane_sz(op2);
  if(lsz){
    int cnt=16/lsz; uint64_t mask=sz_mask(lsz);
    for(int i=0;i<cnt;i++){
      uint64_t x=lane_get(xmm+r*16,i*lsz,lsz), y=lane_get(tmp,i*lsz,lsz), res;
      if(op2==0x74||op2==0x75||op2==0x76)res=x==y?mask:0;
      else if(op2==0xFC||op2==0xFD||op2==0xFE||op2==0xF8||op2==0xF9||
              op2==0xFA||op2==0xFB)res=x-y; /* JS-port semantics */
      else if(op2==0xE4||op2==0xF5)res=(x&0xFFFF)*(y&0xFFFF);
      else if(op2==0xE5)res=(x*y)>>16;
      else res=x+y;
      lane_put(out,i*lsz,lsz,res&mask);
    }
    memcpy(xmm+r*16,out,16); return 0; }
  if(op2==0xD1||op2==0xD2||op2==0xD3||op2==0xE1||op2==0xE2||
     op2==0xF1||op2==0xF2||op2==0xF3){
    int sz=(op2==0xD1||op2==0xE1||op2==0xF1)?2:
           (op2==0xD2||op2==0xE2||op2==0xF2)?4:8;
    uint64_t cnt64; memcpy(&cnt64,tmp,8);
    int cnt=16/sz;
    for(int i=0;i<cnt;i++){
      uint64_t x=lane_get(xmm+r*16,i*sz,sz),res;
      if(op2==0xD1||op2==0xD2||op2==0xD3)
        res=cnt64>=(uint64_t)(8*sz)?0:x>>cnt64;
      else if(op2==0xE1||op2==0xE2){
        int64_t sv=sz==8?(int64_t)x:
          (x&(1ULL<<(8*sz-1)))?(int64_t)x-(int64_t)(1ULL<<(8*sz)):(int64_t)x;
        res=(uint64_t)(sv>>(cnt64>(uint64_t)(8*sz)?8*sz:(int)cnt64));
      }else res=cnt64>=64?0:x<<cnt64;
      lane_put(out,i*sz,sz,res&sz_mask(sz));
    }
    memcpy(xmm+r*16,out,16); return 0; }
  return STOP_UNSUPPORTED;
}

/* ---------------- CPU step ---------------- */
#define UNSUPPORTED do{ stop_op=op; return STOP_UNSUPPORTED; }while(0)
static int step(void){
  uint64_t pc0=rip; stop_pc=pc0;
  int rex=0,op66=0,op67=0,rep=0,repne=0;
  uint32_t b;
  for(;;){
    uint64_t a=seg_base[SEG_CS]+rip;
    if(a<RAM_SIZE){ b=ram[a]; rip++;
      if(mode==32)rip&=(uint32_t)~0u; else if(mode==16)rip&=0xFFFF;
    }else b=(uint32_t)fetch_(1);
    if(b==0x66)op66=1;
    else if(b==0x67)op67=1;
    else if(b==0xF3)rep=1;
    else if(b==0xF2)repne=1;
    else if(b==0xF0){}
    else if(b==0x2E||b==0x36||b==0x3E||b==0x26||b==0x64||b==0x65){}
    else if(mode==64&&b>=0x40&&b<=0x4F)rex=(b&0xF)|0x10;
    else break;
  }
  uint32_t op=b;
  int dsize=mode==16?2:4;
  if(op66)dsize=dsize==2?4:2;
  if(rex&8)dsize=8;
  int asize=mode==16?2:mode==64?8:4;
  if(op67)asize=asize==2?4:asize==4?2:4;
  int R=rex!=0;
  uint64_t rip_mask=mode==64?~0ULL:mode==32?0xFFFFFFFFULL:0xFFFFULL;

  if(op==0x0F){
    uint32_t op2=(uint32_t)fetch_(1);
    if(op2==0x05){ stop_op=0x0F05; return STOP_UNSUPPORTED; }
    if(op2==0x0B)return STOP_UD2;
    if(op2==0x1F||op2==0x1E){ decode_rm(asize,rex,0); return 0; }
    if(op2==0x20||op2==0x22){ decode_rm(asize,rex,0); int crn=d_r&7;
      if(op2==0x20)set_reg(d_k==0?(int)d_v:0,8,cr_[crn],R);
      else cr_[crn]=rm_read(8,R);
      return 0; }
    if(op2==0x21||op2==0x23){ decode_rm(asize,rex,0); return 0; }
    if(op2==0x30){ uint32_t idx=(uint32_t)get_reg(RCX,4,0);
      uint64_t val=(get_reg(RDX,4,0)<<32)|get_reg(RAX,4,0);
      int slot=-1; for(int i=0;i<16;i++)if(msr[i].idx==idx)slot=i;
      if(slot<0)for(int i=0;i<16;i++)if(!msr[i].idx){slot=i;break;}
      if(slot>=0){msr[slot].idx=idx;msr[slot].val=val;}
      return 0; }
    if(op2==0x32){ uint32_t idx=(uint32_t)get_reg(RCX,4,0); uint64_t v=0;
      for(int i=0;i<16;i++)if(msr[i].idx==idx)v=msr[i].val;
      set_reg(RAX,4,v,0); set_reg(RDX,4,v>>32,0); return 0; }
    if(op2==0x31){ uint64_t t=insns*10;
      set_reg(RAX,4,t,0); set_reg(RDX,4,t>>32,0); return 0; }
    if(op2==0xA2){ uint32_t leaf=(uint32_t)get_reg(RAX,4,0);
      if(leaf==0x80000001){ set_reg(RDX,4,1u<<29,0); set_reg(RCX,4,0,0); }
      else if(leaf==0x80000000)set_reg(RAX,4,0x80000001,0);
      else{ set_reg(RAX,4,1,0); set_reg(RBX,4,0x756e6547,0);
        set_reg(RCX,4,0x6c65746e,0); set_reg(RDX,4,0x49656e69,0); }
      return 0; }
    if(op2>=0x40&&op2<=0x4F){ decode_rm(asize,rex,0);
      if(cond_true(op2&0xF))set_reg(d_r,dsize,rm_read(dsize,R),R);
      return 0; }
    if(op2>=0x80&&op2<=0x8F){
      int64_t rel=fetch_s(mode!=16||op66?4:2);
      if(cond_true(op2&0xF))rip=(rip+rel)&rip_mask;
      return 0; }
    if(op2>=0x90&&op2<=0x9F){ decode_rm(asize,rex,0);
      rm_write(1,cond_true(op2&0xF)?1:0,R); return 0; }
    if(op2==0xB6||op2==0xB7||op2==0xBE||op2==0xBF){
      int src=(op2==0xB6||op2==0xBE)?1:2;
      decode_rm(asize,rex,0); uint64_t val=rm_read(src,R);
      if(op2==0xBE)val=(uint64_t)(int64_t)(int8_t)val;
      if(op2==0xBF)val=(uint64_t)(int64_t)(int16_t)val;
      set_reg(d_r,dsize>2?dsize:mode!=16?4:2,val,R); return 0; }
    if(op2==0xAF){ decode_rm(asize,rex,0);
      uint64_t a=get_reg(d_r,dsize,R), b2=rm_read(dsize,R);
      int64_t sa=dsize==8?(int64_t)a:dsize==4?(int32_t)a:(int16_t)a;
      int64_t sb=dsize==8?(int64_t)b2:dsize==4?(int32_t)b2:(int16_t)b2;
      uint64_t res;
      if(dsize==8){ uint64_t lo,hi; mul128(a,b2,&lo,&hi); res=lo;
        int ov=!(hi==(sa<0||sb<0?~0ULL:0)&&
                 ((sa<0)!=(sb<0)?(int64_t)res<=0:(int64_t)res>=0))&&
               !(sa==0||sb==0);
        /* simpler overflow: full product sign-extension check */
        uint64_t expect=(int64_t)res<0?~0ULL:0;
        ov=hi!=expect;
        set_reg(d_r,8,res,R); set_szp(res,8);
        rflags&=~(CF|OF); if(ov)rflags|=CF|OF;
      }else{
        int64_t full=sa*sb; res=(uint64_t)full&sz_mask(dsize);
        set_reg(d_r,dsize,res,R); set_szp(res,dsize);
        rflags&=~(CF|OF);
        int64_t trunc=dsize==4?(int32_t)res:(int16_t)res;
        if(full!=trunc)rflags|=CF|OF;
      }
      return 0; }
    if(op2==0xA3||op2==0xAB||op2==0xB3||op2==0xBB||op2==0xBA){
      int bit,sub=0;
      if(op2==0xBA){ decode_rm(asize,rex,1); uint32_t imm=(uint32_t)fetch_(1);
        sub=d_r&7; bit=imm%(8*dsize); }
      else{ decode_rm(asize,rex,0);
        bit=(int)(get_reg(d_r,dsize,R)%(8*dsize)); }
      uint64_t val=rm_read(dsize,R);
      int bitval=(val>>bit)&1;
      if(bitval)rflags|=CF; else rflags&=~CF;
      int do_set=op2==0xAB||(op2==0xBA&&sub==5);
      int do_clr=op2==0xB3||(op2==0xBA&&sub==6);
      int do_tgl=op2==0xBB||(op2==0xBA&&sub==7);
      if(do_set)val|=1ULL<<bit;
      else if(do_clr)val&=~(1ULL<<bit);
      else if(do_tgl)val^=1ULL<<bit;
      if(do_set||do_clr||do_tgl)rm_write(dsize,val,R);
      return 0; }
    if(op2==0xA4||op2==0xA5||op2==0xAC||op2==0xAD){
      decode_rm(asize,rex,0);
      int cnt=((op2==0xA4||op2==0xAC)?(int)fetch_(1):(int)get_reg(RCX,1,R))&63;
      uint64_t val=rm_read(dsize,R), src=get_reg(d_r,dsize,R);
      int bits=8*dsize;
      if(cnt){
        uint64_t res;
        if(dsize==8)
          res=(op2==0xA4||op2==0xA5)
            ? (val<<cnt)|(cnt<64?src>>(64-cnt):0)
            : (val>>cnt)|(cnt<64?src<<(64-cnt):0);
        else if(op2==0xA4||op2==0xA5)
          res=((val<<cnt)|(cnt<bits?src>>(bits-cnt):0))&sz_mask(dsize);
        else
          res=((val>>cnt)|(cnt<bits?(src&sz_mask(cnt/8>0?cnt/8:1))<<(bits-cnt):0))
              &sz_mask(dsize);
        /* note: cnt<bits path above approximates JS for cnt not multiple of 8
           only when dsize<8; fix exact: */
        if(dsize<8&&(op2==0xAC||op2==0xAD)&&cnt<bits)
          res=((val>>cnt)|((src&((1ULL<<cnt)-1))<<(bits-cnt)))&sz_mask(dsize);
        rm_write(dsize,res,R); set_szp(res,dsize);
      }
      return 0; }
    if(op2==0xB0||op2==0xB1){ int sz=op2==0xB0?1:dsize;
      decode_rm(asize,rex,0); uint64_t cur=rm_read(sz,R);
      uint64_t acc=get_reg(RAX,sz,R);
      alu(7,acc,cur,sz);
      if(acc==cur)rm_write(sz,get_reg(d_r,sz,R),R);
      else set_reg(RAX,sz,cur,R);
      return 0; }
    if(op2==0xC0||op2==0xC1){ int sz=op2==0xC0?1:dsize;
      decode_rm(asize,rex,0); uint64_t cur=rm_read(sz,R);
      uint64_t gv=get_reg(d_r,sz,R);
      uint64_t res=alu(0,cur,gv,sz);
      rm_write(sz,res,R); set_reg(d_r,sz,cur,R); return 0; }
    if(op2>=0xC8&&op2<=0xCF){ int i=(op2&7)+((rex&1)?8:0);
      uint32_t v=(uint32_t)get_reg(i,4,R);
      set_reg(i,4,((v&255)<<24)|((v&0xFF00)<<8)|((v>>8)&0xFF00)|(v>>24),R);
      return 0; }
    if(is_sse_op(op2))return sse_op(op2,op66,rep,repne,asize,rex);
    if(op2==0xAE){ decode_rm(asize,rex,0); return 0; }
    if(op2==0x00||op2==0x01){ decode_rm(asize,rex,0); int sub=d_r&7;
      if(op2==0x01&&(sub==2||sub==3)){
        uint64_t addr=d_k==1?d_v:0;
        uint32_t limit=(uint32_t)rd(addr,2);
        uint64_t base=rd(addr+2,mode==64?8:4);
        if(sub==2){gdtr_base=base;gdtr_lim=limit;}
        else{idtr_base=base;idtr_lim=limit;}
      }
      return 0; }
    stop_op=0x0F00|op2; return STOP_UNSUPPORTED;
  }
  /* ALU pattern 00-3D */
  if(op<0x40&&(op&7)<6){
    int aluop=op>>3,form=op&7;
    if(form<=3){ int sz=(form==0||form==2)?1:dsize;
      decode_rm(asize,rex,0);
      if(form<=1){ uint64_t av=rm_read(sz,R),bv=get_reg(d_r,sz,R);
        uint64_t res=alu(aluop,av,bv,sz);
        if(aluop!=7)rm_write(sz,res,R);
      }else{ uint64_t av=get_reg(d_r,sz,R),bv=rm_read(sz,R);
        uint64_t res=alu(aluop,av,bv,sz);
        if(aluop!=7)set_reg(d_r,sz,res,R); }
      return 0; }
    int sz=form==4?1:dsize;
    int64_t imm=fetch_s(sz<4?sz:4);
    uint64_t av=get_reg(RAX,sz,R);
    uint64_t res=alu(aluop,av,(uint64_t)imm,sz);
    if(aluop!=7)set_reg(RAX,sz,res,R);
    return 0;
  }
  if(mode!=64&&op>=0x40&&op<=0x47){ int i=op&7;
    uint32_t cf=rflags&CF;
    uint64_t res=alu(0,get_reg(i,dsize,R),1,dsize);
    rflags=(rflags&~CF)|cf; set_reg(i,dsize,res,R); return 0; }
  if(mode!=64&&op>=0x48&&op<=0x4F){ int i=op&7;
    uint32_t cf=rflags&CF;
    uint64_t res=alu(5,get_reg(i,dsize,R),1,dsize);
    rflags=(rflags&~CF)|cf; set_reg(i,dsize,res,R); return 0; }
  if(op>=0x50&&op<=0x57){ int idx=(op&7)+((rex&1)?8:0);
    push_val(get_reg(idx,mode==64?8:mode==32?4:2,0),0); return 0; }
  if(op>=0x58&&op<=0x5F){ set_reg((op&7)+((rex&1)?8:0),8,pop_val(0),0); return 0; }
  if(op==0x60&&mode!=64){ int sz=mode==16?2:4; uint64_t sp=reg_[RSP];
    int order1[4]={RAX,RCX,RDX,RBX},order2[3]={RBP,RSI,RDI};
    for(int i=0;i<4;i++)push_val(get_reg(order1[i],sz,0),sz);
    push_val(sp,sz);
    for(int i=0;i<3;i++)push_val(get_reg(order2[i],sz,0),sz);
    return 0; }
  if(op==0x61&&mode!=64){ int sz=mode==16?2:4;
    set_reg(RDI,8,pop_val(sz),0); set_reg(RSI,8,pop_val(sz),0);
    set_reg(RBP,8,pop_val(sz),0); pop_val(sz);
    set_reg(RBX,8,pop_val(sz),0); set_reg(RDX,8,pop_val(sz),0);
    set_reg(RCX,8,pop_val(sz),0); set_reg(RAX,8,pop_val(sz),0); return 0; }
  if(op==0x63&&mode==64){ decode_rm(asize,rex,0);
    set_reg(d_r,8,(uint64_t)(int64_t)(int32_t)rm_read(4,R),R); return 0; }
  if(op==0x68){ push_val((uint64_t)fetch_s(dsize<8?dsize:4),0); return 0; }
  if(op==0x6A){ push_val((uint64_t)fetch_s(1),0); return 0; }
  if(op==0x69||op==0x6B){
    int ilen=op==0x69?(dsize>=4?4:2):1;
    decode_rm(asize,rex,ilen); int64_t imm=fetch_s(ilen);
    uint64_t a=rm_read(dsize,R);
    int64_t sa=dsize==8?(int64_t)a:dsize==4?(int32_t)a:(int16_t)a;
    uint64_t res;
    if(dsize==8){ uint64_t lo,hi; mul128(a,(uint64_t)imm,&lo,&hi); res=lo; }
    else res=(uint64_t)(sa*imm)&sz_mask(dsize);
    set_reg(d_r,dsize,res,R); set_szp(res,dsize); return 0; }
  if(op>=0x70&&op<=0x7F){ int64_t rel=fetch_s(1);
    if(cond_true(op&0xF))rip=(rip+rel)&rip_mask;
    return 0; }
  if(op==0x80||op==0x81||op==0x83){
    int sz=op==0x80?1:dsize;
    int ilen=(op==0x80||op==0x83)?1:(dsize>=4?4:2);
    decode_rm(asize,rex,ilen); int sub=d_r&7;
    int64_t imm=op==0x83?fetch_s(1):(int64_t)fetch_(ilen);
    uint64_t av=rm_read(sz,R);
    uint64_t res=alu(sub,av,(uint64_t)imm,sz);
    if(sub!=7)rm_write(sz,res,R);
    return 0; }
  if(op==0x84||op==0x85){ int sz=op==0x84?1:dsize;
    decode_rm(asize,rex,0);
    alu(4,rm_read(sz,R),get_reg(d_r,sz,R),sz); return 0; }
  if(op==0x86||op==0x87){ int sz=op==0x86?1:dsize;
    decode_rm(asize,rex,0);
    uint64_t a=rm_read(sz,R),b2=get_reg(d_r,sz,R);
    rm_write(sz,b2,R); set_reg(d_r,sz,a,R); return 0; }
  if(op==0x88||op==0x89||op==0x8A||op==0x8B){
    int sz=(op==0x88||op==0x8A)?1:dsize;
    decode_rm(asize,rex,0);
    if(op==0x88||op==0x89)rm_write(sz,get_reg(d_r,sz,R),R);
    else set_reg(d_r,sz,rm_read(sz,R),R);
    return 0; }
  if(op==0x8C){ decode_rm(asize,rex,0);
    int idx=d_r&7; rm_write(2,idx<6?seg[idx]:0,R); return 0; }
  if(op==0x8E){ decode_rm(asize,rex,0);
    int idx=d_r&7; uint32_t sel=(uint32_t)rm_read(2,R);
    if(idx<6){ seg[idx]=(uint16_t)sel;
      seg_base[idx]=mode==16?sel*16:0; }
    return 0; }
  if(op==0x8D){ decode_rm(asize,rex,0);
    set_reg(d_r,dsize,d_v-seg_base[SEG_DS],R); return 0; }
  if(op==0x8F){ decode_rm(asize,rex,0);
    rm_write(dsize,pop_val(0),R); return 0; }
  if(op==0x90)return 0;
  if(op>=0x91&&op<=0x97){ int i=(op&7)+((rex&1)?8:0);
    uint64_t a=get_reg(RAX,dsize,R),b2=get_reg(i,dsize,R);
    set_reg(RAX,dsize,b2,R); set_reg(i,dsize,a,R); return 0; }
  if(op==0x98){
    if(dsize==2)set_reg(RAX,2,(uint64_t)(int64_t)(int8_t)get_reg(RAX,1,R),R);
    else if(dsize==4)set_reg(RAX,4,(uint64_t)(int64_t)(int16_t)get_reg(RAX,2,R),R);
    else set_reg(RAX,8,(uint64_t)(int64_t)(int32_t)get_reg(RAX,4,R),R);
    return 0; }
  if(op==0x99){ uint64_t v=get_reg(RAX,dsize,R);
    int neg=dsize==8?(int64_t)v<0:!!(v&(1ULL<<(8*dsize-1)));
    set_reg(RDX,dsize,neg?~0ULL:0,R); return 0; }
  if(op==0x9C){ push_val(rflags,0); return 0; }
  if(op==0x9D){ rflags=((uint32_t)pop_val(0)&0x3F7FD5)|2; return 0; }
  if(op>=0xA0&&op<=0xA3){ int sz=(op==0xA0||op==0xA2)?1:dsize;
    uint64_t addr=fetch_(asize);
    if(op==0xA0||op==0xA1)set_reg(RAX,sz,rd(seg_base[SEG_DS]+addr,sz),R);
    else wr(seg_base[SEG_DS]+addr,get_reg(RAX,sz,R),sz);
    return 0; }
  if(op==0xA4||op==0xA5||op==0xAA||op==0xAB||op==0xAC||op==0xAD||
     op==0xAE||op==0xAF){ string_op(op,dsize,asize,rep,repne); return 0; }
  if(op==0xA8||op==0xA9){ int sz=op==0xA8?1:dsize;
    int64_t imm=fetch_s(sz<4?sz:4);
    alu(4,get_reg(RAX,sz,R),(uint64_t)imm,sz); return 0; }
  if(op>=0xB0&&op<=0xB7){
    set_reg((op&7)+((rex&1)?8:0),1,fetch_(1),R); return 0; }
  if(op>=0xB8&&op<=0xBF){
    set_reg((op&7)+((rex&1)?8:0),dsize,fetch_(dsize),R); return 0; }
  if(op==0xC0||op==0xC1||op==0xD0||op==0xD1||op==0xD2||op==0xD3){
    int sz=(op==0xC0||op==0xD0||op==0xD2)?1:dsize;
    decode_rm(asize,rex,(op==0xC0||op==0xC1)?1:0);
    int sub=d_r&7;
    int cnt=(op==0xC0||op==0xC1)?(int)fetch_(1):
            (op==0xD0||op==0xD1)?1:(int)get_reg(RCX,1,R);
    cnt&=mode==64?63:31;
    uint64_t val=rm_read(sz,R);
    if(cnt)rm_write(sz,shift_op(sub,val,cnt,sz),R);
    return 0; }
  if(op==0xC2||op==0xC3){ uint32_t imm=op==0xC2?(uint32_t)fetch_(2):0;
    rip=pop_val(0);
    if(imm)reg_[RSP]+=imm;
    return 0; }
  if(op==0xC6||op==0xC7){ int sz=op==0xC6?1:dsize;
    int ilen=sz<8?sz:4;
    decode_rm(asize,rex,ilen);
    int64_t imm=sz==8?fetch_s(4):(int64_t)fetch_(ilen);
    rm_write(sz,(uint64_t)imm,R); return 0; }
  if(op==0xC8){ fetch_(2); fetch_(1);
    push_val(get_reg(RBP,8,0),0); reg_[RBP]=reg_[RSP]; return 0; }
  if(op==0xC9){ reg_[RSP]=reg_[RBP]; set_reg(RBP,8,pop_val(0),0); return 0; }
  if(op==0xCC)return STOP_UNSUPPORTED;
  if(op==0xCD){ uint32_t num=(uint32_t)fetch_(1);
    if(mode==16){ bios_int(num); return 0; }
    stop_op=0xCD00|num; return STOP_INT; }
  if(op==0xCF){ rip=pop_val(0);
    seg[SEG_CS]=(uint16_t)pop_val(0);
    rflags=((uint32_t)pop_val(0)&0x3F7FD5)|2; return 0; }
  if(op>=0xE0&&op<=0xE3){ int64_t rel=fetch_s(1);
    if(op!=0xE3){
      uint64_t mask=mode==64?~0ULL:mode==32?0xFFFFFFFFULL:0xFFFFULL;
      reg_[RCX]=(reg_[RCX]-1)&mask; }
    uint64_t cmask=sz_mask(asize);
    int take=(reg_[RCX]&cmask)!=0;
    if(op==0xE3)take=!take;
    if(op==0xE0)take=take&&!(rflags&ZF);
    if(op==0xE1)take=take&&!!(rflags&ZF);
    if(take)rip=(rip+rel)&(mode==64?~0ULL:0xFFFFFFFFULL);
    return 0; }
  if(op==0xE4||op==0xE5||op==0xE6||op==0xE7||op==0xEC||op==0xED||
     op==0xEE||op==0xEF){
    int sz=(op==0xE4||op==0xE6||op==0xEC||op==0xEE)?1:dsize;
    uint32_t port=(op>=0xE4&&op<=0xE7)?(uint32_t)fetch_(1)
                                      :(uint32_t)get_reg(RDX,2,0);
    if(op==0xE4||op==0xE5||op==0xEC||op==0xED)
      set_reg(RAX,sz,port_in(port,sz),R);
    else if(port_out(port,get_reg(RAX,sz,R),sz))return STOP_POWEROFF;
    return 0; }
  if(op==0xE8){ int64_t rel=fetch_s(mode!=16?4:2);
    push_val(rip,0); rip=(rip+rel)&rip_mask; return 0; }
  if(op==0xE9){ int64_t rel=fetch_s(mode!=16?4:2);
    rip=(rip+rel)&rip_mask; return 0; }
  if(op==0xEA){ uint64_t off; uint32_t sel;
    if(mode==16){ off=fetch_(2); sel=(uint32_t)fetch_(2); }
    else{ off=fetch_(4); sel=(uint32_t)fetch_(2); }
    far_jump(sel,off); return 0; }
  if(op==0xEB){ int64_t rel=fetch_s(1);
    rip=(rip+rel)&rip_mask; return 0; }
  if(op==0xF4){
    if(rflags&IF){ ticks++;
      if(mode==64&&!(pic_mask[0]&1)&&deliver_irq(0))return 0; }
    return STOP_HLT; }
  if(op==0xF5){ rflags^=CF; return 0; }
  if(op==0xF6||op==0xF7){ int sz=op==0xF6?1:dsize;
    decode_rm(asize,rex,0); int sub=d_r&7;
    if(sub==0&&d_k==1&&d_rip_rel)d_v+=sz;
    uint64_t val=rm_read(sz,R);
    if(sub==0){ uint64_t imm=fetch_(sz); alu(4,val,imm,sz); return 0; }
    if(sub==2){ rm_write(sz,~val,R); return 0; }
    if(sub==3){ uint64_t res=alu(5,0,val,sz);
      rm_write(sz,res,R); if(val)rflags|=CF; return 0; }
    if(sub==4||sub==5){
      uint64_t a=get_reg(RAX,sz,R);
      uint64_t lo,hi;
      if(sz==8){
        if(sub==5){ /* signed: compute unsigned then adjust */
          mul128(a,val,&lo,&hi);
          if((int64_t)a<0)hi-=val;
          if((int64_t)val<0)hi-=a;
        }else mul128(a,val,&lo,&hi);
        set_szp(lo,8);
        set_reg(RAX,8,lo,R); set_reg(RDX,8,hi,R);
      }else if(sz==4){
        uint64_t full;
        if(sub==5)full=(uint64_t)((int64_t)(int32_t)a*(int64_t)(int32_t)val);
        else full=(uint64_t)(uint32_t)a*(uint32_t)val;
        lo=full&0xFFFFFFFFULL; hi=full>>32;
        set_szp(lo,4);
        set_reg(RAX,4,lo,R); set_reg(RDX,4,hi,R);
      }else if(sz==2){
        uint32_t full;
        if(sub==5)full=(uint32_t)((int32_t)(int16_t)a*(int32_t)(int16_t)val);
        else full=(uint32_t)(uint16_t)a*(uint16_t)val;
        set_szp(full&0xFFFF,2);
        set_reg(RAX,2,full&0xFFFF,R); set_reg(RDX,2,full>>16,R);
      }else{ /* sz==1: AX = AL * r/m8 */
        uint32_t full;
        if(sub==5)full=(uint32_t)((int32_t)(int8_t)a*(int32_t)(int8_t)val);
        else full=(uint32_t)(uint8_t)a*(uint8_t)val;
        set_szp(full&0xFF,1);
        set_reg(RAX,2,full&0xFFFF,R);
      }
      return 0; }
    if(sub==6||sub==7){
      if(!val)return STOP_DIVZERO;
      if(sz==1){
        uint32_t dvd=(uint32_t)get_reg(RAX,2,R); int32_t q,rem;
        if(sub==7){ int32_t sd=(int16_t)dvd,sv=(int8_t)val;
          q=sd/sv; rem=sd-q*sv; }
        else{ q=dvd/val; rem=dvd%val; }
        reg_[RAX]=(reg_[RAX]&~0xFFFFULL)|(((uint32_t)(rem&255)<<8)|(q&255));
      }else if(sz==8){
        uint64_t nhi=get_reg(RDX,8,R),nlo=get_reg(RAX,8,R);
        uint64_t q,rem;
        if(sub==7){
          int neg_d=(int64_t)nhi<0, neg_v=(int64_t)val<0;
          uint64_t ahi=nhi,alo=nlo,av=val;
          if(neg_d){ alo=~nlo+1; ahi=~nhi+(alo==0); }
          if(neg_v)av=~val+1;
          div128(ahi,alo,av,&q,&rem);
          if(neg_d!=neg_v)q=~q+1;
          if(neg_d)rem=~rem+1;
        }else div128(nhi,nlo,val,&q,&rem);
        set_reg(RAX,8,q,R); set_reg(RDX,8,rem,R);
      }else{ /* sz 2 or 4 */
        int bits=8*sz;
        uint64_t dvd=(get_reg(RDX,sz,R)<<bits)|get_reg(RAX,sz,R);
        uint64_t q,rem;
        if(sub==7){
          int64_t sd=sz==4?(int64_t)dvd:
            (dvd&(1ULL<<31))?(int64_t)dvd-(1LL<<32):(int64_t)dvd;
          int64_t sv=sz==4?(int32_t)val:(int16_t)val;
          q=(uint64_t)(sd/sv); rem=(uint64_t)(sd-(sd/sv)*sv);
        }else{ q=dvd/val; rem=dvd%val; }
        set_reg(RAX,sz,q,R); set_reg(RDX,sz,rem,R);
      }
      return 0; }
    stop_op=op; return STOP_UNSUPPORTED; }
  if(op==0xF8){ rflags&=~CF; return 0; }
  if(op==0xF9){ rflags|=CF; return 0; }
  if(op==0xFA){ rflags&=~IF; return 0; }
  if(op==0xFB){ rflags|=IF; return 0; }
  if(op==0xFC){ rflags&=~DF; return 0; }
  if(op==0xFD){ rflags|=DF; return 0; }
  if(op==0xFE||op==0xFF){ int sz=op==0xFE?1:dsize;
    decode_rm(asize,rex,0); int sub=d_r&7;
    if(sub==0||sub==1){ uint32_t cf=rflags&CF;
      uint64_t res=alu(sub==0?0:5,rm_read(sz,R),1,sz);
      rflags=(rflags&~CF)|cf;
      rm_write(sz,res,R); return 0; }
    if(op==0xFF&&sub==2){
      uint64_t target=rm_read(mode==64?8:sz,R);
      push_val(rip,0); rip=target; return 0; }
    if(op==0xFF&&sub==4){ rip=rm_read(mode==64?8:sz,R); return 0; }
    if(op==0xFF&&(sub==3||sub==5)){
      uint64_t addr=d_v; int osz=mode!=16?4:2;
      uint64_t off=rd(addr,osz); uint32_t sel=(uint32_t)rd(addr+osz,2);
      if(sub==3){ push_val(seg[SEG_CS],0); push_val(rip,0); }
      far_jump(sel,off); return 0; }
    if(op==0xFF&&sub==6){ push_val(rm_read(sz,R),0); return 0; }
    stop_op=op; return STOP_UNSUPPORTED; }
  UNSUPPORTED;
}

/* ---------------- run loop + host API ---------------- */
static uint64_t last_tick_insn;
int vc_run(uint32_t budget){
  uint64_t end=insns+budget;
  uint32_t to_tick=20000-(uint32_t)(insns%20000);
  if(!insns)to_tick=20000;
  while(insns<end){
    if(--to_tick==0){
      to_tick=20000; ticks++;
      /* IRQ12 mouse first: 3-byte PS/2 packets need 3 IRQs, guest reads
         1 byte per IRQ. Previously q_mouse never raised an IRQ, so the
         guest cursor could never move (Ben, 17 Dec 2026). */
      if(qlen(&q_mouse)&&mode==64&&(rflags&IF)&&!(pic_mask[0]&4)&&!(pic_mask[1]&0x10)){
        if(deliver_irq(12))irq12_count++;else irq12_fail++;}
      else if(qlen(&q_kbd)&&mode==64&&(rflags&IF)&&!(pic_mask[0]&2))
        deliver_irq(1);
      else if(mode==64&&(rflags&IF)&&!(pic_mask[0]&1))deliver_irq(0);
    }
    int r=step();
    insns++;
    if(r){ stop_reason=r; return r; }
  }
  stop_reason=STOP_BUDGET;
  return STOP_BUDGET;
}
void vc_init(int vw,int vh){
  mem_zero(ram,sizeof(ram));
  mem_zero(fb,sizeof(fb));
  mem_zero(reg_,sizeof(reg_));
  mem_zero(xmm,sizeof(xmm));
  mem_zero(seg,sizeof(seg));
  mem_zero(seg_base,sizeof(seg_base));
  mem_zero(cr_,sizeof(cr_)); cr_[0]=0x10;
  mem_zero(msr,sizeof(msr));
  mem_zero(nic_regs,sizeof(nic_regs));
  mem_zero(tcp_st,sizeof(tcp_st));
  mem_zero(apic_regs,sizeof(apic_regs));
  mem_zero(ioapic_regs,sizeof(ioapic_regs));
  apic_regs[0x30/4]=0x00050014;
  ioapic_regs[1]=0x00170020;
  mem_zero(usb_regs,sizeof(usb_regs));
  mem_zero(audio_regs,sizeof(audio_regs));
  mem_zero(&ata,sizeof(ata)); ata.status=0x40;
  q_serial_in.head=q_serial_in.tail=0;
  q_kbd.head=q_kbd.tail=0;
  q_mouse.head=q_mouse.tail=0;
  for(int i=0;i<4;i++)q_com_in[i].head=q_com_in[i].tail=0;
  q_nic_rx.head=q_nic_rx.tail=0;
  serial_len=0; serial_total=0;
  rip=0x7c00; rflags=2; mode=16;
  gdtr_base=idtr_base=0; gdtr_lim=idtr_lim=0;
  insns=0; ticks=0; last_tick_insn=(uint64_t)-1;
  stop_reason=0; stop_pc=0; stop_op=0;
  vesa_mode=0; vesa_max_w=vw?vw:1280; vesa_max_h=vh?vh:1024;
  rtc_reg=0; port92_=0; ps2_cmd=-1; ps2_cfg=0x47;
  pic_mask[0]=pic_mask[1]=0xFF;
  pci_addr=0;
  nic_rx_head=nic_tx_head=nic_frames_tx=nic_frames_rx=0;
  /* default RTC: 2026-12-17 07:00:00 until host sets real time */
  rtc_vals[0]=0;rtc_vals[2]=0;rtc_vals[4]=7;rtc_vals[7]=17;
  rtc_vals[8]=12;rtc_vals[9]=26;
  if(!disk_len){ disk_len=1024*512; mem_zero(disk,disk_len); }
}
uint8_t* vc_ram_ptr(void){ return ram; }
uint32_t vc_ram_size(void){ return RAM_SIZE; }
uint8_t* vc_disk_ptr(void){ return disk; }
uint32_t vc_disk_cap(void){ return DISK_CAP; }
void vc_set_disk_len(uint32_t n){ disk_len=n<=DISK_CAP?n:DISK_CAP; }
uint32_t vc_disk_len(void){ return disk_len; }
uint8_t* vc_serial_ptr(void){ return serial_out; }
uint32_t vc_serial_len(void){ return serial_len; }
uint8_t* vc_fb_ptr(void){ return fb; }
int vc_fb_w(void){ int w,h; return vesa_mode&&vesa_lookup(vesa_mode,&w,&h)?w:FB_W; }
int vc_fb_h(void){ int w,h; return vesa_mode&&vesa_lookup(vesa_mode,&w,&h)?h:FB_H; }
uint32_t vc_insns_lo(void){ return (uint32_t)insns; }
uint32_t vc_insns_hi(void){ return (uint32_t)(insns>>32); }
int vc_mode(void){ return mode; }
uint32_t vc_rip_lo(void){ return (uint32_t)rip; }
int vc_stop_reason(void){ return stop_reason; }
uint32_t vc_stop_op(void){ return stop_op; }
uint32_t vc_nic_tx(void){ return nic_frames_tx; }
uint32_t vc_nic_rx(void){ return nic_frames_rx; }
void vc_push_serial(int b){ qpush(&q_serial_in,(uint8_t)b); }
void vc_push_key(int sc){ qpush(&q_kbd,(uint8_t)sc); }
void vc_push_mouse(int b){ qpush(&q_mouse,(uint8_t)b); }
uint32_t vc_mouse_q(void){ return (uint32_t)qlen(&q_mouse); }
uint32_t vc_irq12_count(void){ return irq12_count; }
uint32_t vc_irq12_fail(void){ return irq12_fail; }
uint32_t vc_pic_masks(void){ return pic_mask[0]|(pic_mask[1]<<8); }
void vc_set_rtc(int sec,int min,int hour,int day,int month,int year){
  rtc_vals[0]=sec;rtc_vals[2]=min;rtc_vals[4]=hour;
  rtc_vals[7]=day;rtc_vals[8]=month;rtc_vals[9]=year%100;
}
