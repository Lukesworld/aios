/* AIOS v1 persistence: ATA PIO disk + LedgerFS-lite state layout.
   Sector 0 superblock; 1..64 ledger (2 entries/sector, 256B each);
   65..320 trained AI weights; 321..324 editor; 325..328 user program. */
#include "k.h"
int disk_ok=0;u32 disk_sectors=0;u32 boot_count=0;
int weights_loaded=0;int program_loaded=0;
extern float*train_weights;extern int train_nparams;
extern float train_loss_last;extern int train_steps_done;
#define ATA 0x1f0
static int ata_wait_bsy(void){for(int i=0;i<1000000;i++){u8 s=inb(ATA+7);if(!(s&0x80))return s;}return -1;}
static int ata_wait_drq(void){for(int i=0;i<1000000;i++){u8 s=inb(ATA+7);
 if(s&1)return -1;if(!(s&0x80)&&(s&8))return s;}return -1;}
int disk_init(void){
 outb(ATA+6,0xe0); /* master, LBA */
 for(int i=0;i<4;i++)inb(ATA+7);
 if(ata_wait_bsy()<0)return 0;
 outb(ATA+2,0);outb(ATA+3,0);outb(ATA+4,0);outb(ATA+5,0);
 outb(ATA+7,0xec); /* IDENTIFY */
 u8 st=inb(ATA+7);if(!st)return 0;
 if(ata_wait_bsy()<0)return 0;
 if(inb(ATA+4)||inb(ATA+5))return 0; /* not ATA */
 if(ata_wait_drq()<0)return 0;
 u16 id[256];for(int i=0;i<256;i++)id[i]=inw(ATA);
 disk_sectors=id[60]|((u32)id[61]<<16);
 disk_ok=disk_sectors>=512;
 return disk_ok;}
static int ata_rw(u32 lba,u32 count,void*buf,int write){
 if(!disk_ok)return 0;
 u16*p=(u16*)buf;
 for(u32 s=0;s<count;s++){
  if(ata_wait_bsy()<0)return 0;
  outb(ATA+6,0xe0|((lba+s)>>24&0x0f));
  outb(ATA+2,1);outb(ATA+3,(lba+s)&255);outb(ATA+4,((lba+s)>>8)&255);
  outb(ATA+5,((lba+s)>>16)&255);
  outb(ATA+7,write?0x30:0x20);
  if(ata_wait_drq()<0)return 0;
  if(write){for(int i=0;i<256;i++)outw(ATA,p[s*256+i]);
   outb(ATA+7,0xe7);if(ata_wait_bsy()<0)return 0;}
  else for(int i=0;i<256;i++)p[s*256+i]=inw(ATA);}
 return 1;}
int disk_read(u32 lba,u32 count,void*buf){return ata_rw(lba,count,buf,0);}
int disk_write(u32 lba,u32 count,const void*buf){return ata_rw(lba,count,(void*)buf,1);}

static u8 secbuf[512];
static void put32(u8*p,int off,u32 v){p[off]=v;p[off+1]=v>>8;p[off+2]=v>>16;p[off+3]=v>>24;}
static u32 get32(const u8*p,int off){return p[off]|(p[off+1]<<8)|(p[off+2]<<16)|((u32)p[off+3]<<24);}
void state_save_super(void){
 if(!disk_ok)return;smemset(secbuf,0,512);
 smemcpy(secbuf,"AIOSST01",8);
 put32(secbuf,8,1);put32(secbuf,12,boot_count);put32(secbuf,16,ledger_n);
 put32(secbuf,20,weights_loaded||train_steps_done>0?1:0);
 put32(secbuf,24,train_nparams*4);
 put32(secbuf,28,editor_lines);
 put32(secbuf,32,user_prog_len);
 put32(secbuf,36,train_steps_done);
 put32(secbuf,40,(u32)(train_loss_last*1000.0f));
 put32(secbuf,44,gui_theme);put32(secbuf,48,gui_accent);put32(secbuf,52,net_enabled);
 put32(secbuf,56,gui_wallpaper_photo);
 disk_write(0,1,secbuf);}
