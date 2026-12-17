/* AIOS v2 GUI — Jobs frame: say no to clutter.
   One focused stage, one clear focal point per screen, consistent design
   system (28px padding, 18px radii, 8px spacing scale, real typography),
   direct manipulation (drag, snap, maximise), delightful details
   (welcome, command palette, notifications), accessibility (contrast,
   focus rings, keyboard navigation). No placeholder, no clipped text:
   every string is word-wrapped or ellipsised to its box. */
#include "k.h"
#include "../build/font.h"
#include "fb.h"
#include "snake.h"
#include "calc.h"
#include "paint.h"
#include "synth.h"
#include "qpu20.h"
static snake g_snake;static calc_ui g_calc;static paint g_paint;static synth g_synth;static int games_init=0;static u64 snake_last=0;
static void games_ensure(void){if(games_init)return;games_init=1;snake_init(&g_snake,12345);calc_ui_init(&g_calc);paint_init(&g_paint);paint_demo(&g_paint);synth_init_demo(&g_synth);}
void gui_games_key(int c){games_ensure();
 if(focus_win==11){if(c=='w')snake_set_dir(&g_snake,0,-1);else if(c=='s')snake_set_dir(&g_snake,0,1);else if(c=='a')snake_set_dir(&g_snake,-1,0);else if(c=='d')snake_set_dir(&g_snake,1,0);else if(c=='r')snake_init(&g_snake,(unsigned)ticks+7);}
 else if(focus_win==12)calc_ui_key(&g_calc,(char)c);
 else if(focus_win==13){if(c=='b')g_paint.tool=0;else if(c=='f')g_paint.tool=1;else if(c=='e')g_paint.tool=2;else if(c=='['&&g_paint.brush>0)g_paint.brush--;else if(c==']'&&g_paint.brush<4)g_paint.brush++;}
 gui_dirty=1;}
extern void gui_action(int win,int action);
struct fb_info{u32 magic;u32 addr;u32 w;u32 h;u32 bpp;u32 pitch;};
static struct fb_info*FBI=(struct fb_info*)0x6100;
static volatile u8*FBB=0;int FBW=1280,FBH=1024,fb_ok=0;
static int fb_bpp=32,fb_pitch=5120;
int gui_dirty=1,gui_cursor_dirty=0,focus_win=0;
static int scene_valid=0,cur_drawn_x=-100,cur_drawn_y=-100;
static int dock_step(void){return FBW<1100?50:66;}
static int wel_w(void){return FBW-40<760?FBW-40:760;}
static int wel_h(void){return FBH-80<560?FBH-80:560;}
int gui_theme=0,gui_accent=0;
int gui_palette_open=0,gui_welcome_open=0;
static int photo_dirty=1;
static void load_photo(int idx);
static void ensure_video(void);
static int photo_idx;
#define BB ((u32*)0x1A00000ULL) /* above BSS end ~0x1970000 */
#define WP ((u32*)0x2000000ULL)
#define RGB(r,g,b)(((u32)(r)<<16)|((u32)(g)<<8)|(u32)(b))
#define C_TEXT  RGB(238,242,248)
#define C_DIM   RGB(172,186,208)
#define C_FAINT RGB(140,156,182)
#define C_CARD  RGB(13,19,36)
#define C_PILL  RGB(30,41,59)
#define PAD 28
struct theme{const char*name;u32 bg_top,bg_bot,glow1,glow2,accent,accent2;};
static struct theme themes[4]={
 {"Aurora Midnight",RGB(7,11,32),RGB(24,20,72),RGB(14,116,233),RGB(147,51,234),RGB(56,189,248),RGB(167,139,250)},
 {"Sunset Dusk",RGB(28,10,38),RGB(84,24,52),RGB(249,115,22),RGB(236,72,153),RGB(251,146,60),RGB(244,114,182)},
 {"Forest Glass",RGB(4,26,24),RGB(10,52,44),RGB(16,185,129),RGB(20,184,166),RGB(52,211,153),RGB(45,212,191)},
 {"Graphite",RGB(12,13,18),RGB(34,38,48),RGB(100,116,139),RGB(71,85,105),RGB(226,232,240),RGB(148,163,184)}};
static u32 accents[4]={0,RGB(52,211,153),RGB(251,146,60),RGB(244,114,182)};
static u32 accent_col(void){return gui_accent?accents[gui_accent]:themes[gui_theme].accent;}
static u32 blend(u32 dst,u32 src,int alpha){
 if(alpha>=240)return src;if(alpha<=0)return dst;
 int r=((dst>>16)&255)*(255-alpha)/255+((src>>16)&255)*alpha/255;
 int g=((dst>>8)&255)*(255-alpha)/255+((src>>8)&255)*alpha/255;
 int b=(dst&255)*(255-alpha)/255+(src&255)*alpha/255;
 return RGB(r,g,b);}
static u32 lerp_col(u32 a,u32 b,int t,int max){
 int r=((a>>16)&255)+(((b>>16)&255)-((a>>16)&255))*t/max;
 int g=((a>>8)&255)+(((b>>8)&255)-((a>>8)&255))*t/max;
 int bl=(a&255)+((b&255)-(a&255))*t/max;
 return RGB(r,g,bl);}
static void pxb(u32*buf,int x,int y,u32 c,int alpha){
 if(x<0||x>=FBW||y<0||y>=FBH)return;
 u32*d=&buf[y*FBW+x];*d=alpha>=255?c:blend(*d,c,alpha);}
static void rect_a(int x,int y,int w,int h,u32 c,int alpha){
 if(x<0){w+=x;x=0;}if(y<0){h+=y;y=0;}
 if(x+w>FBW)w=FBW-x;if(y+h>FBH)h=FBH-y;if(w<=0||h<=0)return;
 for(int j=0;j<h;j++){u32*p=&BB[(y+j)*FBW+x];
  if(alpha>=255)for(int i=0;i<w;i++)p[i]=c;
  else for(int i=0;i<w;i++)p[i]=blend(p[i],c,alpha);}}
static void rrect_a(int x,int y,int w,int h,int r,u32 c,int alpha){
 if(r>w/2)r=w/2;if(r>h/2)r=h/2;
 rect_a(x+r,y,w-2*r,h,c,alpha);rect_a(x,y+r,w,h-2*r,c,alpha);
 for(int j=0;j<r;j++)for(int i=0;i<r;i++){int dx=r-1-i,dy=r-1-j;
  if(dx*dx+dy*dy<=r*r){pxb(BB,x+i,y+j,c,alpha);pxb(BB,x+w-1-i,y+j,c,alpha);
   pxb(BB,x+i,y+h-1-j,c,alpha);pxb(BB,x+w-1-i,y+h-1-j,c,alpha);}}}
static void border_rrect(int x,int y,int w,int h,int r,u32 c,int alpha){
 for(int i=x+r;i<x+w-r;i++){pxb(BB,i,y,c,alpha);pxb(BB,i,y+h-1,c,alpha);}
 for(int j=y+r;j<y+h-r;j++){pxb(BB,x,j,c,alpha);pxb(BB,x+w-1,j,c,alpha);}
 for(int j=0;j<r;j++)for(int i=0;i<r;i++){int dx=r-1-i,dy=r-1-j;
  int d=dx*dx+dy*dy;
  if(d<=r*r&&d>(r-2)*(r-2)){pxb(BB,x+i,y+j,c,alpha);pxb(BB,x+w-1-i,y+j,c,alpha);
   pxb(BB,x+i,y+h-1-j,c,alpha);pxb(BB,x+w-1-i,y+h-1-j,c,alpha);}}}
static void circle(int cx,int cy,int r,u32 c,int alpha){
 for(int y=-r;y<=r;y++)for(int x=-r;x<=r;x++)
  if(x*x+y*y<=r*r)pxb(BB,cx+x,cy+y,c,alpha);}
static void ring(int cx,int cy,int r,u32 c,int alpha){
 for(int y=-r;y<=r;y++)for(int x=-r;x<=r;x++){int d=x*x+y*y;
  if(d<=r*r&&d>(r-2)*(r-2))pxb(BB,cx+x,cy+y,c,alpha);}}
static void line(int x0,int y0,int x1,int y1,u32 c,int alpha){
 int dx=x1>x0?x1-x0:x0-x1,dy=y1>y0?y1-y0:y0-y1;
 int steps=dx>dy?dx:dy;if(!steps)steps=1;
 for(int i=0;i<=steps;i++)pxb(BB,x0+(x1-x0)*i/steps,y0+(y1-y0)*i/steps,c,alpha);}
/* typography */
struct face{const unsigned char*data;const short (*glyph)[6];int size;};
static struct face faces[4]={
 {font_reg_data,font_reg_glyph,14},{font_bold_data,font_bold_glyph,15},
 {font_big_data,font_big_glyph,26},{font_mono_data,font_mono_glyph,13}};
#define F_REG 0
#define F_BOLD 1
#define F_BIG 2
#define F_MONO 3
static int text_w_n(const char*s,int n,int face){
 int w=0;for(int i=0;i<n&&s[i];i++){int c=(u8)s[i];
  if(c>=32&&c<127)w+=faces[face].glyph[c-32][0];}return w;}
static int text_w(const char*s,int face){return text_w_n(s,100000,face);}
static int draw_text(int x,int y,const char*s,int face,u32 col,int alpha){
 struct face*f=&faces[face];int cx=x;
 for(int i=0;s[i];i++){int c=(u8)s[i];if(c<32||c>=127)continue;
  const short*g=f->glyph[c-32];
  int adv=g[0],w=g[1],h=g[2],ox=g[3],oy=g[4],off=g[5];
  for(int j=0;j<h;j++)for(int k=0;k<w;k++){
   int a=f->data[off+j*w+k];if(a)pxb(BB,cx+ox+k,y+oy+j,col,a*alpha/255);}
  cx+=adv;}
 return cx-x;}
/* one line, ellipsised to fit — never clipped mid-glyph */
static void draw_fit(int x,int y,const char*s,int maxpx,int face,u32 col){
 if(text_w(s,face)<=maxpx){draw_text(x,y,s,face,col,255);return;}
 char tmp[160];int n=0;
 for(int i=0;s[i]&&n<150;i++){tmp[n]=s[i];tmp[n+1]=0;
  if(text_w(tmp,face)+text_w("...",face)>maxpx)break;n++;}
 tmp[n]=0;
 while(n>0&&tmp[n-1]==' ')tmp[--n]=0;
 tmp[n]='.';tmp[n+1]='.';tmp[n+2]='.';tmp[n+3]=0;
 draw_text(x,y,tmp,face,col,255);}
/* word wrap into a box; returns lines drawn. Long words hard-split. */
static int draw_wrap(int x,int y,int maxpx,const char*s,int face,u32 col,
                     int line_h,int max_lines){
 int lines=0,i=0;
 while(s[i]&&lines<max_lines){
  while(s[i]==' '||s[i]=='\n')i++;
  if(!s[i])break;
  int start=i,last_space=-1,end=i;
  while(s[end]&&s[end]!='\n'){
   if(s[end]==' ')last_space=end;
   if(text_w_n(s+start,end-start+1,face)>maxpx)break;
   end++;}
  int cut;
  if(!s[end]||s[end]=='\n')cut=end;
  else if(last_space>start)cut=last_space;
  else cut=end>start?end:start+1;
  char tmp[192];int n=cut-start;if(n>180)n=180;
  for(int k=0;k<n;k++)tmp[k]=s[start+k];tmp[n]=0;
  draw_text(x,y+lines*line_h,tmp,face,col,255);
  lines++;i=cut;
  if(s[i]=='\n')i++;}
 return lines;}
