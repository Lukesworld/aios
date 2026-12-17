#include "calc.h"
typedef struct{const char*p;int err;} ps;
static gp_i64 parse_expr(ps*s);
static void skip(ps*s){while(*s->p==' ')s->p++;}
static int mul_checked(gp_i64 a,gp_i64 b,gp_i64*out){
 /* split to avoid __int128 (freestanding-safe on plain x86-64 too) */
 gp_i64 ah=a/1000, al=a%1000, bh=b/1000, bl=b%1000;
 /* (ah*1000+al)(bh*1000+bl)/1e6 = ah*bh + (ah*bl+al*bh)/1000 + al*bl/1e6 */
 if(ah!=0&&(bh>4000000000000000000LL/(ah>0?ah:-ah)||
            bh<-4000000000000000000LL/(ah>0?ah:-ah)))
  return 0;
 *out=ah*bh+(ah*bl+al*bh)/1000+(al*bl)/1000000; return 1;}
static gp_i64 isqrt64(gp_u64 n){gp_u64 r=0,bit=1ULL<<62;
 while(bit>n)bit>>=2;
 while(bit){if(n>=r+bit){n-=r+bit;r=(r>>1)+bit;}else r>>=1;bit>>=2;}
 return (gp_i64)r;}
static gp_i64 parse_primary(ps*s){
 skip(s); char c=*s->p;
 if(c=='('){s->p++;gp_i64 v=parse_expr(s);skip(s);
  if(*s->p!=')')s->err=CALC_ERR_SYNTAX; else s->p++; return v;}
 if((c>='0'&&c<='9')||c=='.'){
  gp_i64 ip=0; int any=0;
  while(*s->p>='0'&&*s->p<='9'){any=1;
   if(ip>900000000000LL){s->err=CALC_ERR_RANGE;return 0;}
   ip=ip*10+(*s->p-'0');s->p++;}
  gp_i64 frac=0,div=1;
  if(*s->p=='.'){s->p++;
   while(*s->p>='0'&&*s->p<='9'){any=1;
    if(div<=100000){frac=frac*10+(*s->p-'0');div*=10;} s->p++;}}
  if(!any){s->err=CALC_ERR_SYNTAX;return 0;}
  while(div<CALC_SCALE){frac*=10;div*=10;}
  return ip*CALC_SCALE+frac;}
 if(c>='a'&&c<='z'){
  char name[8];int n=0;
  while(*s->p>='a'&&*s->p<='z'&&n<7)name[n++]=*s->p++;
  name[n]=0;
  if(n==2&&name[0]=='p'&&name[1]=='i')return 3141593;
  if(n==1&&name[0]=='e')return 2718282;
  skip(s); if(*s->p!='('){s->err=CALC_ERR_SYNTAX;return 0;} s->p++;
  gp_i64 a=parse_expr(s),b=0; skip(s);
  if(*s->p==','){s->p++;b=parse_expr(s);skip(s);}
  if(*s->p!=')'){s->err=CALC_ERR_SYNTAX;return 0;} s->p++;
  if(n==4&&name[0]=='s'){ /* sqrt */
   if(a<0){s->err=CALC_ERR_DOMAIN;return 0;}
   return isqrt64((gp_u64)a*(gp_u64)CALC_SCALE);}
  if(n==3&&name[0]=='a')return a<0?-a:a;                 /* abs */
  if(n==3&&name[1]=='i')return a<b?a:b;                  /* min */
  if(n==3&&name[1]=='a')return a>b?a:b;                  /* max */
  s->err=CALC_ERR_SYNTAX;return 0;}
 s->err=CALC_ERR_SYNTAX;return 0;}
static gp_i64 parse_unary(ps*s);
static gp_i64 parse_factor(ps*s){
 gp_i64 base=parse_unary(s); skip(s);
 if(*s->p=='^'){s->p++;gp_i64 ex=parse_factor(s);
  if(ex%CALC_SCALE!=0||ex>64*CALC_SCALE||ex<-64*CALC_SCALE){
   s->err=CALC_ERR_RANGE;return 0;}
  int e=(int)(ex/CALC_SCALE); gp_i64 r=CALC_SCALE,b=base;
  if(e<0){if(!base){s->err=CALC_ERR_DIV0;return 0;}
   b=(CALC_SCALE*CALC_SCALE)/base; e=-e;}
  while(e){if(e&1){if(!mul_checked(r,b,&r)){s->err=CALC_ERR_RANGE;return 0;}}
   e>>=1; if(e&&!mul_checked(b,b,&b)){s->err=CALC_ERR_RANGE;return 0;}}
  return r;}
 return base;}
static gp_i64 parse_unary(ps*s){skip(s);
 if(*s->p=='-'){s->p++;return -parse_unary(s);}
 if(*s->p=='+'){s->p++;return parse_unary(s);}
 return parse_primary(s);}
static gp_i64 parse_term(ps*s){
 gp_i64 v=parse_factor(s);
 for(;;){skip(s);char c=*s->p;
  if(c!='*'&&c!='/'&&c!='%')return v; s->p++;
  gp_i64 r=parse_factor(s); if(s->err)return 0;
  if(c=='*'){if(!mul_checked(v,r,&v)){s->err=CALC_ERR_RANGE;return 0;}}
  else if(c=='/'){if(!r){s->err=CALC_ERR_DIV0;return 0;}
   /* exact to 1e-6 by digit-wise long division, no __int128 needed */
   if(r>400000000000000000LL||r<-400000000000000000LL){
    s->err=CALC_ERR_RANGE;return 0;}
   gp_i64 q=v/r, rem=v%r;
   if(q>9000000000000LL||q<-9000000000000LL){
    s->err=CALC_ERR_RANGE;return 0;}
   gp_i64 frac=0;
   for(int i=0;i<6;i++){rem*=10;frac=frac*10+rem/r;rem%=r;}
   v=q*CALC_SCALE+frac;}
  else{if(!r){s->err=CALC_ERR_DIV0;return 0;} v%=r;}}}
