/* AIOS v1 base: serial, print, sha256, ledger, memory, interrupts, PS/2. */
#include "k.h"
int slen(const char*s){int n=0;while(s[n])n++;return n;}
int seq(const char*a,const char*b){int i=0;while(a[i]&&a[i]==b[i])i++;return a[i]==b[i];}
int starts(const char*s,const char*p){int i=0;while(p[i]){if(s[i]!=p[i])return 0;i++;}return 1;}
void scopy(char*d,const char*s,int max){int i=0;while(s[i]&&i<max-1){d[i]=s[i];i++;}d[i]=0;}
void smemset(void*d,int v,u64 n){u8*p=d;for(u64 i=0;i<n;i++)p[i]=(u8)v;}
void smemcpy(void*d,const void*s,u64 n){u8*dd=d;const u8*ss=s;for(u64 i=0;i<n;i++)dd[i]=ss[i];}
int atoi_k(const char*s){int v=0,neg=0;while(*s==' ')s++;if(*s=='-'){neg=1;s++;}
 while(*s>='0'&&*s<='9'){v=v*10+(*s-'0');s++;}return neg?-v:v;}

#define COM1 0x3f8
void serial_init(void){outb(COM1+1,0);outb(COM1+3,0x80);outb(COM1,1);outb(COM1+1,0);
 outb(COM1+3,3);outb(COM1+2,0xc7);outb(COM1+4,0x0b);}
void serial_putc(char c){while(!(inb(COM1+5)&0x20)){}outb(COM1,(u8)c);}
int serial_ready(void){return inb(COM1+5)&1;}
char serial_getc(void){return (char)inb(COM1);}

static char linebuf[256];static int linepos=0;
static void putc_all(char c){
 if(c=='\n'){serial_putc('\r');serial_putc('\n');linebuf[linepos]=0;
  if(linepos)gui_line(linebuf);linepos=0;gui_dirty=1;}
 else{serial_putc(c);if(linepos<220)linebuf[linepos++]=c;}}
void print(const char*s){for(int i=0;s[i];i++)putc_all(s[i]);}
void print_u64(u64 v){char b[24];int i=0;if(!v){putc_all('0');return;}
 while(v){b[i++]='0'+(v%10);v/=10;}while(i)putc_all(b[--i]);}
void print_i64(i64 v){if(v<0){putc_all('-');print_u64((u64)(-v));}else print_u64((u64)v);}
void print_hex(u64 v,int digits){const char*h="0123456789abcdef";
 for(int i=digits-1;i>=0;i--)putc_all(h[(v>>(i*4))&15]);}
void print_ip(u32 ip){for(int i=0;i<4;i++){print_u64((ip>>(i*8))&255);if(i<3)putc_all('.');}}

/* sha256 via crypto.c implementation (proven in-emulator; the old
   local copy compiled to SSE movaps that returned zeros under WASM) */
#include "crypto.h"
void sha256(const u8*data,int len,u8 out[32]){crypto_sha256(data,(cu64)len,out);}

struct entry ledger[LEDGER_MAX];int ledger_n=0;u64 session_id=0;
void ledger_add(const char*actor,const char*op){
 if(ledger_n>=LEDGER_MAX){print("ledger full\n");return;}
 struct entry*e=&ledger[ledger_n];e->seq=ledger_n;e->tsc=rdtsc();
 scopy(e->actor,actor,16);scopy(e->op,op,64);
 if(ledger_n)smemcpy(e->prev,ledger[ledger_n-1].hash,32);
 else smemset(e->prev,0,32);
 u8 buf[160];int n=0;smemcpy(buf,e->prev,32);n=32;
 for(int i=0;i<8;i++)buf[n++]=(e->tsc>>(i*8))&255;
 for(int i=0;actor[i];i++)buf[n++]=actor[i];
 for(int i=0;op[i];i++)buf[n++]=op[i];
 sha256(buf,n,e->hash);ledger_n++;
 state_save_ledger_entry(ledger_n-1);}
static void print_hash(const u8*h){for(int i=0;i<8;i++)print_hex(h[i],2);print("..");}
void ledger_export(void){
 for(int i=0;i<ledger_n;i++){struct entry*e=&ledger[i];
  print("LEDGER seq=");print_u64(e->seq);print(" actor=");print(e->actor);
  print(" op=");print(e->op);print(" prev=");print_hash(e->prev);
  print(" hash=");print_hash(e->hash);print("\n");}}