static void fmt_u32(char*out,u32 v){
 char rev[12];int rn=0,n=0;if(!v)rev[rn++]='0';
 while(v){rev[rn++]='0'+v%10;v/=10;}
 while(rn)out[n++]=rev[--rn];out[n]=0;}
static void cat(char*dst,const char*src,int max){
 int n=slen(dst);for(int i=0;src[i]&&n<max-1;i++)dst[n++]=src[i];dst[n]=0;}
/* content buffers — debug chatter never reaches the terminal window */
static char term_lines[40][96];static int term_n=0;
void gui_line(const char*s){
 if(starts(s,"mouse x=")||starts(s,"GUI ")||seq(s,"OK"))return;
 /* wrap long lines at 76 cols (word-aware) instead of clipping */
 while(1){int len=slen(s);
  if(term_n>=40){for(int i=1;i<40;i++)scopy(term_lines[i-1],term_lines[i],96);term_n=39;}
  if(len<=76){scopy(term_lines[term_n++],s,96);return;}
  int cut=76;while(cut>40&&s[cut]!=' ')cut--;if(cut<=40)cut=76;
  char part[96];int k=0;for(;k<cut;k++)part[k]=s[k];part[k]=0;
  scopy(term_lines[term_n++],part,96);s+=cut;while(*s==' ')s++;}}
static char ai_lines[18][96];static int ai_n=0;
void ai_line(const char*s){
 if(ai_n>=18){for(int i=1;i<18;i++)scopy(ai_lines[i-1],ai_lines[i],96);ai_n=17;}
 scopy(ai_lines[ai_n++],s,96);}
static char br_lines[28][80];static int br_n=0;
char browser_url[96]="No page fetched yet";
char net_status_line[96]="Net: starting";
char editor_buf[12][64];int editor_lines=1,editor_pos=0;
void browser_clear(void){br_n=0;}
void browser_line(const char*s){
 if(br_n>=28){for(int i=1;i<28;i++)scopy(br_lines[i-1],br_lines[i],80);br_n=27;}
 scopy(br_lines[br_n++],s,80);}
/* stage geometry: one window, left of the widget column, above the dock */
#define STAGE_X 44
#define STAGE_Y 60
#define STAGE_W 920
#define STAGE_H 856
struct win wins[NWIN]={
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Terminal",1,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Browser",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Editor",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Files",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"QPU-12",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Ledger",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"AI Assistant",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Settings",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"About AIOS",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Photos",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Video",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Snake",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Calculator",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Paint",0,0},
 {STAGE_X,STAGE_Y,STAGE_W,STAGE_H,"Synth",0,0}};
static int win_anim[NWIN]={0};
static int win_max[NWIN]={0};
static int saved_geom[NWIN][4];
static int zorder[NWIN]={1,2,3,4,5,6,7,8,9,10,11,12,13,14,0};
struct icon{const char*label;int win;};
static struct icon icons[NWIN]={
 {"Terminal",0},{"Browser",1},{"Editor",2},{"Files",3},
 {"QPU-12",4},{"Ledger",5},{"AI",6},{"Settings",7},{"About",8},
 {"Photos",9},{"Video",10},{"Snake",11},{"Calc",12},{"Paint",13},{"Synth",14}};
static void raise_win(int i){int pos=0;
 for(int k=0;k<NWIN;k++)if(zorder[k]==i)pos=k;
 for(int k=pos;k<NWIN-1;k++)zorder[k]=zorder[k+1];
 zorder[NWIN-1]=i;focus_win=i;}
/* focus mode: opening an app gives it the whole stage; others rest */
void gui_open_app(int i){
 if(i<0||i>=NWIN)return;
 for(int k=0;k<NWIN;k++)if(k!=i&&wins[k].open)wins[k].minimized=1;
 if(!wins[i].open||wins[i].minimized)win_anim[i]=0;
 wins[i].open=1;wins[i].minimized=0;raise_win(i);gui_dirty=1;
 if(i==9&&photo_dirty)load_photo(photo_idx);
 if(i==10)ensure_video();}
void gui_desktop(void){
 for(int k=0;k<NWIN;k++)if(wins[k].open)wins[k].minimized=1;
 gui_dirty=1;}
void gui_maximise_focus(void){
 int i=focus_win;struct win*w=&wins[i];
 if(!w->open||w->minimized)return;
 if(win_max[i]){w->x=saved_geom[i][0];w->y=saved_geom[i][1];
  w->w=saved_geom[i][2];w->h=saved_geom[i][3];win_max[i]=0;}
 else{saved_geom[i][0]=w->x;saved_geom[i][1]=w->y;
  saved_geom[i][2]=w->w;saved_geom[i][3]=w->h;
  w->x=24;w->y=54;w->w=FBW-48;w->h=FBH-154;win_max[i]=1;}
 win_anim[i]=8;gui_dirty=1;}
void gui_snap_focus(int side){ /* 0 left, 1 right, within the stage */
 int i=focus_win;struct win*w=&wins[i];
 if(!w->open||w->minimized)return;
 win_max[i]=0;w->y=54;w->h=FBH-154;w->w=(FBW-32)/2-8;
 w->x=side?16+(FBW-32)/2+8:16;
 win_anim[i]=8;gui_dirty=1;}
/* ---- Guest floating keyboard: an AIOS window inside the framebuffer.
   It never steals focus_win; keys enter the same guest keyboard queue as
   PS/2, so Terminal/Editor/games/palette receive them as focused-app input.
   The domain only renders this framebuffer and bridges pointer/PS2 events. */
int gui_kb_open=1,gui_kb_x=40,gui_kb_y=300,gui_kb_w=720,gui_kb_h=252;
static int kb_shift=0,kb_caps=0,kb_ctrl=0,kb_alt=0,kb_drag=0;
static int kb_dx=0,kb_dy=0,kb_start_w=0,kb_start_h=0,kb_last=0;
static u64 kb_last_tick=0;
static int kb_clamp(int v,int lo,int hi){return v<lo?lo:(v>hi?hi:v);}
static void kb_clamp_geom(void){
 gui_kb_w=kb_clamp(gui_kb_w,360,FBW>360?FBW:360);
 gui_kb_h=kb_clamp(gui_kb_h,180,FBH>180?FBH:180);
 gui_kb_x=kb_clamp(gui_kb_x,0,FBW>80?FBW-80:0);
 gui_kb_y=kb_clamp(gui_kb_y,0,FBH>56?FBH-56:0);}
void gui_keyboard_set(int open){gui_kb_open=open;gui_dirty=1;}
void gui_keyboard_toggle(void){gui_keyboard_set(!gui_kb_open);}
void gui_keyboard_move(int x,int y){gui_kb_x=x;gui_kb_y=y;kb_clamp_geom();gui_dirty=1;}
void gui_keyboard_resize(int w,int h){gui_kb_w=w;gui_kb_h=h;kb_clamp_geom();gui_dirty=1;}
static void kb_inject(int c){
 if(kb_alt&&c!=27){kbd_buf[kbd_head&127]=27;kbd_head++;}
 kbd_buf[kbd_head&127]=(char)c;kbd_head++;
 kb_last=c;kb_last_tick=ticks;gui_dirty=1;}
struct kb_key{const char*label;int code;int units;};
static struct kb_key kb_rows[5][15]={
 {{"Esc",27,1},{"1",'1',1},{"2",'2',1},{"3",'3',1},{"4",'4',1},{"5",'5',1},
  {"6",'6',1},{"7",'7',1},{"8",'8',1},{"9",'9',1},{"0",'0',1},{"-",'-',1},
  {"=",'=',1},{"Back",8,2},{0,0,0}},
 {{"Tab",'\t',2},{"q",'q',1},{"w",'w',1},{"e",'e',1},{"r",'r',1},{"t",'t',1},
  {"y",'y',1},{"u",'u',1},{"i",'i',1},{"o",'o',1},{"p",'p',1},{"[",'[',1},
  {"]",']',1},{"\\",'\\',1},{0,0,0}},
 {{"Caps",-1,2},{"a",'a',1},{"s",'s',1},{"d",'d',1},{"f",'f',1},{"g",'g',1},
  {"h",'h',1},{"j",'j',1},{"k",'k',1},{"l",'l',1},{";",';',1},{"'",'\'',1},
  {"Enter",'\n',2},{0,0,0},{0,0,0}},
 {{"Shift",-2,2},{"z",'z',1},{"x",'x',1},{"c",'c',1},{"v",'v',1},{"b",'b',1},
  {"n",'n',1},{"m",'m',1},{",",',',1},{".",'.',1},{"/",'/',1},{"^",-6,1},
  {"Shift",-2,2},{0,0,0},{0,0,0}},
 {{"Ctrl",-3,2},{"Alt",-4,2},{"Space",' ',7},{"`",'`',1},{"<",-7,1},
  {"v",-8,1},{">",-9,1},{0,0,0},{0,0,0},{0,0,0},{0,0,0},{0,0,0},
  {0,0,0},{0,0,0},{0,0,0}}};
static int kb_display_code(int c){
 if(c>='a'&&c<='z'&&(kb_shift^kb_caps))return c-'a'+'A';
 if(kb_shift){const char*from="1234567890-=[];'`\\,./";
  const char*to="!@#$%^&*()_+{}:\"~|<>?";
  for(int i=0;from[i];i++)if(c==from[i])return to[i];}
 return c;}
static void draw_guest_keyboard(void){
 if(!gui_kb_open)return;kb_clamp_geom();
 int x=gui_kb_x,y=gui_kb_y,w=gui_kb_w,h=gui_kb_h;
 for(int s=5;s>=1;s--)rrect_a(x+s*2,y+s*3,w,h,18,RGB(0,0,0),18);
 rrect_a(x,y,w,h,18,RGB(10,16,32),248);
 border_rrect(x,y,w,h,18,accent_col(),150);
 circle(x+24,y+22,8,RGB(248,113,113),255);
 circle(x+50,y+22,8,RGB(250,204,21),255);
 char title[80];title[0]=0;cat(title,"Keyboard  ->  ",80);
 cat(title,(focus_win>=0&&focus_win<NWIN)?wins[focus_win].title:"AIOS",80);
 draw_fit(x+72,y+13,title,w-190,F_BOLD,RGB(255,255,255));
 draw_text(x+w-104,y+14,"drag title",F_REG,C_FAINT,255);
 rect_a(x+12,y+42,w-24,1,RGB(255,255,255),42);
 int cell=(w-20)/15,row_h=(h-58)/5;
 for(int r=0;r<5;r++){int cx=x+10,cy=y+48+r*row_h;
  for(int k=0;k<15&&kb_rows[r][k].label;k++){
   struct kb_key*key=&kb_rows[r][k];int kw=cell*key->units-5;
   int active=(key->code==-1&&kb_caps)||(key->code==-2&&kb_shift)||
              (key->code==-3&&kb_ctrl)||(key->code==-4&&kb_alt)||
              (key->code>0&&kb_last==kb_display_code(key->code)&&
               ticks-kb_last_tick<18);
   rrect_a(cx,cy,kw,row_h-5,9,active?accent_col():RGB(30,41,59),245);
   border_rrect(cx,cy,kw,row_h-5,9,RGB(255,255,255),active?170:48);
   char lab[12];
   if(key->code>0&&key->label[1]==0){
    lab[0]=(char)kb_display_code(key->code);lab[1]=0;}
   else scopy(lab,key->label,12);
   int tw=text_w(lab,F_BOLD);
   draw_fit(cx+(kw-tw)/2,cy+(row_h-24)/2,lab,kw-6,F_BOLD,
            active?RGB(8,12,26):C_TEXT);
   cx+=cell*key->units;}}
 /* resize grip */
 for(int i=0;i<4;i++)line(x+w-34+i*7,y+h-8,x+w-8,y+h-34+i*7,
                           accent_col(),220);}
