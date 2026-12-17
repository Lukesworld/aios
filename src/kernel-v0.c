/* AIOS v0 kernel - from scratch, freestanding C + asm entry.
   Dual-plane: GUI framebuffer+PS/2 for Ben, COM1 serial shell for AI. */
typedef unsigned char u8; typedef unsigned short u16;
typedef unsigned int u32; typedef unsigned long u64;
typedef long i64;
static inline void outb(u16 p,u8 v){__asm__ volatile("outb %0,%1"::"a"(v),"Nd"(p));}
static inline u8 inb(u16 p){u8 v;__asm__ volatile("inb %1,%0":"=a"(v):"Nd"(p));return v;}
static inline void io_wait(void){outb(0x80,0);}
static u64 rdtsc(void){u32 lo,hi;__asm__ volatile("rdtsc":"=a"(lo),"=d"(hi));return ((u64)hi<<32)|lo;}
static int slen(const char*s){int n=0;while(s[n])n++;return n;}
static int seq(const char*a,const char*b){int i=0;while(a[i]&&a[i]==b[i])i++;return a[i]==b[i];}
static int starts(const char*s,const char*p){int i=0;while(p[i]){if(s[i]!=p[i])return 0;i++;}return 1;}
static void scopy(char*d,const char*s,int max){int i=0;while(s[i]&&i<max-1){d[i]=s[i];i++;}d[i]=0;}

/* ---------- serial COM1 ---------- */
#define COM1 0x3f8
static void serial_init(void){outb(COM1+1,0);outb(COM1+3,0x80);outb(COM1,1);outb(COM1+1,0);
 outb(COM1+3,3);outb(COM1+2,0xc7);outb(COM1+4,0x0b);}
static void serial_putc(char c){while(!(inb(COM1+5)&0x20)){}outb(COM1,(u8)c);}
static int serial_ready(void){return inb(COM1+5)&1;}
static char serial_getc(void){return (char)inb(COM1);}

/* ---------- GUI: VESA 800x600x32 modern desktop (mode13 fallback flag) ---------- */
struct fb_info{u32 magic;u32 addr;u32 w;u32 h;u32 bpp;u32 pitch;};
static struct fb_info*FBI=(struct fb_info*)0x6100;
static volatile u8*FBB=0;static int FBW=800,FBH=600,fb_ok=0,fb_bpp=32,fb_pitch=3200;
#define RGB(r,g,b)(((u32)(r)<<16)|((u32)(g)<<8)|(u32)(b))
#define C_BG1 RGB(18,24,48)
#define C_BG2 RGB(38,64,120)
#define C_PANEL RGB(16,20,32)
#define C_WIN RGB(245,247,250)
#define C_TITLE RGB(37,99,235)
#define C_TITLE2 RGB(100,116,139)
#define C_TEXT RGB(15,23,42)
#define C_WHITE RGB(255,255,255)
#define C_ACCENT RGB(250,204,21)
#define C_ICON RGB(34,197,94)
#define C_SHADOW RGB(10,14,28)
static void px(int x,int y,u32 c){if(!fb_ok||x<0||x>=FBW||y<0||y>=FBH)return;
 volatile u8*p=FBB+y*fb_pitch+x*(fb_bpp/8);
 p[0]=c&255;p[1]=(c>>8)&255;p[2]=(c>>16)&255;if(fb_bpp==32)p[3]=0;}
static void rect(int x,int y,int w,int h,u32 c){for(int j=0;j<h;j++)for(int i=0;i<w;i++)px(x+i,y+j,c);}
static void rrect(int x,int y,int w,int h,int r,u32 c){
 rect(x+r,y,w-2*r,h,c);rect(x,y+r,w,h-2*r,c);
 for(int j=0;j<r;j++)for(int i=0;i<r;i++){int dx=r-1-i,dy=r-1-j;
  if(dx*dx+dy*dy<=r*r){px(x+i,y+j,c);px(x+w-1-i,y+j,c);px(x+i,y+h-1-j,c);px(x+w-1-i,y+h-1-j,c);}}}