#define RAM_TOP 0x10000000ULL /* 256MiB guest RAM (steroids); identity paging covers 4GiB */
#define FRAME_BASE 0x3C00000ULL /* above heap, below RAM top */
static u8 frame_bitmap[(RAM_TOP-FRAME_BASE)/4096/8];
u64 frames_used=0,heap_used=0;
u64 frame_alloc(void){u64 total=(RAM_TOP-FRAME_BASE)/4096;
 for(u64 i=0;i<total;i++)if(!(frame_bitmap[i/8]&(1<<(i%8)))){
  frame_bitmap[i/8]|=(1<<(i%8));frames_used++;return FRAME_BASE+i*4096;}
 return 0;}
void frame_free(u64 a){u64 i=(a-FRAME_BASE)/4096;
 if(frame_bitmap[i/8]&(1<<(i%8))){frame_bitmap[i/8]&=~(1<<(i%8));frames_used--;}}
struct block{u64 size;struct block*next;int free;};
static struct block*heap_head=0;
#define HEAP_BASE 0x2C00000ULL /* above scene buffer, clear of BSS */
void heap_init(void){heap_head=(struct block*)HEAP_BASE;
 heap_head->size=HEAP_SIZE-sizeof(struct block);heap_head->next=0;heap_head->free=1;}
void*kmalloc(u64 n){n=(n+15)&~15ULL;
 for(struct block*b=heap_head;b;b=b->next)if(b->free&&b->size>=n){
  if(b->size>n+sizeof(struct block)+16){struct block*nb=(struct block*)((u8*)b+sizeof(struct block)+n);
   nb->size=b->size-n-sizeof(struct block);nb->next=b->next;nb->free=1;b->next=nb;b->size=n;}
  b->free=0;heap_used+=n;return (u8*)b+sizeof(struct block);}
 return 0;}
void kfree(void*p){if(!p)return;struct block*b=(struct block*)((u8*)p-sizeof(struct block));
 if(!b->free){b->free=1;heap_used-=b->size;}}

struct idt_entry{u16 off_lo;u16 sel;u8 ist;u8 flags;u16 off_mid;u32 off_hi;u32 zero;}__attribute__((packed));
static struct idt_entry idt[256];
extern u64 isr_table[];
volatile u64 ticks=0;
char kbd_buf[128];volatile int kbd_head=0,kbd_tail=0;
static const char scancode_map[128]={0,27,'1','2','3','4','5','6','7','8','9','0','-','=',8,9,
 'q','w','e','r','t','y','u','i','o','p','[',']','\n',0,'a','s','d','f','g','h','j','k','l',';','\'','`',0,'\\',
 'z','x','c','v','b','n','m',',','.','/',0,'*',0,' '};