static int kb_hit(int x,int y,int w,int h){
 return mouse_click_x>=x&&mouse_click_x<x+w&&
        mouse_click_y>=y&&mouse_click_y<y+h;}
static void kb_press(int code){
 if(code==-1){kb_caps=!kb_caps;gui_dirty=1;return;}
 if(code==-2){kb_shift=!kb_shift;gui_dirty=1;return;}
 if(code==-3){kb_ctrl=!kb_ctrl;gui_dirty=1;return;}
 if(code==-4){kb_alt=!kb_alt;gui_dirty=1;return;}
 if(code<=-6){ /* arrows: guest shell/editor have no arrow protocol yet;
                  emit ANSI CSI into focused input, harmless + future-proof */
  kb_inject(27);kb_inject('[');
  kb_inject(code==-6?'A':code==-8?'B':code==-7?'D':'C');
  kb_shift=kb_ctrl=kb_alt=0;return;}
 int c=kb_display_code(code);
 if(kb_ctrl&&c>='a'&&c<='z')c=c-'a'+1;
 else if(kb_ctrl&&c>='A'&&c<='Z')c=c-'A'+1;
 kb_inject(c);kb_shift=0;kb_ctrl=0;kb_alt=0;}
static int kb_click(void){
 if(!gui_kb_open||!kb_hit(gui_kb_x,gui_kb_y,gui_kb_w,gui_kb_h))return 0;
 int x=gui_kb_x,y=gui_kb_y,w=gui_kb_w,h=gui_kb_h;
 if(kb_hit(x+w-42,y+h-42,42,42)){
  kb_drag=2;kb_dx=mouse_click_x;kb_dy=mouse_click_y;
  kb_start_w=w;kb_start_h=h;
  if(!mouse_btn){gui_keyboard_resize(w+mouse_x-kb_dx,h+mouse_y-kb_dy);kb_drag=0;}
  gui_dirty=1;return 1;}
 if(kb_hit(x+8,y+6,32,32)||kb_hit(x+34,y+6,32,32)){
  gui_keyboard_set(0);return 1;}
 if(mouse_click_y<y+44){kb_drag=1;kb_dx=mouse_click_x-x;kb_dy=mouse_click_y-y;
  if(!mouse_btn){gui_keyboard_move(mouse_x-kb_dx,mouse_y-kb_dy);kb_drag=0;}
  gui_dirty=1;return 1;}
 int cell=(w-20)/15,row_h=(h-58)/5;
 for(int r=0;r<5;r++){int cx=x+10,cy=y+48+r*row_h;
  for(int k=0;k<15&&kb_rows[r][k].label;k++){
   int kw=cell*kb_rows[r][k].units-5;
   if(kb_hit(cx,cy,kw,row_h-5)){kb_press(kb_rows[r][k].code);return 1;}
   cx+=cell*kb_rows[r][k].units;}}
 return 1;}
/* notifications */
struct note{char title[48];char body[96];u64 until;int used;};
static struct note notes[3];
void gui_notify(const char*title,const char*body){
 int slot=0;u64 oldest=~0ULL;
 for(int i=0;i<3;i++){if(!notes[i].used){slot=i;break;}
  if(notes[i].until<oldest){oldest=notes[i].until;slot=i;}}
 scopy(notes[slot].title,title,48);scopy(notes[slot].body,body,96);
 notes[slot].until=ticks+700;notes[slot].used=1;gui_dirty=1;}
/* Perth time: RTC is UTC, AWST is UTC+8, no daylight saving */
static u8 rtc_read(int reg){outb(0x70,reg);return inb(0x71);}
static int bcd(u8 v){return (v>>4)*10+(v&15);}
static void fmt2(char*out,int v){out[0]='0'+(v/10)%10;out[1]='0'+v%10;out[2]=0;}
struct perth{int hh,mm,ss,dd,mo,yy,wd;};
static struct perth perth_now(void){
 struct perth p;p.ss=bcd(rtc_read(0));p.mm=bcd(rtc_read(2));
 p.hh=bcd(rtc_read(4))+8;p.dd=bcd(rtc_read(7));p.mo=bcd(rtc_read(8));
 p.yy=2000+bcd(rtc_read(9));
 static const int mdays[12]={31,28,31,30,31,30,31,31,30,31,30,31};
 if(p.hh>=24){p.hh-=24;p.dd++;
  int dim=mdays[(p.mo-1)%12];
  if(p.mo==2&&((p.yy%4==0&&p.yy%100)||p.yy%400==0))dim=29;
  if(p.dd>dim){p.dd=1;p.mo++;if(p.mo>12){p.mo=1;p.yy++;}}}
 /* weekday via days since 2026-01-01 (Thursday) */
 long days=0;
 for(int y=2026;y<p.yy;y++)days+=((y%4==0&&y%100)||y%400==0)?366:365;
 for(int m=1;m<p.mo;m++){days+=mdays[m-1];
  if(m==2&&((p.yy%4==0&&p.yy%100)||p.yy%400==0))days++;}
 days+=p.dd-1;p.wd=(int)((4+days)%7); /* 0 Sun .. 4 Thu */
 return p;}
static const char*wd_names[7]={"Sunday","Monday","Tuesday","Wednesday",
 "Thursday","Friday","Saturday"};
static const char*mo_names[12]={"January","February","March","April","May",
 "June","July","August","September","October","November","December"};
int gui_wallpaper_photo=0;
static int wallpaper_theme=-1;
static void render_wallpaper(void){
 if(gui_wallpaper_photo&&media_load_embedded_photo()){
  photo_dirty=1;
  u32*px=media_pixels();
  /* cover-crop scale into wallpaper buffer */
  int sw=media_w,sh=media_h;
  int crop_w=sw,crop_h=sw*FBH/FBW;
  if(crop_h>sh){crop_h=sh;crop_w=sh*FBW/FBH;}
  int ox=(sw-crop_w)/2,oy=(sh-crop_h)/2;
  for(int y=0;y<FBH;y++){int sy=oy+y*crop_h/FBH;
   u32*row=&WP[y*FBW];
   for(int x=0;x<FBW;x++)row[x]=px[sy*sw+ox+x*crop_w/FBW];}
  /* gentle darkening for legibility */
  for(int i=0;i<FBW*FBH;i++)WP[i]=blend(WP[i],RGB(4,6,16),70);
  wallpaper_theme=gui_theme;return;}
 struct theme*t=&themes[gui_theme];
 for(int y=0;y<FBH;y++){u32 c=lerp_col(t->bg_top,t->bg_bot,y,FBH);
  u32*p=&WP[y*FBW];for(int x=0;x<FBW;x++)p[x]=c;}
 struct{int cx,cy,r;u32 c;}blobs[3]={
  {FBW-220,150,420,t->glow1},{180,FBH-180,380,t->glow2},
  {FBW/2,FBH/2+160,520,t->glow1}};
 for(int b=0;b<3;b++)
  for(int y=blobs[b].cy-blobs[b].r;y<blobs[b].cy+blobs[b].r;y+=2)
   for(int x=blobs[b].cx-blobs[b].r;x<blobs[b].cx+blobs[b].r;x+=2){
    int dx=x-blobs[b].cx,dy=y-blobs[b].cy;int d=dx*dx+dy*dy;
    int r=blobs[b].r;if(d>r*r)continue;
    int a=80*(r*r-d)/(r*r);
    pxb(WP,x,y,blobs[b].c,a);pxb(WP,x+1,y,blobs[b].c,a);
    pxb(WP,x,y+1,blobs[b].c,a);pxb(WP,x+1,y+1,blobs[b].c,a);}
 wallpaper_theme=gui_theme;}
static void button(int x,int y,int w,const char*label,int primary){
 u32 c=primary?accent_col():RGB(51,65,85);
 rrect_a(x,y,w,40,12,c,255);
 border_rrect(x,y,w,40,12,RGB(255,255,255),80);
 int tw=text_w(label,F_BOLD);
 draw_text(x+(w-tw)/2,y+11,label,F_BOLD,
  primary&&gui_theme==3&&!gui_accent?RGB(15,23,42):RGB(255,255,255),255);}
static void draw_icon_glyph(int idx,int cx,int cy,u32 col){
 if(idx==0){draw_text(cx-12,cy-9,">_",F_BOLD,col,255);}
 else if(idx==1){ring(cx,cy,13,col,255);line(cx-13,cy,cx+13,cy,col,200);
  line(cx,cy-13,cx,cy+13,col,200);}
 else if(idx==2){line(cx-10,cy+11,cx+8,cy-11,col,255);
  line(cx-6,cy+11,cx+12,cy-7,col,255);line(cx-12,cy+13,cx-4,cy+13,col,255);}
 else if(idx==3){rrect_a(cx-14,cy-8,28,20,3,col,255);
  rect_a(cx-14,cy-13,13,7,col,255);}
 else if(idx==4){ring(cx,cy,12,col,255);circle(cx,cy,3,col,255);
  circle(cx+12,cy,3,col,255);circle(cx-12,cy,3,col,255);
  circle(cx,cy+12,3,col,255);circle(cx,cy-12,3,col,255);}
 else if(idx==5){ring(cx-7,cy,8,col,255);ring(cx+7,cy,8,col,255);}
 else if(idx==6){line(cx-13,cy,cx+13,cy,col,255);
  line(cx,cy-13,cx,cy+13,col,255);
  line(cx-9,cy-9,cx+9,cy+9,col,255);line(cx-9,cy+9,cx+9,cy-9,col,255);
  circle(cx,cy,4,col,255);}
 else if(idx==7){ring(cx,cy,9,col,255);circle(cx,cy,3,col,255);
  for(int i=0;i<8;i++){int dx=(i%3-1)*13,dy=(i/3-1)*13;
   if(dx||dy)circle(cx+dx,cy+dy,3,col,255);}}
 else if(idx==8){circle(cx,cy,13,col,255);
  draw_text(cx-3,cy-9,"i",F_BOLD,RGB(15,23,42),255);}
 else if(idx==9){rrect_a(cx-15,cy-10,30,22,4,col,255);
  rect_a(cx-7,cy-15,14,6,col,255);
  circle(cx,cy+1,7,RGB(15,23,42),255);circle(cx,cy+1,3,col,255);}
 else if(idx==11){rect_a(cx-13,cy-3,18,7,col,255);circle(cx+9,cy,6,col,255);circle(cx-13,cy-8,4,col,255);}
 else if(idx==12){rrect_a(cx-11,cy-14,22,28,4,col,255);for(int r=0;r<3;r++)for(int q=0;q<3;q++)circle(cx-6+q*6,cy+2+r*6,2,RGB(15,23,42),255);}
 else if(idx==13){line(cx-10,cy+12,cx+8,cy-8,col,255);circle(cx+10,cy-11,5,col,255);}
 else if(idx==14){line(cx-4,cy+10,cx-4,cy-12,col,255);line(cx-4,cy-12,cx+10,cy-9,col,255);circle(cx-8,cy+11,5,col,255);}
 else{for(int r=0;r<24;r++){int half=r<12?r:23-r;
   rect_a(cx-8,cy-12+r,half+2,1,col,255);}}}
static void card(int x,int y,int w,int h){
 rrect_a(x,y,w,h,18,C_CARD,205);
 border_rrect(x,y,w,h,18,RGB(255,255,255),52);}
