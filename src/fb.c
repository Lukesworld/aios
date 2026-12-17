#include "fb.h"
void gp_px(gp_fb*f,int x,int y,gp_u32 c){
 if(x<0||y<0||x>=f->w||y>=f->h)return; f->px[y*f->stride+x]=c;}
gp_u32 gp_getpx(gp_fb*f,int x,int y){
 if(x<0||y<0||x>=f->w||y>=f->h)return 0; return f->px[y*f->stride+x];}
void gp_rect(gp_fb*f,int x,int y,int w,int h,gp_u32 c){
 for(int j=0;j<h;j++)for(int i=0;i<w;i++)gp_px(f,x+i,y+j,c);}
void gp_frame(gp_fb*f,int x,int y,int w,int h,gp_u32 c){
 gp_rect(f,x,y,w,1,c);gp_rect(f,x,y+h-1,w,1,c);
 gp_rect(f,x,y,1,h,c);gp_rect(f,x+w-1,y,1,h,c);}
void gp_circle(gp_fb*f,int cx,int cy,int r,gp_u32 c){
 for(int y=-r;y<=r;y++)for(int x=-r;x<=r;x++)
  if(x*x+y*y<=r*r)gp_px(f,cx+x,cy+y,c);}
void gp_line(gp_fb*f,int x0,int y0,int x1,int y1,gp_u32 c,int thick){
 int dx=x1>x0?x1-x0:x0-x1, dy=y1>y0?y1-y0:y0-y1;
 int steps=dx>dy?dx:dy; if(!steps)steps=1;
 for(int i=0;i<=steps;i++){
  int x=x0+(x1-x0)*i/steps, y=y0+(y1-y0)*i/steps;
  if(thick<=1)gp_px(f,x,y,c); else gp_circle(f,x,y,thick/2,c);}}
static const char *charset=" ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+-*/().=:%<>!?, '#_[]^";
static const char *glyphs[]={
"00000","25755","65656","34443","65556","74647","74644","34553","55755",
"72227","11152","56465","44447","57755","57775","25552","65644","25563",
"65655","34216","72222","55557","55552","55775","55255","55222","71247",
"75557","26227","61247","61216","55711","74616","34652","71222","25252",
"25316","02720","00700","52500","11244","12221","42224","00002","07070",
"02020","51245","12421","42124","22202","61202","00024","00000","22400",
"57575","00007","32223","62226","25000"};
int gp_text_w(const char*s,int scale){int n=0;while(s[n])n++;
 return n? n*4*scale-scale:0;}
int gp_text(gp_fb*f,int x,int y,const char*s,gp_u32 c,int scale){
 if(scale<1)scale=1; int cx=x;
 for(int i=0;s[i];i++){
  char ch=s[i]; if(ch>='a'&&ch<='z')ch=(char)(ch-'a'+'A');
  int idx=0; for(int k=0;charset[k];k++)if(charset[k]==ch){idx=k;break;}
  const char*g=glyphs[idx];
  for(int r=0;r<5;r++){int bits=g[r]-'0';
   for(int col=0;col<3;col++)if(bits&(4>>col))
    gp_rect(f,cx+col*scale,y+r*scale,scale,scale,c);}
  cx+=4*scale;}
 return cx-x-scale;}
void gp_itoa(char*out,gp_i64 v){
 char tmp[24];int n=0,neg=v<0; gp_u64 u=neg?(gp_u64)(-v):(gp_u64)v;
 if(!u)tmp[n++]='0';
 while(u){tmp[n++]=(char)('0'+u%10);u/=10;}
 int o=0; if(neg)out[o++]='-';
 while(n)out[o++]=tmp[--n]; out[o]=0;}
void gp_u32hex(char*out,gp_u32 v,int digits){
 const char*h="0123456789ABCDEF";
 for(int i=digits-1;i>=0;i--){out[i]=h[v&15];v>>=4;} out[digits]=0;}
gp_u32 gp_rng(gp_u32*st){gp_u32 x=*st; if(!x)x=0x9E3779B9u;
 x^=x<<13;x^=x>>17;x^=x<<5;*st=x;return x;}