void state_save_ledger_entry(int idx){
 if(!disk_ok||idx<0||idx>=LEDGER_MAX)return;
 u32 sector=1+idx/2;smemset(secbuf,0,512);
 if(!disk_read(sector,1,secbuf))smemset(secbuf,0,512);
 for(int half=0;half<2;half++){int i=(idx/2)*2+half;
  if(i>=ledger_n)continue;struct entry*e=&ledger[i];u8*p=secbuf+half*256;
  smemset(p,0,256);put32(p,0,e->seq);
  for(int k=0;k<8;k++)p[4+k]=(e->tsc>>(k*8))&255;
  smemcpy(p+12,e->actor,16);smemcpy(p+28,e->op,64);
  smemcpy(p+92,e->prev,32);smemcpy(p+124,e->hash,32);}
 disk_write(sector,1,secbuf);state_save_super();}
void state_save_weights(void){
 if(!disk_ok||!train_weights)return;
 u32 bytes=train_nparams*4;u32 sectors=(bytes+511)/512;
 if(sectors>256)sectors=256;
 disk_write(65,sectors,train_weights);
 weights_loaded=1;state_save_super();}
void state_save_editor(void){
 if(!disk_ok)return;static u8 buf[2048];smemset(buf,0,2048);
 put32(buf,0,editor_lines);
 for(int i=0;i<12;i++)smemcpy(buf+16+i*64,editor_buf[i],64);
 disk_write(321,4,buf);
 char text[1024];int tn=0;
 for(int i=0;i<editor_lines;i++){for(int k=0;editor_buf[i][k]&&tn<1000;k++)
   text[tn++]=editor_buf[i][k];text[tn++]='\n';}
 fs_write("editor.txt",text,tn,0);
 state_save_super();}
void state_save_program(void){
 if(!disk_ok)return;static u8 buf[2048];smemset(buf,0,2048);
 put32(buf,0,user_prog_len);smemcpy(buf+8,user_prog_name,32);
 smemcpy(buf+64,user_prog,user_prog_len<512?user_prog_len:512);
 disk_write(325,4,buf);program_loaded=user_prog_len>0;state_save_super();}