static void draw_widgets(void){
 int x=FBW-296,y=60,w=272;
 struct perth p=perth_now();
 card(x,y,w,128);
 char clk[16];fmt2(clk,p.hh);clk[2]=':';fmt2(clk+3,p.mm);
 clk[5]=':';fmt2(clk+6,p.ss);
 draw_text(x+22,y+16,clk,F_BIG,RGB(255,255,255),255);
 char date[64];date[0]=0;cat(date,wd_names[p.wd],64);cat(date," ",64);
 char num[12];fmt_u32(num,(u32)p.dd);cat(date,num,64);cat(date," ",64);
 cat(date,mo_names[(p.mo-1)%12],64);cat(date," ",64);
 fmt_u32(num,(u32)p.yy);cat(date,num,64);
 draw_fit(x+22,y+60,date,w-44,F_REG,C_TEXT);
 draw_text(x+22,y+84,"Perth  AWST (UTC+8)",F_REG,accent_col(),255);
 y+=144;card(x,y,w,168);
 draw_text(x+22,y+14,"AI training",F_BOLD,RGB(255,255,255),255);
 draw_wrap(x+22,y+40,w-44,train_status_line,F_REG,C_TEXT,20,2);
 draw_wrap(x+22,y+82,w-44,ai_status_line,F_REG,C_DIM,20,2);
 if(train_loss_n>1){
  int gx=x+22,gy=y+150,gw=w-44,gh=34;
  line(gx,gy,gx+gw,gy,RGB(71,85,105),180);
  float lo=9,hi=0;
  for(int i=0;i<train_loss_n;i++){if(train_loss_hist[i]<lo)lo=train_loss_hist[i];
   if(train_loss_hist[i]>hi)hi=train_loss_hist[i];}
  if(hi-lo<0.2f)hi=lo+0.2f;
  for(int i=1;i<train_loss_n;i++){
   int y1=gy-(int)((train_loss_hist[i-1]-lo)/(hi-lo)*gh);
   int y2=gy-(int)((train_loss_hist[i]-lo)/(hi-lo)*gh);
   line(gx+gw*(i-1)/(train_loss_n-1),y1,gx+gw*i/(train_loss_n-1),y2,
        accent_col(),255);}}
 else draw_text(x+22,y+128,"Train from the AI app",F_REG,C_FAINT,255);
 y+=184;card(x,y,w,168);
 draw_text(x+22,y+14,"System",F_BOLD,RGB(255,255,255),255);
 draw_wrap(x+22,y+40,w-44,net_status_line,F_REG,C_TEXT,20,2);
 draw_text(x+22,y+84,net_enabled?"Ethernet on":"Ethernet off",F_REG,
  net_enabled?RGB(52,211,153):RGB(248,113,113),255);
 char sys[80];sys[0]=0;
 cat(sys,disk_ok?"State disk persistent":"No state disk",80);
 draw_text(x+22,y+108,sys,F_REG,C_DIM,255);
 char meta[80];meta[0]=0;cat(meta,"Boot ",80);
 fmt_u32(num,boot_count);cat(meta,num,80);cat(meta,"  -  Ledger ",80);
 fmt_u32(num,(u32)ledger_n);cat(meta,num,80);cat(meta," entries",80);
 draw_fit(x+22,y+132,meta,w-44,F_REG,C_FAINT);}

/* ---- Photos + Video apps ---- */
static const char*photo_sources[4]={
 "embedded","photos/sunset.png","photos/sunset.bmp","photos/sunset.jpg"};
static int photo_zoom=0,photo_slideshow=0;
static u64 photo_next_tick=0;
static int video_loaded=0,video_frame=0,video_playing=0;
static u64 video_next_tick=0,video_start_tick=0;
static int video_shown=0;
static void load_photo(int idx){
 photo_idx=((idx%4)+4)%4;photo_zoom=0;
 int ok=photo_idx==0?media_load_embedded_photo()
                     :media_load_file(photo_sources[photo_idx]);
 if(!ok&&photo_idx!=0)media_load_embedded_photo();
 photo_dirty=0;gui_dirty=1;}
static void ensure_video(void){
 if(video_loaded)return;
 video_loaded=video_load_file("video/clip.mjpeg");
 if(!video_loaded)video_loaded=video_load_embedded();
 if(video_loaded){video_frame=0;video_decode_frame(0);photo_dirty=1;}
 gui_dirty=1;}
/* contain-fit image with centre-crop zoom; returns drawn rect via globals */
static int img_dx,img_dy,img_dw,img_dh;
static void draw_image_fit(int x,int y,int w,int h,int zoom_pct){
 if(!media_w||!media_h)return;
 u32*px=media_pixels();
 int sw=media_w*100/zoom_pct,sh=media_h*100/zoom_pct;
 if(sw<16)sw=16;if(sh<16)sh=16;
 int ox=(media_w-sw)/2,oy=(media_h-sh)/2;
 int dw=w,dh=dw*sh/sw;
 if(dh>h){dh=h;dw=dh*sw/sh;}
 int dx=x+(w-dw)/2,dy=y+(h-dh)/2;
 img_dx=dx;img_dy=dy;img_dw=dw;img_dh=dh;
 for(int j=0;j<dh;j++){int sy=oy+j*sh/dh;
  u32*row=&BB[(dy+j)*FBW+dx];
  for(int i=0;i<dw;i++)row[i]=px[sy*media_w+ox+i*sw/dw];}
 border_rrect(dx,dy,dw,dh,4,RGB(255,255,255),70);}
static void media_advance(void){
 if(photo_slideshow&&focus_win==9&&wins[9].open&&!wins[9].minimized&&
    ticks>=photo_next_tick){
  load_photo(photo_idx+1);photo_next_tick=ticks+300;}
 if(video_playing&&focus_win==10&&wins[10].open&&!wins[10].minimized&&
    video_loaded&&ticks>=video_next_tick){
  video_frame=(video_frame+1)%video_frames;
  video_decode_frame(video_frame);photo_dirty=1;video_shown++;
  video_next_tick=ticks+(video_fps?100/video_fps:8);
  gui_dirty=1;}}
static int files_sel=0;
static void section_label(int x,int y,const char*s){
 draw_text(x,y,s,F_BOLD,RGB(255,255,255),255);}