static const char *font_chars="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,:;!?-+/()[]<>*=x#_%'\"";
static const u16 font_data[]={0x2bed,0x6bae,0x3923,0x6b6e,0x79a7,0x79a4,0x396b,0x5bed,0x7497,0x126a,0x5d35,0x4927,0x5fed,0x5ffd,0x2b6a,0x6ba4,0x2b73,0x6bad,0x388e,0x7492,0x5b6f,0x5b6a,0x5bfd,0x5aad,0x5a92,0x72a7,0x7b6f,0x2c97,0x62a7,0x628e,0x5bc9,0x798e,0x39aa,0x7292,0x2aaa,0x2ace,0x0,0x2,0x14,0x410,0x414,0x2482,0x6282,0x1c0,0x5d0,0x12a4,0x1491,0x4494,0x3493,0x6496,0x1511,0x4454,0x5540,0xe38,0x5aad,0x5f7d,0x7,0x52a5,0x2400,0x5a00};
static void gui_char(int x,int y,char c,u32 col,int scale){
 if(c>='a'&&c<='z')c=c-'a'+'A';
 int idx=-1;for(int i=0;font_chars[i];i++)if(font_chars[i]==c){idx=i;break;}
 if(idx<0)return;u16 g=font_data[idx];
 for(int r=0;r<5;r++)for(int cx=0;cx<3;cx++)
  if(g&(1<<(14-(r*3+cx))))rect(x+cx*scale,y+r*scale,scale,scale,col);}
static void gui_text(int x,int y,const char*s,u32 col,int scale){
 for(int i=0;s[i];i++)gui_char(x+i*4*scale,y,s[i],col,scale);}
static char gui_lines[16][72];static int gui_nlines=0;
static void gui_line(const char*s){
 if(gui_nlines>=16){for(int i=1;i<16;i++)scopy(gui_lines[i-1],gui_lines[i],72);gui_nlines=15;}
 scopy(gui_lines[gui_nlines++],s,72);}
static char editor_buf[8][56];static int editor_lines=1,editor_pos=0;
static char ai_lines[6][56];static int ai_nlines=0;
static void ai_line(const char*s){
 if(ai_nlines>=6){for(int i=1;i<6;i++)scopy(ai_lines[i-1],ai_lines[i],56);ai_nlines=5;}
 scopy(ai_lines[ai_nlines++],s,56);}
/* windows: 0 terminal 1 qpu 2 ledger 3 ai 4 editor 5 files */
struct win{int x,y,w,h;const char*title;int open;};
static struct win wins[6]={
 {120,70,470,300,"TERMINAL",1},{430,120,330,210,"QPU-12",1},
 {150,390,380,180,"LEDGER",1},{540,350,240,220,"AI ASSISTANT",1},
 {220,150,360,240,"EDITOR",0},{260,180,300,200,"FILES",0}};
static int focus_win=0;
struct icon{int y;const char*label;int win;u32 col;};
static struct icon icons[6]={{70,"TERM",0,RGB(37,99,235)},{140,"QPU12",1,RGB(168,85,247)},
 {210,"LEDGER",2,RGB(34,197,94)},{280,"AI",3,RGB(250,204,21)},
 {350,"EDITOR",4,RGB(249,115,22)},{420,"FILES",5,RGB(14,165,233)}};