static gp_i64 parse_expr(ps*s){
 gp_i64 v=parse_term(s);
 for(;;){skip(s);char c=*s->p;
  if(c!='+'&&c!='-')return v; s->p++;
  gp_i64 r=parse_term(s); if(s->err)return 0;
  v=(c=='+')?v+r:v-r;}}
int calc_eval(const char*expr,gp_i64*out){
 ps s={expr,0}; gp_i64 v=parse_expr(&s); skip(&s);
 if(!s.err&&*s.p)s.err=CALC_ERR_SYNTAX;
 if(s.err)return s.err; *out=v; return CALC_OK;}
void calc_format(char*out,int cap,gp_i64 v){
 char tmp[40];int neg=v<0; gp_u64 u=neg?(gp_u64)(-v):(gp_u64)v;
 gp_i64 ip=(gp_i64)(u/CALC_SCALE); gp_i64 fr=(gp_i64)(u%CALC_SCALE);
 char ipb[24];gp_itoa(ipb,ip);
 int o=0; if(neg&&v)tmp[o++]='-';
 for(int i=0;ipb[i];i++)tmp[o++]=ipb[i];
 if(fr){char fb[8];gp_i64 d=100000;int last=0;
  for(int i=0;i<6;i++){fb[i]=(char)('0'+fr/d);fr%=d;d/=10;
   if(fb[i]!='0')last=i;}
  tmp[o++]='.';
  for(int i=0;i<=last;i++)tmp[o++]=fb[i];}
 tmp[o]=0;
 int i=0; for(;tmp[i]&&i<cap-1;i++)out[i]=tmp[i]; out[i]=0;}
void calc_ui_init(calc_ui*u){u->expr[0]=0;u->result[0]=0;u->err=0;u->just_evaled=0;}
void calc_ui_key(calc_ui*u,char key){
 int n=0;while(u->expr[n])n++;
 if(key=='C'){calc_ui_init(u);return;}
 if(key==8){if(n)u->expr[n-1]=0;u->just_evaled=0;return;}
 if(key=='='){gp_i64 v;u->err=calc_eval(u->expr,&v);
  if(u->err){const char*e=u->err==CALC_ERR_DIV0?"ERR DIV BY ZERO":
    u->err==CALC_ERR_RANGE?"ERR RANGE":u->err==CALC_ERR_DOMAIN?
    "ERR DOMAIN":"ERR SYNTAX";
   int i=0;while(e[i]){u->result[i]=e[i];i++;}u->result[i]=0;}
  else calc_format(u->result,32,v);
  u->just_evaled=1;return;}
 if(u->just_evaled&&((key>='0'&&key<='9')||key=='('||key=='.')){
  u->expr[0]=0;n=0;u->result[0]=0;}
 if(u->just_evaled&&n==0){/* fresh */}
 u->just_evaled=0;
 if(n<62){u->expr[n]=key;u->expr[n+1]=0;}}
void calc_draw(gp_fb*f,int x,int y,int w,int h,const calc_ui*u){
 gp_rect(f,x,y,w,h,GP_RGB(15,18,32));
 gp_text(f,x+16,y+12,"CALCULATOR",GP_RGB(147,197,253),3);
 int dx=x+16,dy=y+44,dw=w-32,dh=92;
 gp_rect(f,dx,dy,dw,dh,GP_RGB(8,12,24));
 gp_frame(f,dx,dy,dw,dh,GP_RGB(56,89,150));
 gp_text(f,dx+14,dy+12,u->expr[0]?u->expr:"0",GP_RGB(226,232,240),3);
 const char*r=u->result[0]?u->result:"";
 gp_text(f,dx+dw-14-gp_text_w(r,4),dy+46,r,
         u->err?GP_RGB(248,113,113):GP_RGB(74,222,128),4);
 static const char*keys[5]={"C() /","789*","456-","123+","0.=^"};
 /* row0 handled specially below for spacing */
 int kx=x+16,ky=dy+dh+16,kw=(w-32-3*10)/4,kh=(h-(ky-y)-16-4*10)/5;
 for(int row=0;row<5;row++)for(int col=0;col<4;col++){
  char lab[2]={0,0};
  if(row==0){const char*r0[4]={"C","(",")","/"};lab[0]=r0[col][0];}
  else lab[0]=keys[row][col];
  int bx=kx+col*(kw+10),by=ky+row*(kh+10);
  int op=!(lab[0]>='0'&&lab[0]<='9');
  gp_rect(f,bx,by,kw,kh,lab[0]=='='?GP_RGB(22,163,74):
          op?GP_RGB(30,41,70):GP_RGB(24,30,50));
  gp_frame(f,bx,by,kw,kh,GP_RGB(51,65,100));
  gp_text(f,bx+kw/2-gp_text_w(lab,4)/2,by+kh/2-10,lab,
          GP_RGB(238,242,248),4);}}