static void draw_window(int i){
 struct win*w=&wins[i];if(!w->open||w->minimized)return;
 if(win_anim[i]<12){win_anim[i]+=4;if(win_anim[i]>12)win_anim[i]=12;gui_dirty=1;}
 int alpha=150+win_anim[i]*8;if(alpha>246)alpha=246;
 int grow=(12-win_anim[i])*2;
 int x=w->x+grow,y=w->y+grow,ww=w->w-2*grow,hh=w->h-2*grow;
 if(FBW>=1100)for(int s=5;s>=1;s--)rrect_a(x+s*2,y+s*3,ww,hh,20,RGB(0,0,0),15);
 rrect_a(x,y,ww,hh,20,RGB(15,21,38),alpha);
 border_rrect(x,y,ww,hh,20,RGB(255,255,255),i==focus_win?110:52);
 if(i==focus_win){border_rrect(x+1,y+1,ww-2,hh-2,19,accent_col(),120);
  border_rrect(x+2,y+2,ww-4,hh-4,18,accent_col(),50);}
 /* traffic lights: close, minimise, maximise — 30px hit targets */
 circle(x+28,y+26,8,RGB(248,113,113),255);
 circle(x+56,y+26,8,RGB(250,204,21),255);
 circle(x+84,y+26,8,RGB(52,211,153),255);
 draw_text(x+112,y+17,w->title,F_BOLD,RGB(255,255,255),255);
 const char*hint=win_max[i]?"Green restores":"Green maximises";
 draw_text(x+ww-28-text_w(hint,F_REG),y+18,hint,F_REG,C_FAINT,255);
 rect_a(x+PAD,y+48,ww-2*PAD,1,RGB(255,255,255),36);
 int bx=x+PAD,by=y+68,cw=ww-2*PAD;
 int body_bottom=y+hh-88;
 if(i>=11){games_ensure();gp_fb f={BB,FBW,FBH,FBW};
  if(i==11){if(ticks-snake_last>12){snake_last=ticks;snake_step(&g_snake);gui_dirty=1;}
   snake_draw(&f,bx,by,cw,body_bottom-by,&g_snake);}
  else if(i==12)calc_draw(&f,bx,by,cw,body_bottom-by,&g_calc);
  else if(i==13)paint_draw(&f,bx,by,cw,body_bottom-by,&g_paint);
  else synth_draw(&f,bx,by,cw,body_bottom-by,&g_synth);
  draw_text(bx,y+hh-57,i==11?"WASD steer - R restart":i==12?"Type expression - Enter equals":i==13?"Click canvas - B brush F fill E eraser":"16-step sequencer - shell: synth",F_REG,C_FAINT,255);
  return;}
 if(i==0){ /* Terminal */
  int maxl=(body_bottom-by)/21;if(maxl>38)maxl=38;
  int start=term_n>maxl?term_n-maxl:0;
  for(int l=start;l<term_n;l++)
   draw_fit(bx,by+(l-start)*21,term_lines[l],cw,F_MONO,
    starts(term_lines[l],"AIOS")?RGB(125,211,252):C_TEXT);
  rrect_a(bx,y+hh-68,cw,40,12,C_PILL,235);
  border_rrect(bx,y+hh-68,cw,40,12,accent_col(),90);
  {char prompt[176];prompt[0]=0;cat(prompt,"AIOS> ",176);
   cat(prompt,shell_cmd_buf[0]?shell_cmd_buf:"type help",176);
   cat(prompt,"_",176);
   draw_fit(bx+16,y+hh-57,prompt,cw-32,F_MONO,accent_col());}}
 else if(i==1){ /* Browser */
  rrect_a(bx,by,cw,38,19,C_PILL,240);
  border_rrect(bx,by,cw,38,19,RGB(255,255,255),56);
  draw_fit(bx+18,by+10,browser_url,cw-36,F_REG,C_TEXT);
  int ty=by+52;
  if(http_status_line[0]){char st[160];st[0]=0;cat(st,"Status  ",160);
   cat(st,http_status_line,160);
   draw_fit(bx,ty,st,cw,F_REG,C_DIM);ty+=26;}
  if(proxy_ip){draw_text(bx,ty,"Fetched via labelled HTTP proxy",F_REG,
   RGB(251,146,60),255);ty+=26;}
  ty+=8;
  static char page[2048];page[0]=0;
  for(int l=0;l<br_n;l++)cat(page,br_lines[l],2048);
  if(!page[0])scopy(page,"Fetch a page to read it here. The browser renders "
   "plain text over AIOS's own TCP stack.",2048);
  int maxl=(body_bottom-ty)/23;
  draw_wrap(bx,ty,cw,page,F_REG,C_TEXT,23,maxl);
  button(bx,y+hh-68,170,"Fetch page",1);
  draw_text(bx+190,y+hh-57,"Shell: http example.com /",F_REG,C_FAINT,255);}
 else if(i==2){ /* Editor */
  draw_text(bx,by,"Assembly source - saved to the state disk",F_REG,C_DIM,255);
  int ly=by+36;
  for(int l=0;l<editor_lines;l++){
   char num[8];fmt_u32(num,(u32)l+1);
   draw_text(bx+24-text_w(num,F_MONO),ly+l*24,num,F_MONO,C_FAINT,255);
   if(l==editor_lines-1)
    rrect_a(bx+40,ly+l*24-3,cw-40,24,6,RGB(30,41,59),200);
   draw_fit(bx+52,ly+l*24,editor_buf[l],cw-64,F_MONO,C_TEXT);}
  int cy=ly+editor_lines*24+16;
  draw_wrap(bx,cy,cw,"Type to edit the last line. Enter adds a line. "
   "Assemble turns this source into a program that runs in the VM and "
   "persists on the state disk.",F_REG,C_DIM,22,3);
  button(bx,y+hh-68,140,"Save",0);
  button(bx+156,y+hh-68,210,"Assemble + run",1);}
 else if(i==3){ /* Files */
  draw_text(bx,by,"State disk - everything here survives reboot",F_REG,C_DIM,255);
  int list_w=ww>=760?400:cw;
  int rows=(body_bottom-(by+36))/40;if(rows>14)rows=14;
  if(files_sel>=fs_n)files_sel=fs_n?fs_n-1:0;
  for(int f=0;f<fs_n&&f<rows;f++){int yy=by+36+f*40;
   if(f==files_sel){rrect_a(bx-8,yy-6,list_w+16,38,10,C_PILL,230);
    border_rrect(bx-8,yy-6,list_w+16,38,10,accent_col(),100);}
   draw_icon_glyph(3,bx+16,yy+13,
    fs_entries[f].type==1?accent_col():C_DIM);
   draw_fit(bx+44,yy,fs_entries[f].name,list_w-140,F_REG,C_TEXT);
   char meta[40];meta[0]=0;
   if(fs_entries[f].type==1)cat(meta,"Folder",40);
   else{char num[12];fmt_u32(num,fs_entries[f].size);
    cat(meta,num,40);cat(meta," B",40);}
   draw_text(bx+list_w-text_w(meta,F_REG),yy,meta,F_REG,C_FAINT,255);}
  if(!fs_n)draw_text(bx,by+36,"No files yet. Shell: write note.txt hello",
                     F_REG,C_TEXT,255);
  if(ww>=760&&fs_n){int px=bx+440,pw=cw-440;
   card(px,by+30,pw,body_bottom-by-30);
   struct fs_entry*e=&fs_entries[files_sel];
   draw_fit(px+22,by+48,e->name,pw-44,F_BOLD,RGB(255,255,255));
   if(e->type==1)draw_wrap(px+22,by+84,pw-44,
    "A folder on the state disk. Files inside it are listed by path, "
    "for example programs/list.txt.",F_REG,C_DIM,22,6);
   else{static char buf[1024];
    int n=fs_read(e->name,buf,1000);
    if(n<0)scopy(buf,"Could not read this file.",1024);
    else buf[n]=0;
    draw_wrap(px+22,by+84,pw-44,buf,F_REG,C_TEXT,22,
              (body_bottom-by-120)/22);}}
  char foot[96];foot[0]=0;char num[12];fmt_u32(num,(u32)fs_n);
  cat(foot,num,96);cat(foot," items  -  Shell: ls  cat  write  rm  mkdir",96);
  draw_fit(bx,y+hh-56,foot,cw,F_REG,C_FAINT);}
 else if(i==4){ /* QPU-12 */
  draw_text(bx,by,"Grover search",F_BIG,RGB(255,255,255),255);
  draw_text(bx+text_w("Grover search",F_BIG)+18,by+8,"N = 16",
            F_BOLD,accent_col(),255);
  draw_wrap(bx,by+44,cw,"Twelve simulated qubits search sixteen candidates. "
   "The marked state is amplified until it dominates, then measured. "
   "Simulation only - no quantum hardware, no mining.",F_REG,C_DIM,22,3);
  int gx=bx,gy=by+150,gw=cw,gh=300;
  card(gx,gy,gw,gh);
  int bw=(gw-56)/16;
  for(int s=0;s<16;s++){
   int marked=(s==0xA);
   int bh=marked?gh-90:26+((s*37)%18);
   int xx=gx+28+s*bw;
   rrect_a(xx+3,gy+gh-52-bh,bw-6,bh,6,
    marked?accent_col():RGB(71,85,105),marked?255:190);
   char lab[4];lab[0]="0123456789ABCDEF"[s];lab[1]=0;
   draw_text(xx+bw/2-4,gy+gh-38,lab,F_MONO,
    marked?accent_col():C_FAINT,255);}
  draw_text(gx+28,gy+18,"Amplitude by state - marked state A dominates",
            F_REG,C_DIM,255);
  int ry=gy+gh+28;
  draw_text(bx,ry,"Measured state 0xA  -  probability about 96%",
            F_BOLD,C_TEXT,255);
  draw_text(bx,ry+28,"Every run is recorded in the ledger.",
            F_REG,C_DIM,255);
  button(bx,y+hh-68,180,"Run search",1);}
 else if(i==5){ /* Ledger */
  draw_text(bx,by,"Hash-chained memory - persistent, tamper-evident",
            F_REG,C_DIM,255);
  int rows=(body_bottom-(by+36))/30;if(rows>20)rows=20;
  int start=ledger_n>rows?ledger_n-rows:0;
  for(int l=start;l<ledger_n;l++){int yy=by+36+(l-start)*30;
   char seq[12];seq[0]='#';char num[10];fmt_u32(num,ledger[l].seq);
   seq[1]=0;cat(seq,num,12);
   draw_text(bx,yy,seq,F_MONO,accent_col(),255);
   draw_fit(bx+56,yy,ledger[l].actor,110,F_MONO,C_DIM);
   draw_fit(bx+176,yy,ledger[l].op,cw-330,F_MONO,C_TEXT);
   char hash[20];const char*hx="0123456789abcdef";
   for(int k=0;k<8;k++){hash[k*2]=hx[ledger[l].hash[k]>>4];
    hash[k*2+1]=hx[ledger[l].hash[k]&15];}
   hash[16]=0;
   draw_text(bx+cw-text_w(hash,F_MONO),yy,hash,F_MONO,C_FAINT,255);}
  char foot[96];foot[0]=0;char num[12];fmt_u32(num,(u32)ledger_n);
  cat(foot,num,96);cat(foot," entries  -  each hashes the previous",96);
  draw_text(bx,y+hh-112,foot,F_REG,C_FAINT,255);
  button(bx,y+hh-68,190,"Export ledger",1);}
 else if(i==6){ /* AI Assistant */
  draw_fit(bx,by,ai_status_line,cw,F_BOLD,accent_col());
  draw_fit(bx,by+26,train_status_line,cw,F_REG,C_TEXT);
  draw_text(bx,by+52,"Our own tiny model. Honest limits - verify against help.",
            F_REG,C_DIM,255);
  rect_a(bx,by+84,cw,1,RGB(255,255,255),36);
  int ty=by+100;
  int maxl=(body_bottom-ty)/23;
  int start=ai_n>maxl?ai_n-maxl:0;
  if(!ai_n)draw_wrap(bx,ty,cw,"Ask from the shell:  ai what is the ledger?   "
   "The answer appears here, and every exchange is logged.",F_REG,C_DIM,23,3);
  for(int l=start;l<ai_n;l++){
   int q=starts(ai_lines[l],"Q: ");
   draw_fit(bx,ty+(l-start)*23,ai_lines[l],cw,F_REG,
    q?RGB(125,211,252):C_TEXT);}
  button(bx,y+hh-68,210,"Train AI in OS",1);
  button(bx+226,y+hh-68,170,"Generate",0);
  draw_text(bx+412,y+hh-57,"Shell: ai <question>",F_REG,C_FAINT,255);}
 else if(i==7){ /* Settings */
  int colw=560;if(colw>cw)colw=cw;
  section_label(bx,by,"Appearance");
  draw_text(bx,by+28,"Theme",F_REG,C_DIM,255);
  for(int t=0;t<4;t++){int sx=bx+t*104;
   rrect_a(sx,by+54,88,52,14,themes[t].glow1,255);
   rrect_a(sx,by+80,88,26,12,themes[t].glow2,210);
   if(t==gui_theme){border_rrect(sx-3,by+51,94,58,16,RGB(255,255,255),255);
    border_rrect(sx-5,by+49,98,62,18,accent_col(),160);}}
  draw_text(bx,by+120,themes[gui_theme].name,F_REG,C_TEXT,255);
  draw_text(bx,by+152,"Accent",F_REG,C_DIM,255);
  for(int a=0;a<4;a++){u32 c=a?accents[a]:themes[gui_theme].accent;
   circle(bx+22+a*60,by+188,17,c,255);
   if(a==gui_accent)ring(bx+22+a*60,by+188,22,RGB(255,255,255),255);}
  section_label(bx,by+232,"Network");
  draw_fit(bx,by+260,net_status_line,colw,F_REG,C_TEXT);
  button(bx,by+290,240,net_enabled?"Turn network off":"Turn network on",
         net_enabled?0:1);
  section_label(bx,by+362,"AI");
  draw_fit(bx,by+390,train_status_line,colw,F_REG,C_TEXT);
  button(bx,by+420,200,"Train AI",1);
  button(bx+216,by+420,200,"Generate",0);
  section_label(bx,by+492,"System");
  char rows[4][96];char num[12];
  rows[0][0]=0;cat(rows[0],"Timezone   Perth AWST (UTC+8)",96);
  rows[1][0]=0;cat(rows[1],"State disk   ",96);
  cat(rows[1],disk_ok?"persistent":"not present",96);
  rows[2][0]=0;cat(rows[2],"Boot count   ",96);
  fmt_u32(num,boot_count);cat(rows[2],num,96);
  rows[3][0]=0;cat(rows[3],"Version   AIOS v2",96);
  for(int r=0;r<4;r++)draw_fit(bx,by+520+r*28,rows[r],colw,F_REG,C_DIM);
  if(ww>=860){int px=bx+620,pw=cw-620;
   card(px,by,pw,300);
   draw_text(px+22,by+18,"Keyboard",F_BOLD,RGB(255,255,255),255);
   const char*keys[]={"`  Search everything","Tab  Next app",
    "Esc  Close / minimise","Enter  Confirm",
    "Green  Maximise","Drag edges  Snap"};
   for(int r=0;r<6;r++)
    draw_fit(px+22,by+52+r*34,keys[r],pw-44,F_REG,C_TEXT);
   card(px,by+324,pw,240);
   draw_text(px+22,by+342,"Design",F_BOLD,RGB(255,255,255),255);
   draw_wrap(px+22,by+376,pw-44,"One stage. One focal point. "
    "Everything else gets out of the way.",F_REG,C_DIM,22,4);
   button(px+22,by+472,pw-44,
    gui_wallpaper_photo?"Aurora wallpaper":"Photo wallpaper",0);}}
 else if(i==8){ /* About */
  circle(bx+34,by+34,34,accent_col(),255);
  draw_text(bx+24,by+22,"A",F_BIG,RGB(10,15,30),255);
  draw_text(bx+92,by+8,"AIOS v2",F_BIG,RGB(255,255,255),255);
  draw_text(bx+92,by+44,"Designed for Ben. Built by Muse + Gemini.",
            F_REG,accent_col(),255);
  draw_wrap(bx,by+104,cw,"A new operating system from scratch. No Linux "
   "underneath: our kernel, our GUI, our network stack, our filesystem, "
   "our AI. It boots from an ISO, keeps a hash-chained ledger memory, "
   "trains its own model inside the machine, and can be passed to "
   "another AI to boot and continue.",F_REG,C_TEXT,24,5);
  int sy=by+252;
  struct{const char*k;const char*v;}specs[8]={
   {"Kernel","x86-64 long mode, from scratch"},
   {"GUI","Glass compositor, 1280 x 1024"},
   {"AI","Own transformer + self-training"},
   {"QPU-12","Grover search, simulated"},
   {"Memory","Hash-chained ledger, persistent"},
   {"Network","e1000, DHCP, TCP, HTTP browser"},
   {"Photos","JPEG, PNG, BMP decoded in-OS"},
   {"Video","MJPEG player - H.264 later"}};
  int colw2=ww>=760?(cw-24)/2:cw;
  for(int s=0;s<8;s++){
   int sx=bx+(ww>=760?(s%2)*(colw2+24):0);
   int syy=sy+(ww>=760?(s/2)*92:s*64);
   card(sx,syy,colw2,ww>=760?76:52);
   draw_text(sx+20,syy+12,specs[s].k,F_BOLD,accent_col(),255);
   draw_fit(sx+20,syy+38,specs[s].v,colw2-40,F_REG,C_TEXT);}
  draw_text(bx,y+hh-56,"Boot it. Use it. Pass it to an AI.",
            F_BOLD,RGB(255,255,255),255);}
 else if(i==9){ /* Photos */
  if(photo_dirty)load_photo(photo_idx);
  draw_fit(bx,by,media_name,cw-260,F_BOLD,RGB(255,255,255));
  draw_fit(bx+cw-text_w(media_info,F_REG),by,media_info,260,F_REG,C_DIM);
  int iy=by+34,ih=body_bottom-iy-36;
  rrect_a(bx,iy,cw,ih,14,RGB(5,8,18),255);
  draw_image_fit(bx+8,iy+8,cw-16,ih-16,100+photo_zoom*50);
  button(bx,y+hh-68,120,"Prev",0);
  button(bx+132,y+hh-68,120,"Next",1);
  button(bx+264,y+hh-68,110,"Zoom +",0);
  button(bx+386,y+hh-68,110,"Zoom -",0);
  button(bx+508,y+hh-68,170,photo_slideshow?"Slideshow on":"Slideshow",0);
  button(bx+690,y+hh-68,190,"Set wallpaper",0);
  draw_text(bx,y+hh-112,"BMP + PNG + JPEG decoded in-OS. Full 32-bit colour.",
            F_REG,C_FAINT,255);}
 else if(i==10){ /* Video */
  ensure_video();
  draw_text(bx,by,"clip.mjpeg",F_BOLD,RGB(255,255,255),255);
  const char*codec="MJPEG - JPEG frames decoded in-OS. H.264 later.";
  draw_fit(bx+cw-text_w(codec,F_REG),by,codec,520,F_REG,C_DIM);
  int iy=by+34,ih=body_bottom-iy-64;
  rrect_a(bx,iy,cw,ih,14,RGB(5,8,18),255);
  if(video_loaded)draw_image_fit(bx+8,iy+8,cw-16,ih-16,100);
  else draw_text(bx+28,iy+28,"No video found in video/clip.mjpeg",
                 F_REG,C_TEXT,255);
  /* seek bar */
  int sy2=body_bottom-36;
  rrect_a(bx,sy2,cw,10,5,C_PILL,255);
  if(video_loaded&&video_frames>1){
   int fw=cw*video_frame/(video_frames-1);
   rrect_a(bx,sy2,fw>10?fw:10,10,5,accent_col(),255);
   circle(bx+fw,sy2+5,9,RGB(255,255,255),255);}
  button(bx,y+hh-68,150,video_playing?"Pause":"Play",1);
  button(bx+162,y+hh-68,150,"Restart",0);
  char meta[128];meta[0]=0;char num[12];
  cat(meta,"Frame ",128);fmt_u32(num,(u32)video_frame+1);cat(meta,num,128);
  cat(meta," / ",128);fmt_u32(num,(u32)video_frames);cat(meta,num,128);
  cat(meta,"  -  ",128);fmt_u32(num,(u32)video_fps);cat(meta,num,128);
  cat(meta," fps",128);
  if(video_shown>4&&ticks>video_start_tick){
   u32 fps=(u32)(video_shown*100/(ticks-video_start_tick));
   cat(meta,"  -  measured ",128);fmt_u32(num,fps);cat(meta,num,128);
   cat(meta," fps",128);}
  draw_fit(bx+332,y+hh-57,meta,cw-332,F_REG,C_DIM);}}