static int mouse_x=400,mouse_y=300,mouse_btn=0,gui_dirty=1;
static void draw_window(int i){
 struct win*w=&wins[i];if(!w->open)return;
 rrect(w->x+6,w->y+8,w->w,w->h,10,C_SHADOW);
 rrect(w->x,w->y,w->w,w->h,10,C_WIN);
 rrect(w->x,w->y,w->w,30,10,i==focus_win?C_TITLE:C_TITLE2);
 rect(w->x,w->y+20,w->w,10,i==focus_win?C_TITLE:C_TITLE2);
 gui_text(w->x+14,w->y+9,w->title,C_WHITE,2);
 rect(w->x+w->w-24,w->y+9,12,12,RGB(239,68,68));
 if(i==0){for(int l=0;l<gui_nlines;l++)gui_text(w->x+12,w->y+42+l*15,gui_lines[l],C_TEXT,1);
  gui_text(w->x+12,w->y+w->h-20,"AIOS> SHELL ON COM1 + KEYBOARD",C_TITLE,1);}
 else if(i==1){gui_text(w->x+14,w->y+48,"GROVER SEARCH N=16",C_TEXT,2);
  gui_text(w->x+14,w->y+78,"MARKED STATE 0X A",C_TEXT,1);
  gui_text(w->x+14,w->y+96,"SIMULATED - QPU-12 HERITAGE",C_TEXT,1);
  rrect(w->x+14,w->y+130,110,36,8,C_ICON);gui_text(w->x+38,w->y+142,"RUN",C_WHITE,2);}
 else if(i==2){gui_text(w->x+14,w->y+44,"HASH-CHAINED MEMORY",C_TEXT,1);
  gui_text(w->x+14,w->y+66,"CLICK EXPORT TO SERIAL",C_TEXT,1);
  rrect(w->x+14,w->y+100,140,36,8,C_TITLE);gui_text(w->x+30,w->y+112,"EXPORT",C_WHITE,2);}
 else if(i==3){for(int l=0;l<ai_nlines;l++)gui_text(w->x+10,w->y+42+l*15,ai_lines[l],C_TEXT,1);
  gui_text(w->x+10,w->y+w->h-36,"TYPE: AI <MSG> IN TERMINAL",C_TITLE,1);
  gui_text(w->x+10,w->y+w->h-20,"AI CORE: SERIAL LINK LIVE",C_TEXT,1);}
 else if(i==4){for(int l=0;l<editor_lines;l++)gui_text(w->x+12,w->y+44+l*16,editor_buf[l],C_TEXT,2);
  gui_text(w->x+12,w->y+w->h-20,"CLICK WINDOW, TYPE, ESC DONE",C_TITLE,1);}
 else if(i==5){const char*f[]={"BOOT.IMG","KERNEL.BIN","README-AI.MD","PROGRAMS/ QPU12 VM","PROGRAMS/ LEDGER MEM","STATE/ LEDGER (V1 DISK)"};
  for(int l=0;l<6;l++)gui_text(w->x+14,w->y+48+l*24,f[l],C_TEXT,2);}}
static void gui_draw(void){
 if(!fb_ok){gui_dirty=0;return;}
 for(int y=0;y<FBH;y++){u32 c=(y<FBH/2)?C_BG1:C_BG2;rect(0,y,FBW,1,c);}
 rect(0,0,FBW,34,C_PANEL);
 gui_text(14,10,"AIOS",C_WHITE,2);gui_text(70,12,"BEN + AI COMPUTER",C_ACCENT,1);
 gui_text(FBW-190,12,"SERIAL AI LINK LIVE",C_WHITE,1);
 /* dock */
 rrect(12,52,76,470,14,C_PANEL);
 for(int i=0;i<6;i++){rrect(24,icons[i].y,52,52,12,icons[i].col);
  gui_text(24+(52-slen(icons[i].label)*4)/2,icons[i].y+58,icons[i].label,C_WHITE,1);}
 for(int i=0;i<6;i++)if(i!=focus_win)draw_window(i);
 draw_window(focus_win);
 rect(0,FBH-30,FBW,30,C_PANEL);
 gui_text(14,FBH-19,"CLICK ICONS + WINDOWS - QPU LEDGER AI EDITOR FILES",C_WHITE,1);
 for(int r=0;r<16;r++)for(int c=0;c<=r&&c<10;c++)px(mouse_x+c,mouse_y+r,C_WHITE);
 for(int r=0;r<16;r++)px(mouse_x,mouse_y+r,C_TEXT);
 gui_dirty=0;}
static void gui_init(void){
 if(FBI->magic==0xA105FB01&&(FBI->bpp==32||FBI->bpp==24)){FBB=(volatile u8*)(u64)FBI->addr;
  FBW=FBI->w;FBH=FBI->h;fb_bpp=FBI->bpp;fb_pitch=FBI->pitch;fb_ok=1;}}

/* ---------- print: serial always, GUI line buffer on newline ---------- */
static char linebuf[256];static int linepos=0;
static void putc_all(char c){
 if(c=='\n'){serial_putc('\r');serial_putc('\n');linebuf[linepos]=0;if(linepos)gui_line(linebuf);linepos=0;gui_dirty=1;}
 else{serial_putc(c);if(linepos<200)linebuf[linepos++]=c;}}