void state_load(void){
 if(!disk_ok)return;
 if(!disk_read(0,1,secbuf))return;
 int magic=1;const char*m="AIOSST01";
 for(int i=0;i<8;i++)if(secbuf[i]!=m[i])magic=0;
 if(!magic){boot_count=1;fs_load();state_save_super();
  print("state disk: fresh, formatted LedgerFS-lite\n");return;}
 boot_count=get32(secbuf,12)+1;
 int saved_ledger=get32(secbuf,16);
 int has_weights=get32(secbuf,20);
 int saved_prog_len=get32(secbuf,32);
 train_steps_done=get32(secbuf,36);
 train_loss_last=get32(secbuf,40)/1000.0f;
 gui_theme=get32(secbuf,44)&3;gui_accent=get32(secbuf,48)&3;
 net_enabled=get32(secbuf,52)?1:0;
 gui_wallpaper_photo=get32(secbuf,56)?1:0;
 if(saved_ledger>LEDGER_MAX)saved_ledger=LEDGER_MAX;
 for(int s=0;s<(saved_ledger+1)/2;s++){
  if(!disk_read(1+s,1,secbuf))break;
  for(int half=0;half<2;half++){int i=s*2+half;if(i>=saved_ledger)break;
   u8*p=secbuf+half*256;struct entry*e=&ledger[ledger_n];
   e->seq=get32(p,0);e->tsc=0;
   for(int k=0;k<8;k++)e->tsc|=((u64)p[4+k])<<(k*8);
   smemcpy(e->actor,p+12,16);e->actor[15]=0;
   smemcpy(e->op,p+28,64);e->op[63]=0;
   smemcpy(e->prev,p+92,32);smemcpy(e->hash,p+124,32);ledger_n++;}}
 /* repair legacy entries persisted with zero hashes (ATA write bug):
    recompute the chain so export never shows 0000.. hashes */
 for(int i=0;i<ledger_n;i++){struct entry*e=&ledger[i];int zero=1;
  for(int k=0;k<32;k++)if(e->hash[k])zero=0;
  if(i)smemcpy(e->prev,ledger[i-1].hash,32);else smemset(e->prev,0,32);
  if(zero){u8 buf[160];int n=0;smemcpy(buf,e->prev,32);n=32;
   for(int k=0;k<8;k++)buf[n++]=(e->tsc>>(k*8))&255;
   for(int k=0;e->actor[k];k++)buf[n++]=e->actor[k];
   for(int k=0;e->op[k];k++)buf[n++]=e->op[k];
   sha256(buf,n,e->hash);state_save_ledger_entry(i);}}
 if(has_weights&&train_weights){
  u32 sectors=(train_nparams*4+511)/512;if(sectors>256)sectors=256;
  if(disk_read(65,sectors,train_weights))weights_loaded=1;}
 static u8 buf[2048];
 if(disk_read(321,4,buf)){int lines=get32(buf,0);
  if(lines>=1&&lines<=12){editor_lines=lines;
   for(int i=0;i<12;i++){smemcpy(editor_buf[i],buf+16+i*64,64);editor_buf[i][63]=0;}}}
 if(saved_prog_len>0&&saved_prog_len<=512&&disk_read(325,4,buf)){
  user_prog_len=saved_prog_len;smemcpy(user_prog_name,buf+8,32);user_prog_name[31]=0;
  smemcpy(user_prog,buf+64,user_prog_len);program_loaded=1;}
 fs_load();
 {static char etext[1024];int en=fs_read("editor.txt",etext,1023);
  if(en>0){etext[en]=0;editor_lines=1;editor_pos=0;
   smemset(editor_buf,0,sizeof(editor_buf));
   for(int i=0;i<en;i++){char c=etext[i];
    if(c=='\n'){if(editor_lines<12){editor_lines++;editor_pos=0;}}
    else if(c>=32&&c<127&&editor_pos<62)
     editor_buf[editor_lines-1][editor_pos++]=c;}}}
 print("state disk: boot #");print_u64(boot_count);
 print(" ledger restored=");print_u64(ledger_n);
 print(" weights=");print(weights_loaded?"loaded":"none");
 print(" program=");print(program_loaded?user_prog_name:"none");print("\n");
 state_save_super();}

/* ---- filesystem: directory sectors 330..345, data extents 512..2047 ---- */
struct fs_entry fs_entries[64];int fs_n=0;
#define FS_DIR_SECTOR 330
#define FS_DATA_SECTOR 512
static void fs_save_dir(void){
 if(!disk_ok)return;static u8 buf[8192];smemset(buf,0,8192);
 for(int i=0;i<64;i++){u8*p=buf+i*128;struct fs_entry*e=&fs_entries[i];
  if(!e->used)continue;smemcpy(p,e->name,32);put32(p,32,e->size);
  put32(p,36,e->start);p[40]=e->type;p[41]=1;}
 disk_write(FS_DIR_SECTOR,16,buf);}