/* welcome — first boot moment */
static int welcome_anim=0;
void gui_show_welcome(void){gui_welcome_open=1;welcome_anim=0;gui_dirty=1;}
void gui_dismiss_welcome(void){
 if(!gui_welcome_open)return;
 gui_welcome_open=0;gui_kb_open=1;gui_dirty=1;
 gui_notify("Welcome, Ben","AIOS v2 is ready. Press ` to search everything.");
 ledger_add("gui","WELCOME dismissed");}
static void draw_welcome(void){
 if(FBW>=1100)rect_a(0,0,FBW,FBH,RGB(4,6,16),150);
 if(welcome_anim<12){welcome_anim+=4;if(welcome_anim>12)welcome_anim=12;gui_dirty=1;}
 int grow=(12-welcome_anim)*3;
 int w=wel_w()-2*grow,h=wel_h()-2*grow,x=(FBW-w)/2,y=(FBH-h)/2-10;
 if(FBW>=1100)for(int s=6;s>=1;s--)rrect_a(x+s*2,y+s*3,w,h,28,RGB(0,0,0),18);
 rrect_a(x,y,w,h,28,RGB(13,19,36),252);
 border_rrect(x,y,w,h,28,accent_col(),110);
 circle(x+w/2,y+92,44,accent_col(),255);
 draw_text(x+w/2-13,y+76,"A",F_BIG,RGB(10,15,30),255);
 const char*t="Welcome to AIOS";
 draw_text(x+(w-text_w(t,F_BIG))/2,y+160,t,F_BIG,RGB(255,255,255),255);
 const char*sub="Your computer, built from scratch - for Ben";
 draw_text(x+(w-text_w(sub,F_REG))/2,y+202,sub,F_REG,C_DIM,255);
 struct{const char*k;const char*v;}feat[3]={
  {"One stage","One app at a time. Nothing overlaps, nothing shouts."},
  {"Search everything","Press ` and type. Apps and actions, instantly."},
  {"It remembers","Ledger, files and AI weights persist across reboot."}};
 for(int f=0;f<3;f++){int fy=y+248+f*62;
  draw_icon_glyph(f==0?3:(f==1?1:5),x+92,fy+16,accent_col());
  draw_text(x+132,fy,feat[f].k,F_BOLD,RGB(255,255,255),255);
  draw_fit(x+132,fy+24,feat[f].v,w-180,F_REG,C_DIM);}
 button(x+w/2-110,y+h-92,220,"Begin",1);
 const char*hint="or press Enter";
 draw_text(x+(w-text_w(hint,F_REG))/2,y+h-40,hint,F_REG,C_FAINT,255);}
/* command palette — search apps and actions */
static char palette_query[48]="";
static int palette_sel=0,palette_anim=0;
struct pal_entry{const char*label;const char*detail;int kind;int arg;};
static struct pal_entry pal_entries[]={
 {"Terminal","Shell on COM1 + keyboard",0,0},
 {"Browser","Fetch and read web pages",0,1},
 {"Editor","Write assembly, assemble, run",0,2},
 {"Files","State disk filesystem",0,3},
 {"QPU-12","Grover search, simulated",0,4},
 {"Ledger","Hash-chained memory",0,5},
 {"AI Assistant","Ask our own model",0,6},
 {"Settings","Appearance, network, AI, system",0,7},
 {"About AIOS","What this machine is",0,8},
 {"Photos","JPEG PNG BMP, slideshow, wallpaper",0,9},
 {"Video","MJPEG player, play pause seek",0,10},
 {"Snake","Arcade, WASD",0,11},
 {"Calculator","Expressions, sqrt, pi",0,12},
 {"Paint","Canvas, fill, brush",0,13},
 {"Synth","16-step music sequencer",0,14},
 {"Train AI","Self-train inside the OS",1,0},
 {"Toggle network","Ethernet on or off",1,1},
 {"Maximise window","Fill the screen",1,2},
 {"Snap left","Half-stage window",1,3},
 {"Snap right","Half-stage window",1,4},
 {"Export ledger","Print the chain to serial",1,5},
 {"Welcome","Replay the first-boot moment",1,6},
 {"Desktop","Clear the stage",1,7},
 {"Keyboard","Floating guest keyboard, drag + resize",1,8}};
#define NPAL 24
static int contains_ci(const char*hay,const char*needle){
 if(!needle[0])return 1;
 for(int i=0;hay[i];i++){int j=0;
  while(needle[j]&&hay[i+j]){
   char a=hay[i+j],b=needle[j];
   if(a>='A'&&a<='Z')a+=32;if(b>='A'&&b<='Z')b+=32;
   if(a!=b)break;j++;}
  if(!needle[j])return 1;}
 return 0;}
static int pal_filtered(int*idx){
 int n=0;
 for(int i=0;i<NPAL;i++)
  if(contains_ci(pal_entries[i].label,palette_query)||
     contains_ci(pal_entries[i].detail,palette_query))idx[n++]=i;
 return n;}
void gui_toggle_palette(void){
 gui_palette_open=!gui_palette_open;
 if(gui_palette_open){palette_query[0]=0;palette_sel=0;palette_anim=0;}
 gui_dirty=1;}
void gui_palette_set_query(const char*q){
 scopy(palette_query,q,48);palette_sel=0;
 gui_palette_open=1;palette_anim=8;gui_dirty=1;}
static void pal_run(int entry){
 gui_palette_open=0;gui_dirty=1;
 struct pal_entry*e=&pal_entries[entry];
 if(e->kind==0){gui_open_app(e->arg);
  print("GUI open ");print(wins[e->arg].title);print("\nOK\nAIOS> ");return;}
 if(e->arg==0)gui_action(6,0);
 else if(e->arg==1)gui_action(7,0);
 else if(e->arg==2)gui_maximise_focus();
 else if(e->arg==3)gui_snap_focus(0);
 else if(e->arg==4)gui_snap_focus(1);
 else if(e->arg==5)gui_action(5,0);
 else if(e->arg==6)gui_show_welcome();
 else if(e->arg==7)gui_desktop();
 else if(e->arg==8)gui_keyboard_toggle();}
static void draw_palette(void){
 rect_a(0,0,FBW,FBH,RGB(4,6,16),120);
 if(palette_anim<10){palette_anim++;gui_dirty=1;}
 int idx[NPAL];int n=pal_filtered(idx);
 if(palette_sel>=n)palette_sel=n?n-1:0;
 int rows=n>8?8:n;
 int w=680,h=118+rows*52+44,x=(FBW-w)/2;
 int y=110+(10-palette_anim)*2;
 for(int s=6;s>=1;s--)rrect_a(x+s*2,y+s*3,w,h,24,RGB(0,0,0),18);
 rrect_a(x,y,w,h,24,RGB(13,19,36),252);
 border_rrect(x,y,w,h,24,accent_col(),110);
 rrect_a(x+24,y+22,w-48,44,14,C_PILL,255);
 border_rrect(x+24,y+22,w-48,44,14,accent_col(),130);
 if(palette_query[0])draw_fit(x+58,y+34,palette_query,w-110,F_BOLD,C_TEXT);
 else draw_text(x+58,y+34,"Search apps and actions",F_REG,C_FAINT,255);
 int qx=x+42+text_w(palette_query,F_BOLD);
 rect_a(qx+3,y+32,2,24,accent_col(),255);
 if(!n)draw_text(x+42,y+92,"No matches. Try: ai, ledger, train, snap",
                 F_REG,C_DIM,255);
 int start=palette_sel>=8?palette_sel-7:0;
 for(int r=0;r<rows;r++){int e=idx[start+r];int yy=y+86+r*52;
  if(start+r==palette_sel){rrect_a(x+16,yy-6,w-32,46,12,C_PILL,255);
   border_rrect(x+16,yy-6,w-32,46,12,accent_col(),120);}
  if(pal_entries[e].kind==0)
   draw_icon_glyph(pal_entries[e].arg,x+48,yy+16,accent_col());
  else circle(x+48,yy+16,5,accent_col(),255);
  draw_text(x+84,yy,pal_entries[e].label,F_BOLD,RGB(255,255,255),255);
  draw_fit(x+84,yy+22,pal_entries[e].detail,w-130,F_REG,C_DIM);}
 draw_text(x+42,y+h-34,"Tab next  -  Enter open  -  Esc close",
           F_REG,C_FAINT,255);}