static int mouse_cycle=0;static u8 mouse_packet[3];static int mouse_first_packet=1;
int mouse_x=512,mouse_y=384,mouse_btn=0,mouse_clicked=0,mouse_released=0,mouse_click_x=512,mouse_click_y=384;
void isr_handler(u64 vec,u64*frame){
 if(vec==32){ticks++;}
 else if(vec==33){u8 sc=inb(0x60);static int shift=0,caps=0,ctrl=0,alt=0;
   if(sc==0x2a||sc==0x36)shift=1;else if(sc==0xaa||sc==0xb6)shift=0;
   else if(sc==0x1d)ctrl=1;else if(sc==0x9d)ctrl=0;
   else if(sc==0x38)alt=1;else if(sc==0xb8)alt=0;
   else if(sc==0x3a)caps=!caps;
   else if(sc<128&&scancode_map[sc]){char c=scancode_map[sc];
    if(ctrl&&c>='a'&&c<='z')c=(char)(c-'a'+1);
    else if(c>='a'&&c<='z'&&(shift^caps))c=(char)(c-'a'+'A');
    else if(shift){const char*from="1234567890-=[];'`\\,./";
     const char*to="!@#$%^&*()_+{}:\"~|<>?";
     for(int i=0;from[i];i++)if(c==from[i]){c=to[i];break;}}
    if(alt){kbd_buf[kbd_head&127]=27;kbd_head++;}
    kbd_buf[kbd_head&127]=c;kbd_head++;}}
 else if(vec==44){u8 data=inb(0x60);
   if(mouse_cycle==0&&!(data&8)){}
   else{mouse_packet[mouse_cycle++]=data;
    if(mouse_cycle==3){mouse_cycle=0;
     if(mouse_first_packet){mouse_first_packet=0;goto mouse_done;}
     int dx=mouse_packet[1];int dy=mouse_packet[2];
     if(mouse_packet[0]&0x10)dx-=256; if(mouse_packet[0]&0x20)dy-=256;
     mouse_x+=dx;mouse_y-=dy;
     if(mouse_x<0)mouse_x=0;if(mouse_x>FBW-2)mouse_x=FBW-2;
     if(mouse_y<0)mouse_y=0;if(mouse_y>FBH-2)mouse_y=FBH-2;
     int btn=mouse_packet[0]&1;
     if(btn&&!mouse_btn){mouse_clicked=1;mouse_click_x=mouse_x;mouse_click_y=mouse_y;}
     if(!btn&&mouse_btn)mouse_released=1;
     if(btn!=mouse_btn)gui_dirty=1;else gui_cursor_dirty=1;mouse_btn=btn;}
    mouse_done:;}}
 else if(vec<32){u64 cr2;__asm__ volatile("mov %%cr2,%0":"=r"(cr2));
   print("\nPANIC exception vector=");print_u64(vec);print(" cr2=0x");print_hex(cr2,16);
   print(" err=0x");print_hex(frame[12],8);print(" rip=0x");print_hex(frame[13],16);
   print("\nAIOS halted. Reboot to recover.\n");
   for(;;)__asm__ volatile("cli;hlt");}
 if(vec>=40)outb(0xa0,0x20);
 if(vec>=32)outb(0x20,0x20);}
void idt_init(void){
 for(int i=0;i<256;i++){u64 a=(i<34)?isr_table[i]:(i==44?isr_table[44]:0);
  idt[i].off_lo=a&0xffff;idt[i].sel=0x08;idt[i].ist=0;
  idt[i].flags=a?0x8e:0;idt[i].off_mid=(a>>16)&0xffff;idt[i].off_hi=(a>>32)&0xffffffff;idt[i].zero=0;}
 struct{u16 limit;u64 base;}__attribute__((packed))desc={sizeof(idt)-1,(u64)idt};
 __asm__ volatile("lidt %0"::"m"(desc));}
void pic_init(void){
 outb(0x20,0x11);outb(0xa0,0x11);outb(0x21,0x20);outb(0xa1,0x28);
 outb(0x21,4);outb(0xa1,2);outb(0x21,1);outb(0xa1,1);
 outb(0x21,0xf8);outb(0xa1,0xef);
 outb(0x43,0x36);outb(0x40,11931&255);outb(0x40,11931>>8);}
void delay_ticks(u64 n){u64 end=ticks+n;while(ticks<end)__asm__ volatile("hlt");}
static int ps2_wait_write(void){for(int i=0;i<100000;i++)if(!(inb(0x64)&2))return 1;return 0;}
static int ps2_wait_read(void){for(int i=0;i<100000;i++)if(inb(0x64)&1)return 1;return 0;}
void mouse_init(void){
 ps2_wait_write();outb(0x64,0xa8);
 ps2_wait_write();outb(0x64,0x20);ps2_wait_read();u8 cfg=inb(0x60);
 cfg|=2;cfg&=~0x20;
 ps2_wait_write();outb(0x64,0x60);ps2_wait_write();outb(0x60,cfg);
 ps2_wait_write();outb(0x64,0xd4);ps2_wait_write();outb(0x60,0xf6);ps2_wait_read();inb(0x60);
 ps2_wait_write();outb(0x64,0xd4);ps2_wait_write();outb(0x60,0xf4);ps2_wait_read();inb(0x60);
 /* flush stale ACK/self-test bytes so packet framing starts aligned */
 for(int i=0;i<1000;i++){if(inb(0x64)&1)inb(0x60);else break;}
 mouse_cycle=0;}