static void print(const char*s){for(int i=0;s[i];i++)putc_all(s[i]);}
static void print_u64(u64 v){char b[24];int i=0;if(!v){putc_all('0');return;}
 while(v){b[i++]='0'+(v%10);v/=10;}while(i)putc_all(b[--i]);}
static void print_hex(u64 v,int digits){const char*h="0123456789abcdef";
 for(int i=digits-1;i>=0;i--)putc_all(h[(v>>(i*4))&15]);}

/* ---------- SHA-256 (own implementation) ---------- */
static const u32 K256[64]={0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
#define ROR(x,n)(((x)>>(n))|((x)<<(32-(n))))
static void sha256(const u8*data,int len,u8 out[32]){
 u32 h[8]={0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
 u8 block[128];int total=((len+9+63)/64)*64;
 for(int off=0;off<total;off+=64){
  for(int i=0;i<64;i++){int p=off+i;
   if(p<len)block[i]=data[p];else if(p==len)block[i]=0x80;else block[i]=0;}
  if(off+64==total){u64 bits=(u64)len*8;for(int i=0;i<8;i++)block[63-i]=(bits>>(i*8))&255;}
  u32 w[64];for(int i=0;i<16;i++)w[i]=(block[i*4]<<24)|(block[i*4+1]<<16)|(block[i*4+2]<<8)|block[i*4+3];
  for(int i=16;i<64;i++){u32 s0=ROR(w[i-15],7)^ROR(w[i-15],18)^(w[i-15]>>3);
   u32 s1=ROR(w[i-2],17)^ROR(w[i-2],19)^(w[i-2]>>10);w[i]=w[i-16]+s0+w[i-7]+s1;}
  u32 a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
  for(int i=0;i<64;i++){u32 S1=ROR(e,6)^ROR(e,11)^ROR(e,25);u32 ch=(e&f)^(~e&g);
   u32 t1=hh+S1+ch+K256[i]+w[i];u32 S0=ROR(a,2)^ROR(a,13)^ROR(a,22);
   u32 mj=(a&b)^(a&c)^(b&c);u32 t2=S0+mj;hh=g;g=f;f=e;e=d+t1;d=c;c=b;b=a;a=t1+t2;}
  h[0]+=a;h[1]+=b;h[2]+=c;h[3]+=d;h[4]+=e;h[5]+=f;h[6]+=g;h[7]+=hh;}
 for(int i=0;i<8;i++){out[i*4]=(h[i]>>24)&255;out[i*4+1]=(h[i]>>16)&255;out[i*4+2]=(h[i]>>8)&255;out[i*4+3]=h[i]&255;}}

/* ---------- ledger: hash-chained, RAM v0, serial export ---------- */
#define LEDGER_MAX 64
struct entry{u32 seq;u64 tsc;char actor[16];char op[64];u8 prev[32];u8 hash[32];};
static struct entry ledger[LEDGER_MAX];static int ledger_n=0;
static u64 session_id=0;
static void ledger_add(const char*actor,const char*op){
 if(ledger_n>=LEDGER_MAX){print("ledger full (RAM v0)\n");return;}
 struct entry*e=&ledger[ledger_n];e->seq=ledger_n;e->tsc=rdtsc();
 scopy(e->actor,actor,16);scopy(e->op,op,64);
 if(ledger_n)for(int i=0;i<32;i++)e->prev[i]=ledger[ledger_n-1].hash[i];
 else for(int i=0;i<32;i++)e->prev[i]=0;
 u8 buf[160];int n=0;for(int i=0;i<32;i++)buf[n++]=e->prev[i];
 for(int i=0;i<8;i++)buf[n++]=(e->tsc>>(i*8))&255;
 for(int i=0;actor[i];i++)buf[n++]=actor[i];
 for(int i=0;op[i];i++)buf[n++]=op[i];
 sha256(buf,n,e->hash);ledger_n++;}
static void print_hash(const u8*h){for(int i=0;i<8;i++)print_hex(h[i],2);print("..");}
static void ledger_export(void){
 for(int i=0;i<ledger_n;i++){struct entry*e=&ledger[i];
  print("LEDGER seq=");print_u64(e->seq);print(" actor=");print(e->actor);
  print(" op=");print(e->op);print(" prev=");print_hash(e->prev);
  print(" hash=");print_hash(e->hash);print("\n");}}

/* ---------- memory: frame allocator + heap ---------- */
#define RAM_TOP 0x8000000ULL
#define FRAME_BASE 0x400000ULL
static u8 frame_bitmap[(RAM_TOP-FRAME_BASE)/4096/8];
static u64 frames_used=0;
static u64 frame_alloc(void){u64 total=(RAM_TOP-FRAME_BASE)/4096;
 for(u64 i=0;i<total;i++)if(!(frame_bitmap[i/8]&(1<<(i%8)))){
  frame_bitmap[i/8]|=(1<<(i%8));frames_used++;return FRAME_BASE+i*4096;}
 return 0;}
static void frame_free(u64 a){u64 i=(a-FRAME_BASE)/4096;
 if(frame_bitmap[i/8]&(1<<(i%8))){frame_bitmap[i/8]&=~(1<<(i%8));frames_used--;}}
struct block{u64 size;struct block*next;int free;};
static struct block*heap_head=0;static u64 heap_used=0;
#define HEAP_BASE 0x800000ULL
#define HEAP_SIZE 0x400000ULL
static void heap_init(void){heap_head=(struct block*)HEAP_BASE;
 heap_head->size=HEAP_SIZE-sizeof(struct block);heap_head->next=0;heap_head->free=1;}
static void*kmalloc(u64 n){n=(n+15)&~15ULL;
 for(struct block*b=heap_head;b;b=b->next)if(b->free&&b->size>=n){
  if(b->size>n+sizeof(struct block)+16){struct block*nb=(struct block*)((u8*)b+sizeof(struct block)+n);
   nb->size=b->size-n-sizeof(struct block);nb->next=b->next;nb->free=1;b->next=nb;b->size=n;}
  b->free=0;heap_used+=n;return (u8*)b+sizeof(struct block);}
 return 0;}
static void kfree(void*p){if(!p)return;struct block*b=(struct block*)((u8*)p-sizeof(struct block));
 if(!b->free){b->free=1;heap_used-=b->size;}}

/* ---------- interrupts: IDT, PIC, PIT, keyboard, mouse ---------- */
struct idt_entry{u16 off_lo;u16 sel;u8 ist;u8 flags;u16 off_mid;u32 off_hi;u32 zero;}__attribute__((packed));
static struct idt_entry idt[256];
extern u64 isr_table[];
static volatile u64 ticks=0;
static char kbd_buf[128];static int kbd_head=0,kbd_tail=0;
static const char scancode_map[128]={0,27,'1','2','3','4','5','6','7','8','9','0','-','=',8,9,
 'q','w','e','r','t','y','u','i','o','p','[',']','\n',0,'a','s','d','f','g','h','j','k','l',';','\'','`',0,'\\',
 'z','x','c','v','b','n','m',',','.','/',0,'*',0,' '};
static int mouse_cycle=0;static u8 mouse_packet[3];static int mouse_clicked=0;
void isr_handler(u64 vec,u64*frame){
 if(vec==32){ticks++;}
 else if(vec==33){u8 sc=inb(0x60);if(sc<128&&scancode_map[sc]){
   kbd_buf[kbd_head++&127]=scancode_map[sc];}}
 else if(vec==44){u8 data=inb(0x60);
   if(mouse_cycle==0&&!(data&8)){/* resync */}
   else{mouse_packet[mouse_cycle++]=data;
    if(mouse_cycle==3){mouse_cycle=0;
     int dx=(i64)(i64)(char)mouse_packet[1];int dy=(i64)(char)mouse_packet[2];
     mouse_x+=dx;mouse_y-=dy;
     if(mouse_x<0)mouse_x=0;if(mouse_x>790)mouse_x=790;
     if(mouse_y<0)mouse_y=0;if(mouse_y>590)mouse_y=590;
     int btn=mouse_packet[0]&1;
     if(btn&&!mouse_btn)mouse_clicked=1;
     mouse_btn=btn;gui_dirty=1;}}}
 else if(vec<32){u64 cr2;__asm__ volatile("mov %%cr2,%0":"=r"(cr2));print("\nPANIC exception vector=");print_u64(vec);print(" cr2=0x");print_hex(cr2,16);print(" err=0x");print_hex(frame[12],8);print(" rip=0x");print_hex(frame[13],16);print(" cs=0x");print_hex(frame[14],4);
   print(" tsc=");print_u64(rdtsc());print("\nAIOS halted. Reboot to recover.\n");
   for(;;)__asm__ volatile("cli;hlt");}
 if(vec>=40)outb(0xa0,0x20);
 if(vec>=32)outb(0x20,0x20);}
static void idt_init(void){
 for(int i=0;i<256;i++){u64 a=(i<34)?isr_table[i]:(i==44?isr_table[44]:0);
  idt[i].off_lo=a&0xffff;idt[i].sel=0x08;idt[i].ist=0;
  idt[i].flags=a?0x8e:0;idt[i].off_mid=(a>>16)&0xffff;idt[i].off_hi=(a>>32)&0xffffffff;idt[i].zero=0;}
 struct{ u16 limit;u64 base;}__attribute__((packed))desc={sizeof(idt)-1,(u64)idt};
 __asm__ volatile("lidt %0"::"m"(desc));}
static void pic_init(void){
 outb(0x20,0x11);outb(0xa0,0x11);outb(0x21,0x20);outb(0xa1,0x28);
 outb(0x21,4);outb(0xa1,2);outb(0x21,1);outb(0xa1,1);
 outb(0x21,0xf8); /* IRQ0 timer, IRQ1 kbd, IRQ2 cascade */
 outb(0xa1,0xef); /* IRQ12 mouse */
 outb(0x43,0x36);outb(0x40,11931&255);outb(0x40,11931>>8);}
static int ps2_wait_write(void){for(int i=0;i<100000;i++)if(!(inb(0x64)&2))return 1;return 0;}
static int ps2_wait_read(void){for(int i=0;i<100000;i++)if(inb(0x64)&1)return 1;return 0;}
static void mouse_init(void){
 ps2_wait_write();outb(0x64,0xa8);            /* enable aux */
 ps2_wait_write();outb(0x64,0x20);ps2_wait_read();u8 cfg=inb(0x60);
 cfg|=2;cfg&=~0x20;
 ps2_wait_write();outb(0x64,0x60);ps2_wait_write();outb(0x60,cfg);
 ps2_wait_write();outb(0x64,0xd4);ps2_wait_write();outb(0x60,0xf6);ps2_wait_read();inb(0x60);
 ps2_wait_write();outb(0x64,0xd4);ps2_wait_write();outb(0x60,0xf4);ps2_wait_read();inb(0x60);}

/* ---------- built-in programs ---------- */
static void prog_qpu12(void){
 /* Grover search, N=16, marked=0xA, integer amplitudes scaled x1024.
    Classical simulation of the quantum algorithm (QPU-12 heritage). */
 int amp[16];for(int i=0;i<16;i++)amp[i]=256; /* 1/sqrt(16) */
 for(int iter=0;iter<3;iter++){
  amp[0xA]=-amp[0xA];
  int sum=0;for(int i=0;i<16;i++)sum+=amp[i];int mean=sum/16;
  for(int i=0;i<16;i++)amp[i]=2*mean-amp[i];}
 int best=0;for(int i=1;i<16;i++)if(amp[i]*amp[i]>amp[best]*amp[best])best=i;
 print("qpu12-lite Grover N=16 marked=0xA iters=3\n");
 print("measured state=0x");print_hex(best,1);
 print(" probability=");print_u64((u64)(amp[best]*amp[best]*100)/(1024*1024));
 print("% (simulated, no quantum hardware)\n");
 ledger_add("qpu12","GROVER_RUN state=A");}
static void prog_ledger(void){print("ledger entries=");print_u64(ledger_n);print("\n");
 ledger_export();}
static void prog_mem(void){
 print("RAM assumed 128MiB identity-mapped 1GiB\n");
 print("frames used=");print_u64(frames_used);print(" frame_base=0x");print_hex(FRAME_BASE,8);print("\n");
 print("heap used=");print_u64(heap_used);print(" / ");print_u64(HEAP_SIZE);print(" bytes\n");
 print("ticks=");print_u64(ticks);print(" (100Hz)\n");}
/* bytecode VM: program format v0, stack machine */
enum{OP_PUSH=1,OP_ADD,OP_MUL,OP_PRINT,OP_HALT};
static void prog_vm(void){
 static const u8 code[]={OP_PUSH,6,OP_PUSH,7,OP_MUL,OP_PUSH,10,OP_ADD,OP_PRINT,OP_HALT};
 int stack[32];int sp=0;int pc=0;
 print("vm bytecode program: 6*7+10 = ");
 while(1){u8 op=code[pc++];
  if(op==OP_PUSH)stack[sp++]=code[pc++];
  else if(op==OP_ADD){int b=stack[--sp],a=stack[--sp];stack[sp++]=a+b;}
  else if(op==OP_MUL){int b=stack[--sp],a=stack[--sp];stack[sp++]=a*b;}
  else if(op==OP_PRINT)print_u64(stack[--sp]);
  else break;}
 print("\n");ledger_add("vm","BYTECODE_RUN result=52");}
static void prog_files(void){print("BOOT.IMG KERNEL.BIN README-AI.MD\nprograms: qpu12 vm ledger mem editor files ai\n");wins[5].open=1;focus_win=5;gui_dirty=1;}
static void prog_editor(void){wins[4].open=1;focus_win=4;gui_dirty=1;print("editor open - click window and type, ESC to finish\n");}
static void prog_ai(void){wins[3].open=1;focus_win=3;gui_dirty=1;
 print("AI assistant window open. Use: ai <message>\n");
 ai_line("AI CORE READY");ai_line("ASK VIA TERMINAL: AI HELLO");}
struct prog{const char*name;const char*desc;void(*fn)(void);};
static struct prog progs[]={
 {"qpu12","Grover search demo (QPU-12 heritage)",prog_qpu12},
 {"ledger","show hash-chained ledger",prog_ledger},
 {"vm","bytecode VM demo program",prog_vm},
 {"mem","memory report",prog_mem},
 {"files","file browser window",prog_files},
 {"editor","text editor window",prog_editor},
 {"ai","AI assistant window",prog_ai}};
#define NPROGS 7
static int run_prog(const char*name){
 for(int i=0;i<NPROGS;i++)if(seq(name,progs[i].name)){progs[i].fn();return 1;}
 return 0;}

/* ---------- shell: serial (AI) + keyboard (Ben), GUI icons ---------- */
static void shell_cmd(char*cmd){
 while(*cmd==' ')cmd++;
 if(!*cmd)return;
 if(seq(cmd,"help")){
  print("commands: help echo <t> mem progs run <name> ledger [export|add <t>]\n");
  print("          version ticks clear halt reboot\n");
  print("programs: qpu12 ledger vm mem files editor ai\n");print("ai <msg> talks to AI assistant window\n");}
 else if(starts(cmd,"echo ")){print(cmd+5);print("\n");}
 else if(seq(cmd,"mem"))prog_mem();
 else if(seq(cmd,"progs")){for(int i=0;i<NPROGS;i++){print(progs[i].name);print(" - ");print(progs[i].desc);print("\n");}}
 else if(starts(cmd,"run ")){if(!run_prog(cmd+4)){print("ERR no such program\n");return;}}
 else if(seq(cmd,"ledger")||seq(cmd,"ledger export"))ledger_export();
 else if(starts(cmd,"ledger add ")){ledger_add("shell",cmd+11);print("ledger seq=");print_u64(ledger_n-1);print(" appended\n");}
 else if(starts(cmd,"ai ")){wins[3].open=1;focus_win=3;
  ai_line(cmd+3);ai_line("AI: RECEIVED, LOGGED TO LEDGER");
  print("AI-CORE> ");print(cmd+3);print("\nAI reply queued via serial core\n");
  ledger_add("ai",cmd+3);gui_dirty=1;}
 else if(seq(cmd,"version"))print("AIOS v0 from-scratch kernel x86_64 long mode\n");
 else if(seq(cmd,"ticks")){print("ticks=");print_u64(ticks);print("\n");}
 else if(seq(cmd,"clear")){gui_nlines=0;gui_dirty=1;print("cleared\n");}
 else if(seq(cmd,"halt")){print("halting\nOK\n");ledger_add("shell","HALT");for(;;)__asm__ volatile("cli;hlt");}
 else if(seq(cmd,"reboot")){print("rebooting\nOK\n");outb(0x64,0xfe);for(;;)__asm__ volatile("hlt");}
 else{print("ERR unknown command, try help\n");return;}
 print("OK\n");}
static void check_click(void){
 if(!mouse_clicked)return;mouse_clicked=0;
 for(int i=0;i<6;i++)if(mouse_x>=24&&mouse_x<76&&mouse_y>=icons[i].y&&mouse_y<icons[i].y+52){
  wins[icons[i].win].open=1;focus_win=icons[i].win;gui_dirty=1;
  print("GUI open ");print(wins[icons[i].win].title);print("\nOK\nAIOS> ");return;}
 /* QPU run button */
 if(wins[1].open&&mouse_x>=wins[1].x+14&&mouse_x<wins[1].x+124&&mouse_y>=wins[1].y+130&&mouse_y<wins[1].y+166){
  focus_win=1;prog_qpu12();print("OK\nAIOS> ");gui_dirty=1;return;}
 if(wins[2].open&&mouse_x>=wins[2].x+14&&mouse_x<wins[2].x+154&&mouse_y>=wins[2].y+100&&mouse_y<wins[2].y+136){
  focus_win=2;ledger_export();print("OK\nAIOS> ");gui_dirty=1;return;}
 for(int i=5;i>=0;i--){struct win*w=&wins[i];
  if(w->open&&mouse_x>=w->x&&mouse_x<w->x+w->w&&mouse_y>=w->y&&mouse_y<w->y+30){
   if(mouse_x>=w->x+w->w-24){w->open=0;}else focus_win=i;
   gui_dirty=1;return;}}}

void kmain(void){
 serial_init();
 print("\nAIOS v0 BOOT\n");
 print("from-scratch x86_64 kernel, long mode, identity paging 1GiB\n");
 session_id=rdtsc()^0xA1052026ULL;
 print("session=");print_hex(session_id,16);print(" (ephemeral, no baked key)\n");
 idt_init();pic_init();mouse_init();
 __asm__ volatile("sti");
 heap_init();
 void*test=kmalloc(4096);u64 fr=frame_alloc();
 print("heap test ptr=0x");print_hex((u64)test,8);print(" frame=0x");print_hex(fr,8);print("\n");
 kfree(test);frame_free(fr);
 ledger_add("kernel","BOOT AIOS v0");
 ledger_add("kernel","SESSION_START ephemeral");
 gui_init();
 gui_line("AIOS V0 READY");
 gui_line("CLICK DOCK ICONS");
 gui_line("QPU LEDGER AI EDITOR FILES");
 gui_draw();
 print("fb magic=0x");print_hex(FBI->magic,8);print(" addr=0x");print_hex(FBI->addr,8);print(" bpp=");print_u64(FBI->bpp);print("\n");print("GUI desktop ");print_u64(FBW);print("x");print_u64(FBH);print(fb_ok?" VESA32 modern windows\n":" FALLBACK no fb\n");
 print("READY\nAIOS> ");
 char cmd[128];int pos=0;
 for(;;){
  if(gui_dirty)gui_draw();
  check_click();
  int got=-1;int from_kbd=0;
  if(serial_ready())got=serial_getc();
  else if(kbd_tail!=kbd_head){got=kbd_buf[kbd_tail++&127];from_kbd=1;}
  if(from_kbd&&focus_win==4&&wins[4].open){
   if(got==27){focus_win=0;}
   else if(got=='\n'){if(editor_lines<8){editor_lines++;editor_pos=0;}}
   else if(got==8){if(editor_pos>0)editor_buf[editor_lines-1][--editor_pos]=0;}
   else if(got>=32&&got<127&&editor_pos<54){
    editor_buf[editor_lines-1][editor_pos++]=(char)got;
    editor_buf[editor_lines-1][editor_pos]=0;}
   gui_dirty=1;continue;}
  if(got<0){__asm__ volatile("hlt");continue;}
  char c=(char)got;
  if(c=='\r'||c=='\n'){serial_putc('\r');serial_putc('\n');cmd[pos]=0;pos=0;
   shell_cmd(cmd);print("AIOS> ");}
  else if(c==8||c==127){if(pos>0){pos--;serial_putc(8);serial_putc(' ');serial_putc(8);}}
  else if(c>=32&&c<127&&pos<127){cmd[pos++]=c;serial_putc(c);}
 }
}