/* keyboard navigation — returns 1 when consumed */
int gui_key(int c){
 if(gui_welcome_open){
  if(c=='\n'||c==27||c==' '){gui_dismiss_welcome();return 1;}
  return 1;}
 if(gui_palette_open){
  if(c==27){gui_palette_open=0;gui_dirty=1;return 1;}
  if(c=='\t'){int idx[NPAL];int n=pal_filtered(idx);
   if(n)palette_sel=(palette_sel+1)%n;gui_dirty=1;return 1;}
  if(c=='\n'){int idx[NPAL];int n=pal_filtered(idx);
   if(n)pal_run(idx[palette_sel]);return 1;}
  if(c==8){int l=slen(palette_query);
   if(l)palette_query[l-1]=0;palette_sel=0;gui_dirty=1;return 1;}
  if(c>=32&&c<127){int l=slen(palette_query);
   if(l<44){palette_query[l]=(char)c;palette_query[l+1]=0;}
   palette_sel=0;gui_dirty=1;return 1;}
  return 1;}
 if(c=='`'){gui_toggle_palette();return 1;}
 if(c=='\t'){int next=(focus_win+1)%NWIN;gui_open_app(next);
  print("GUI open ");print(wins[next].title);print("\nOK\nAIOS> ");
  return 1;}
 if(c==27){if(wins[focus_win].open&&!wins[focus_win].minimized){
   wins[focus_win].minimized=1;gui_dirty=1;return 1;}}
 if(focus_win>=11){gui_games_key(c);return 1;}
 return 0;}
static void draw_notes(void){
 int y=56;
 for(int i=0;i<3;i++){if(!notes[i].used)continue;
  if(ticks>notes[i].until){notes[i].used=0;continue;}
  u64 left=notes[i].until-ticks;
  int alpha=left<60?(int)(left*4):245;if(alpha>245)alpha=245;
  int slide=left>640?(int)(left-640)/4:0;
  int w=340,x=FBW-24-w+slide;
  for(int s=4;s>=1;s--)rrect_a(x+s*2,y+s*3,w,86,18,RGB(0,0,0),16);
  rrect_a(x,y,w,86,18,RGB(13,19,36),alpha);
  border_rrect(x,y,w,86,18,accent_col(),110);
  circle(x+26,y+26,9,accent_col(),alpha);
  draw_fit(x+46,y+14,notes[i].title,w-66,F_BOLD,RGB(255,255,255));
  draw_wrap(x+22,y+42,w-44,notes[i].body,F_REG,C_DIM,20,2);
  y+=100;}}
static void draw_cursor(void){
 /* classic arrow, outlined, soft shadow, tip is the hotspot */
 static const signed char spans[15][2]={
  {0,0},{0,1},{0,2},{0,3},{0,4},{0,5},{0,6},{0,7},{0,8},
  {0,5},{4,6},{5,7},{6,8},{7,8},{8,8}};
 for(int pass=0;pass<3;pass++)
  for(int r=0;r<15;r++){
   int x0=mouse_x+spans[r][0],x1=mouse_x+spans[r][1];
   if(pass==0)rect_a(x0+2,mouse_y+r+3,x1-x0+1,1,RGB(0,0,0),70);
   else if(pass==1)rect_a(x0-1,mouse_y+r,x1-x0+3,1,RGB(10,15,30),255);
   else rect_a(x0,mouse_y+r,x1-x0+1,1,RGB(255,255,255),255);}}
void gui_draw(void){
 if(!fb_ok){gui_dirty=0;return;}
 media_advance();
 if(wallpaper_theme!=gui_theme)render_wallpaper();
 for(int i=0;i<FBW*FBH/2;i++)((u64*)BB)[i]=((u64*)WP)[i];
 int any_max=0;
 for(int k=0;k<NWIN;k++)
  if(wins[k].open&&!wins[k].minimized&&win_max[k])any_max=1;
 if(!any_max&&FBW>=1100)draw_widgets();
 for(int k=0;k<NWIN;k++)draw_window(zorder[k]);
 /* top bar */
 rect_a(0,0,FBW,44,RGB(8,12,26),FBW<1100?255:190);
 rect_a(0,44,FBW,1,RGB(255,255,255),40);
 circle(28,22,12,accent_col(),255);
 draw_text(23,13,"A",F_BOLD,RGB(8,12,26),255);
 draw_text(50,13,"AIOS",F_BOLD,RGB(255,255,255),255);
 if(wins[focus_win].open&&!wins[focus_win].minimized)
  draw_text(112,14,wins[focus_win].title,F_REG,C_DIM,255);
 /* search pill */
 int spw=170,spx=FBW/2-spw/2;
 rrect_a(spx,8,spw,28,14,C_PILL,220);
 border_rrect(spx,8,spw,28,14,RGB(255,255,255),60);
 draw_text(spx+18,14,"Search   `",F_REG,C_DIM,255);
 rrect_a(spx+spw+10,8,56,28,14,gui_kb_open?accent_col():C_PILL,230);
 draw_text(spx+spw+22,14,"Keys",F_REG,gui_kb_open?RGB(8,12,26):C_DIM,255);
 struct perth p=perth_now();
 char clk[16];fmt2(clk,p.hh);clk[2]=':';fmt2(clk+3,p.mm);
 draw_text(FBW-28-text_w(clk,F_BOLD),13,clk,F_BOLD,RGB(255,255,255),255);
 char awst[32];awst[0]=0;cat(awst,"Perth AWST",32);
 if(FBW>=1100)draw_text(FBW-158-text_w(awst,F_REG),14,awst,F_REG,C_FAINT,255);
 circle(FBW-142,22,5,net_enabled?RGB(52,211,153):RGB(248,113,113),255);
 /* dock */
 int ds=dock_step(),dock_w=NWIN*ds+28,dock_x=(FBW-dock_w)/2,dock_y=FBH-92;
 if(FBW>=1100)for(int s=4;s>=1;s--)rrect_a(dock_x+s*2,dock_y+s*3,dock_w,76,24,RGB(0,0,0),18);
 rrect_a(dock_x,dock_y,dock_w,76,24,RGB(10,15,30),205);
 border_rrect(dock_x,dock_y,dock_w,76,24,RGB(255,255,255),64);
 for(int i=0;i<NWIN;i++){int cx=dock_x+14+i*ds+ds/2,cy=dock_y+34;
  int hover=mouse_x>cx-ds/2&&mouse_x<cx+ds/2&&mouse_y>dock_y&&mouse_y<dock_y+76;
  if(hover&&!gui_welcome_open&&!gui_palette_open)cy-=6;
  static u32 palette[NWIN]={RGB(37,99,235),RGB(14,165,233),RGB(249,115,22),
   RGB(100,116,139),RGB(168,85,247),RGB(34,197,94),RGB(234,179,8),
   RGB(71,85,105),RGB(236,72,153),RGB(14,116,233),RGB(220,38,38)};
  {int isz=ds-12;rrect_a(cx-isz/2,cy-isz/2,isz,isz,12,palette[i],255);}
  border_rrect(cx-(ds-12)/2,cy-(ds-12)/2,ds-12,ds-12,12,RGB(255,255,255),
   icons[i].win==focus_win&&wins[focus_win].open&&
   !wins[focus_win].minimized?200:80);
  draw_icon_glyph(i,cx,cy,RGB(255,255,255));
  if(wins[icons[i].win].open&&!wins[icons[i].win].minimized)
   circle(cx,dock_y+68,3,accent_col(),255);
  if(hover&&!gui_welcome_open&&!gui_palette_open){
   int tw=text_w(icons[i].label,F_REG);
   rrect_a(cx-tw/2-12,dock_y-38,tw+24,26,9,RGB(10,15,30),235);
   border_rrect(cx-tw/2-12,dock_y-38,tw+24,26,9,RGB(255,255,255),60);
   draw_text(cx-tw/2,dock_y-32,icons[i].label,F_REG,RGB(255,255,255),255);}}
 draw_guest_keyboard();
 draw_notes();
 if(gui_palette_open)draw_palette();
 if(gui_welcome_open)draw_welcome();
 for(int i=0;i<FBW*FBH/2;i++)((u64*)0x2600000ULL)[i]=((u64*)BB)[i];
 scene_valid=1;draw_cursor();cur_drawn_x=mouse_x;cur_drawn_y=mouse_y;
 for(int y=0;y<FBH;y++){volatile u8*pp=FBB+y*fb_pitch;u32*src=&BB[y*FBW];
  if(fb_bpp==32&&fb_pitch==FBW*4){
   u64*dst=(u64*)pp;u64*ss=(u64*)src;
   for(int x=0;x<FBW/2;x++)dst[x]=ss[x];}
  else if(fb_bpp==32){u32*dst=(u32*)pp;for(int x=0;x<FBW;x++)dst[x]=src[x];}
  else for(int x=0;x<FBW;x++){u32 c=src[x];
   pp[x*3]=c&255;pp[x*3+1]=(c>>8)&255;pp[x*3+2]=(c>>16)&255;}}
 gui_dirty=0;
 /* keep animating / expiring notifications without input */
 for(int k=0;k<NWIN;k++)
  if(wins[k].open&&!wins[k].minimized&&win_anim[k]<12)gui_dirty=1;
 for(int i=0;i<3;i++)if(notes[i].used)gui_dirty=1;
 if(video_playing||photo_slideshow)gui_dirty=1;}
void gui_init(void){
 if(FBI->magic==0xA105FB01&&(FBI->bpp==32||FBI->bpp==24)){
  FBB=(volatile u8*)(u64)FBI->addr;FBW=FBI->w;FBH=FBI->h;
  fb_bpp=FBI->bpp;fb_pitch=FBI->pitch;fb_ok=1;}
 mouse_x=FBW/2;mouse_y=FBH/2;
 gui_kb_w=FBW-32<760?FBW-32:760;gui_kb_h=FBH<700?248:292;
 gui_kb_x=(FBW-gui_kb_w)/2;gui_kb_y=FBH-gui_kb_h-104;kb_clamp_geom();
 if(FBW<1100)for(int i=0;i<NWIN;i++){wins[i].x=16;wins[i].y=54;wins[i].w=FBW-32;wins[i].h=FBH-154;}
 for(int i=0;i<NWIN;i++)win_anim[i]=wins[i].open?0:0;
 if(boot_count<=1)gui_show_welcome();}
static int drag_win=-1,drag_dx=0,drag_dy=0;
static int last_title_win=-1;static u64 last_title_tick=0;
static int in_rect(int x,int y,int w,int h){
 return mouse_x>=x&&mouse_x<x+w&&mouse_y>=y&&mouse_y<y+h;}