void fs_load(void){
 fs_n=0;for(int i=0;i<64;i++)fs_entries[i].used=0;
 if(!disk_ok)return;static u8 buf[8192];
 if(!disk_read(FS_DIR_SECTOR,16,buf))return;
 for(int i=0;i<64;i++){u8*p=buf+i*128;if(!p[41])continue;
  struct fs_entry*e=&fs_entries[fs_n++];
  smemcpy(e->name,p,32);e->name[31]=0;e->size=get32(p,32);
  e->start=get32(p,36);e->type=p[40];e->used=1;}
 if(fs_n==0){
  const char*readme="AIOS filesystem on state disk.\nFiles survive reboot.\nTry: ls, cat README.txt, write note.txt hello, rm note.txt\n";
  fs_write("README.txt",readme,slen(readme),0);
  fs_mkdir("programs");fs_mkdir("documents");
  const char*progs="terminal browser editor files qpu12 ledger ai settings about vm user\n";
  fs_write("programs/list.txt",progs,slen(progs),0);
  const char*welcome="Welcome to AIOS.\nOne stage, one focal point.\nPress backtick to search everything.\nYour files, ledger and AI weights persist here.\n";
  fs_write("documents/welcome.txt",welcome,slen(welcome),0);
  const char*design="AIOS design principles.\nSay no to clutter.\nTypography and spacing carry the hierarchy.\nDirect manipulation: drag, snap, maximise.\nNo placeholder text. No clipped text.\n";
  fs_write("documents/design.txt",design,slen(design),0);
  const char*notes="Ideas live here.\nEdit from the shell: write documents/notes.txt your text\n";
  fs_write("documents/notes.txt",notes,slen(notes),0);
  fs_mkdir("photos");fs_mkdir("video");
  extern u8 photo_jpg_start[],photo_jpg_end[];
  extern u8 clip_mjpeg_start[],clip_mjpeg_end[];
  fs_write("photos/sunset.jpg",photo_jpg_start,
   (int)(photo_jpg_end-photo_jpg_start),0);
  fs_write("video/clip.mjpeg",clip_mjpeg_start,
   (int)(clip_mjpeg_end-clip_mjpeg_start),0);}}
struct fs_entry*fs_find(const char*name){
 for(int i=0;i<fs_n;i++)if(fs_entries[i].used&&seq(fs_entries[i].name,name))
  return &fs_entries[i];return 0;}
static u32 fs_alloc(u32 sectors){
 static u8 used_map[8192];
 int cap=disk_sectors>512?(int)disk_sectors-512:0;
 if(cap>8192)cap=8192;
 for(int i=0;i<cap;i++)used_map[i]=0;
 for(int i=0;i<fs_n;i++){struct fs_entry*e=&fs_entries[i];
  if(!e->used||e->type==1||!e->start)continue;
  u32 n=(e->size+511)/512;if(!n)n=1;
  for(u32 s=0;s<n;s++){u32 idx=e->start-FS_DATA_SECTOR+s;
   if(idx<(u32)cap)used_map[idx]=1;}}
 u32 run=0,start=0;
 for(u32 i=0;i<(u32)cap;i++){
  if(!used_map[i]){if(!run)start=i;run++;
   if(run>=sectors)return FS_DATA_SECTOR+start;}
  else run=0;}
 return 0;}
int fs_write(const char*name,const void*data,int len,int type){
 if(!disk_ok)return 0;
 struct fs_entry*e=fs_find(name);
 if(!e){if(fs_n>=64)return 0;e=&fs_entries[fs_n++];smemset(e,0,sizeof(*e));
  scopy(e->name,name,32);e->used=1;}
 e->type=type;e->size=len;
 if(type==1){e->start=0;fs_save_dir();return 1;}
 u32 sectors=(len+511)/512;if(!sectors)sectors=1;
 e->start=0; /* free old extent before alloc scan */
 u32 start=fs_alloc(sectors);if(!start)return 0;
 e->start=start;
 static u8 buf[8192];
 const u8*p=data;int done=0;
 while(done<len){int chunk=len-done;if(chunk>8192)chunk=8192;
  smemset(buf,0,8192);smemcpy(buf,p+done,chunk);
  disk_write(start+done/512,(chunk+511)/512,buf);done+=chunk;}
 fs_save_dir();return 1;}
int fs_read(const char*name,void*buf,int cap){
 struct fs_entry*e=fs_find(name);
 if(!e||e->type==1||!disk_ok)return -1;
 int n=e->size<cap?e->size:cap;
 static u8 tmp[8192];int done=0;
 while(done<n){int chunk=n-done;if(chunk>8192)chunk=8192;
  disk_read(e->start+done/512,(chunk+511)/512,tmp);
  smemcpy((u8*)buf+done,tmp,chunk);done+=chunk;}
 return n;}