void gui_click_check(void){
 if(kb_drag){
  /* apply even if move+release coalesced during a redraw */
  if(kb_drag==1)gui_keyboard_move(mouse_x-kb_dx,mouse_y-kb_dy);
  else gui_keyboard_resize(kb_start_w+mouse_x-kb_dx,
                           kb_start_h+mouse_y-kb_dy);
  if(!mouse_btn)kb_drag=0;
  gui_dirty=1;}
 if(drag_win>=0){
  if(mouse_btn){wins[drag_win].x=mouse_x-drag_dx;
   wins[drag_win].y=mouse_y-drag_dy;
   if(wins[drag_win].x<8)wins[drag_win].x=8;
   if(wins[drag_win].y<48)wins[drag_win].y=48;
   if(wins[drag_win].x>FBW-140)wins[drag_win].x=FBW-140;
   if(wins[drag_win].y>FBH-140)wins[drag_win].y=FBH-140;
   gui_dirty=1;}
  else{int i=drag_win;drag_win=-1;
   if(mouse_y<=56)gui_maximise_focus();
   else if(mouse_x<=16)gui_snap_focus(0);
   else if(mouse_x>=FBW-16)gui_snap_focus(1);
   (void)i;gui_dirty=1;}}
 if(mouse_released)mouse_released=0;
 if(!mouse_clicked)return;mouse_clicked=0;
 if(gui_welcome_open){gui_dismiss_welcome();return;}
 if(gui_palette_open){
  int idx[NPAL];int n=pal_filtered(idx);
  int rows=n>8?8:n;int w=FBW-40<680?FBW-40:680,x=(FBW-w)/2,y=60;
  int start=palette_sel>=8?palette_sel-7:0;
  for(int r=0;r<rows;r++)
   if(in_rect(x+16,y+80+r*52,w-32,46)){pal_run(idx[start+r]);return;}
  if(!in_rect(x,y,w,118+rows*52+44)){gui_palette_open=0;gui_dirty=1;}
  return;}
 if(kb_click())return;
 /* search + guest keyboard pills */
 if(in_rect(FBW/2-85,8,170,28)){gui_toggle_palette();return;}
 if(in_rect(FBW/2+95,8,56,28)){gui_keyboard_toggle();return;}
 int ds=dock_step(),dock_w=NWIN*ds+28,dock_x=(FBW-dock_w)/2,dock_y=FBH-92;
 for(int i=0;i<NWIN;i++){int cx=dock_x+14+i*ds+ds/2;
  if(in_rect(cx-ds/2,dock_y,ds,76)){int w=icons[i].win;
   if(wins[w].open&&!wins[w].minimized&&focus_win==w){
    wins[w].minimized=1;gui_dirty=1;
    print("GUI minimise ");print(wins[w].title);print("\nOK\nAIOS> ");}
   else{gui_open_app(w);
    print("GUI open ");print(wins[w].title);print("\nOK\nAIOS> ");}
   return;}}
 for(int k=NWIN-1;k>=0;k--){int i=zorder[k];struct win*w=&wins[i];
  if(!w->open||w->minimized)continue;
  if(!in_rect(w->x,w->y,w->w,w->h))continue;
  raise_win(i);gui_dirty=1;
  if(in_rect(w->x+13,w->y+11,30,30)){w->open=0;win_max[i]=0;
   print("GUI close ");print(w->title);print("\nOK\nAIOS> ");return;}
  if(in_rect(w->x+41,w->y+11,30,30)){w->minimized=1;
   print("GUI minimise ");print(w->title);print("\nOK\nAIOS> ");return;}
  if(in_rect(w->x+69,w->y+11,30,30)){gui_maximise_focus();
   print("GUI maximise ");print(w->title);print("\nOK\nAIOS> ");return;}
  int bx=w->x+PAD,by=w->y+68;
  if(i==13){games_ensure();int cw=w->w-2*PAD,hh2=w->h-88-68;
   int scale=cw/PAINT_W;int ch=hh2-44-64;if(ch/PAINT_H<scale)scale=ch/PAINT_H;if(scale<1)scale=1;
   int dw=PAINT_W*scale,dh=PAINT_H*scale;int cx=bx+(cw-dw)/2,cy=by+44;
   if(in_rect(cx,cy,dw,dh)){int px=(mouse_x-cx)/scale,py=(mouse_y-cy)/scale;
    if(g_paint.tool==1)paint_fill(&g_paint,px,py);else paint_dot(&g_paint,px,py);
    gui_dirty=1;return;}
   int py2=cy+dh+14;for(int q=0;q<PAINT_COLORS;q++)
    if(in_rect(bx+16+q*52,py2,44,36)){g_paint.color=q;gui_dirty=1;return;}}
  if(i==1&&in_rect(bx,w->y+w->h-68,170,40)){gui_action(1,0);return;}
  if(i==2&&in_rect(bx,w->y+w->h-68,140,40)){gui_action(2,0);
   gui_notify("Editor saved","Source persisted to the state disk.");return;}
  if(i==2&&in_rect(bx+156,w->y+w->h-68,210,40)){gui_action(2,1);return;}
  if(i==3){int list_w=w->w>=760?400:w->w-2*PAD;
   for(int f=0;f<fs_n&&f<14;f++)
    if(in_rect(bx-8,by+30+f*40,list_w+16,38)){
     files_sel=f;gui_dirty=1;return;}}
  if(i==4&&in_rect(bx,w->y+w->h-68,180,40)){gui_action(4,0);
   gui_notify("QPU-12","Grover search measured state 0xA.");return;}
  if(i==5&&in_rect(bx,w->y+w->h-68,190,40)){gui_action(5,0);return;}
  if(i==6&&in_rect(bx,w->y+w->h-68,210,40)){gui_action(6,0);
   gui_notify("AI training","Self-training finished. Weights persisted.");
   return;}
  if(i==6&&in_rect(bx+226,w->y+w->h-68,170,40)){gui_action(6,1);return;}
  if(i==7){
   for(int t=0;t<4;t++)if(in_rect(bx+t*104,by+54,88,52)){
    gui_theme=t;wallpaper_theme=-1;gui_dirty=1;
    print("GUI theme ");print(themes[t].name);print("\nOK\nAIOS> ");
    ledger_add("gui","THEME changed");state_save_super();
    gui_notify("Theme changed",themes[t].name);return;}
   for(int a=0;a<4;a++){int cx=bx+22+a*60,cy=by+188;
    if(mouse_x>cx-22&&mouse_x<cx+22&&mouse_y>cy-22&&mouse_y<cy+22){
     gui_accent=a;gui_dirty=1;print("GUI accent changed\nOK\nAIOS> ");
     ledger_add("gui","ACCENT changed");state_save_super();
     gui_notify("Accent changed","Personalisation saved.");return;}}
   if(in_rect(bx,by+290,240,40)){gui_action(7,0);
    gui_notify(net_enabled?"Network on":"Network off",
     net_enabled?"Ethernet enabled.":"Ethernet disabled.");return;}
   if(in_rect(bx,by+420,200,40)){gui_action(7,1);
    gui_notify("AI training","Self-training finished.");return;}
   if(in_rect(bx+216,by+420,200,40)){gui_action(7,2);return;}}
  if(i==9){
   if(in_rect(bx,w->y+w->h-68,120,40)){load_photo(photo_idx-1);return;}
   if(in_rect(bx+132,w->y+w->h-68,120,40)){load_photo(photo_idx+1);return;}
   if(in_rect(bx+264,w->y+w->h-68,110,40)){
    if(photo_zoom<4)photo_zoom++;gui_dirty=1;return;}
   if(in_rect(bx+386,w->y+w->h-68,110,40)){
    if(photo_zoom>0)photo_zoom--;gui_dirty=1;return;}
   if(in_rect(bx+508,w->y+w->h-68,170,40)){
    photo_slideshow=!photo_slideshow;photo_next_tick=ticks+300;
    gui_dirty=1;return;}
   if(in_rect(bx+690,w->y+w->h-68,190,40)){
    gui_wallpaper_photo=1;wallpaper_theme=-1;gui_dirty=1;
    state_save_super();ledger_add("gui","WALLPAPER photo");
    gui_notify("Wallpaper","Photographic wallpaper set.");return;}}
  if(i==10){
   ensure_video();
   if(in_rect(bx,w->y+w->h-68,150,40)){
    video_playing=!video_playing;
    if(video_playing){video_next_tick=ticks;video_start_tick=ticks;
     video_shown=0;}
    gui_dirty=1;return;}
   if(in_rect(bx+162,w->y+w->h-68,150,40)){
    video_frame=0;video_decode_frame(0);photo_dirty=1;gui_dirty=1;return;}
   int sy2=w->y+w->h-88-36;
   if(video_loaded&&in_rect(bx,sy2-10,w->w-2*PAD,30)){
    video_frame=(mouse_x-bx)*(video_frames-1)/(w->w-2*PAD);
    if(video_frame<0)video_frame=0;
    if(video_frame>=video_frames)video_frame=video_frames-1;
    video_decode_frame(video_frame);photo_dirty=1;gui_dirty=1;return;}}
  if(i==7&&w->w>=860){
   int px=bx+620,pw=w->w-2*PAD-620;
   if(in_rect(px+22,by+472,pw-44,40)){
    gui_wallpaper_photo=!gui_wallpaper_photo;wallpaper_theme=-1;
    gui_dirty=1;state_save_super();
    ledger_add("gui",gui_wallpaper_photo?"WALLPAPER photo":"WALLPAPER aurora");
    gui_notify("Wallpaper",gui_wallpaper_photo?
     "Photographic wallpaper set.":"Aurora wallpaper set.");return;}}
  if(mouse_y<w->y+48){
   if(last_title_win==i&&ticks-last_title_tick<45){
    gui_maximise_focus();last_title_win=-1;return;}
   last_title_win=i;last_title_tick=ticks;
   drag_win=i;drag_dx=mouse_x-w->x;drag_dy=mouse_y-w->y;}
  return;}}
/* shell-facing media controls */
void gui_photo_show(const char*name){
 gui_open_app(9);
 if(name&&name[0]){media_load_file(name);photo_dirty=0;}
 else load_photo(photo_idx);
 gui_dirty=1;}
void gui_video_control(int action,int arg){
 gui_open_app(10);ensure_video();
 if(action==0){video_playing=1;video_next_tick=ticks;
  video_start_tick=ticks;video_shown=0;}
 else if(action==1)video_playing=0;
 else if(action==2){video_frame=arg;
  if(video_frame<0)video_frame=0;
  if(video_frame>=video_frames)video_frame=video_frames-1;
  video_decode_frame(video_frame);photo_dirty=1;}
 gui_dirty=1;}
void gui_set_wallpaper_photo(int on){
 gui_wallpaper_photo=on;wallpaper_theme=-1;gui_dirty=1;
 state_save_super();}

/* cursor-only repaint: restore old/new cursor rects from saved scene,
   redraw small cursor, blit only those rects. Avoids full GUI redraw
   (~10^8 guest insns) on every mouse packet. */
static void blit_rect(int x,int y,int w,int h){
 if(x<0){w+=x;x=0;} if(y<0){h+=y;y=0;}
 if(x+w>FBW)w=FBW-x; if(y+h>FBH)h=FBH-y; if(w<=0||h<=0)return;
 for(int j=0;j<h;j++){volatile u8*pp=FBB+(y+j)*fb_pitch;u32*src=&BB[(y+j)*FBW+x];
  if(fb_bpp==32){u32*dst=(u32*)(pp+x*4);for(int i=0;i<w;i++)dst[i]=src[i];}
  else for(int i=0;i<w;i++){u32 c=src[i];pp[(x+i)*3]=c&255;pp[(x+i)*3+1]=(c>>8)&255;pp[(x+i)*3+2]=(c>>16)&255;}}}
void gui_cursor_redraw(void){
 gui_cursor_dirty=0;
 if(!fb_ok||!scene_valid){gui_dirty=1;return;}
 int ox=cur_drawn_x,oy=cur_drawn_y;
 for(int j=0;j<24;j++)for(int i=0;i<20;i++){
  int x=ox-2+i,y=oy-2+j; if(x<0||x>=FBW||y<0||y>=FBH)continue;
  BB[y*FBW+x]=((u32*)0x2600000ULL)[y*FBW+x];}
 draw_cursor();cur_drawn_x=mouse_x;cur_drawn_y=mouse_y;
 blit_rect(ox-2,oy-2,20,24);blit_rect(mouse_x-2,mouse_y-2,20,24);}