int fs_delete(const char*name){
 struct fs_entry*e=fs_find(name);if(!e)return 0;
 e->used=0;e->size=0;e->start=0;
 /* compact */
 int w=0;for(int i=0;i<fs_n;i++)if(fs_entries[i].used)
  fs_entries[w++]=fs_entries[i];
 fs_n=w;fs_save_dir();return 1;}
int fs_mkdir(const char*name){return fs_write(name,0,0,1);}
/* ---- ATAPI CD + ISO9660: load AI weights file from boot ISO ---- */
static int atapi_read(int base,int slave,u32 lba,u32 count,u8*buf){
 outb(base+6,slave?0xb0:0xa0);
 for(int i=0;i<4;i++)inb(base+7);
 for(int i=0;i<1000000;i++){u8 s=inb(base+7);if(!(s&0x80))break;if(i==999999)return 0;}
 outb(base+4,2048&255);outb(base+5,2048>>8);
 outb(base+7,0xa0); /* PACKET */
 for(int i=0;i<1000000;i++){u8 s=inb(base+7);if(s&1)return 0;if(!(s&0x80)&&(s&8))break;if(i==999999)return 0;}
 u8 pkt[12]={0x28,0,0,0,0,0,0,0,0,0,0,0};
 pkt[2]=lba>>24;pkt[3]=lba>>16;pkt[4]=lba>>8;pkt[5]=lba;
 pkt[7]=count>>8;pkt[8]=count;
 for(int i=0;i<6;i++)outw(base,pkt[i*2]|(pkt[i*2+1]<<8));
 u32 total=count*2048,done=0;
 while(done<total){
  int ok=0;
  for(int i=0;i<2000000;i++){u8 s=inb(base+7);
   if(s&1)return 0;if(!(s&0x80)&&(s&8)){ok=1;break;}if(!(s&0x80)&&!(s&8))return done==(int)total;}
  if(!ok)return 0;
  int n=inb(base+4)|(inb(base+5)<<8);if(n<=0)n=2048;
  for(int i=0;i<n/2;i++){u16 w=inw(base);
   if(done<total)buf[done++]=w&255;if(done<total)buf[done++]=w>>8;}}
 return 1;}
static u8 iso_sec[2048];
int iso_load_weights(u8*buf,int cap){
 static const int bases[2]={0x170,0x1f0};
 for(int b=0;b<2;b++)for(int sl=0;sl<2;sl++){
  if(!atapi_read(bases[b],sl,16,1,iso_sec))continue;
  if(iso_sec[0]!=1||iso_sec[1]!='C'||iso_sec[2]!='D')continue;
  u8*root=iso_sec+156;
  u32 rlba=root[2]|(root[3]<<8)|(root[4]<<16)|((u32)root[5]<<24);
  u32 rsize=root[10]|(root[11]<<8)|(root[12]<<16)|((u32)root[13]<<24);
  static u8 dir[4096];
  if(rsize>4096)rsize=4096;
  if(!atapi_read(bases[b],sl,rlba,(rsize+2047)/2048,dir))continue;
  for(u32 off=0;off+33<rsize;){
   int ln=dir[off];if(ln<34)break;
   int nl=dir[off+32];
   if(nl>=8&&dir[off+33]=='A'&&dir[off+34]=='I'&&dir[off+35]=='W'){
    u32 ext=dir[off+2]|(dir[off+3]<<8)|(dir[off+4]<<16)|((u32)dir[off+5]<<24);
    u32 sz=dir[off+10]|(dir[off+11]<<8)|(dir[off+12]<<16)|((u32)dir[off+13]<<24);
    if((int)sz>cap)return 0;
    if(atapi_read(bases[b],sl,ext,(sz+2047)/2048,buf)){
     print("ai weights loaded from ISO file bytes=");print_u64(sz);print("\n");
     return (int)sz;}
    return 0;}
   off+=ln;}}
 return 0;}
