#include "paint.h"
const gp_u32 paint_palette[PAINT_COLORS]={
 GP_RGB(15,23,42),GP_RGB(248,250,252),GP_RGB(239,68,68),GP_RGB(249,115,22),
 GP_RGB(234,179,8),GP_RGB(34,197,94),GP_RGB(56,189,248),GP_RGB(59,130,246),
 GP_RGB(168,85,247),GP_RGB(236,72,153)};
void paint_clear(paint*p,gp_u32 c){
 for(int i=0;i<PAINT_W*PAINT_H;i++)p->canvas[i]=c;}
void paint_init(paint*p){p->color=7;p->brush=1;p->tool=0;
 paint_clear(p,paint_palette[1]);}
gp_u32 paint_pixel(const paint*p,int x,int y){
 if(x<0||y<0||x>=PAINT_W||y>=PAINT_H)return 0;
 return p->canvas[y*PAINT_W+x];}
static gp_u32 cur(const paint*p){
 return p->tool==2?paint_palette[1]:paint_palette[p->color];}
void paint_dot(paint*p,int x,int y){
 int r=p->brush; gp_u32 c=cur(p);
 for(int j=-r;j<=r;j++)for(int i=-r;i<=r;i++){
  int xx=x+i,yy=y+j;
  if(i*i+j*j<=r*r+ (r?1:0)&&xx>=0&&yy>=0&&xx<PAINT_W&&yy<PAINT_H)
   p->canvas[yy*PAINT_W+xx]=c;}}
void paint_stroke(paint*p,int x0,int y0,int x1,int y1){
 int dx=x1>x0?x1-x0:x0-x1,dy=y1>y0?y1-y0:y0-y1;
 int steps=dx>dy?dx:dy; if(!steps)steps=1;
 for(int i=0;i<=steps;i++)
  paint_dot(p,x0+(x1-x0)*i/steps,y0+(y1-y0)*i/steps);}
void paint_fill(paint*p,int x,int y){
 if(x<0||y<0||x>=PAINT_W||y>=PAINT_H)return;
 gp_u32 target=p->canvas[y*PAINT_W+x], repl=cur(p);
 if(target==repl)return;
 /* iterative scanline stack, bounded by canvas size */
 static short stack[PAINT_W*PAINT_H][2]; int sp=0;
 stack[sp][0]=(short)x;stack[sp][1]=(short)y;sp++;
 while(sp){sp--;int cx=stack[sp][0],cy=stack[sp][1];
  if(cx<0||cy<0||cx>=PAINT_W||cy>=PAINT_H)continue;
  if(p->canvas[cy*PAINT_W+cx]!=target)continue;
  p->canvas[cy*PAINT_W+cx]=repl;
  if(sp<PAINT_W*PAINT_H-4){
   stack[sp][0]=(short)(cx+1);stack[sp][1]=(short)cy;sp++;
   stack[sp][0]=(short)(cx-1);stack[sp][1]=(short)cy;sp++;
   stack[sp][0]=(short)cx;stack[sp][1]=(short)(cy+1);sp++;
   stack[sp][0]=(short)cx;stack[sp][1]=(short)(cy-1);sp++;}}}
void paint_demo(paint*p){
 paint_init(p);
 p->color=6;p->brush=4;paint_stroke(p,0,10,95,10);      /* sky band */
 p->color=5;p->brush=3;paint_stroke(p,0,58,95,58);      /* grass */
 p->color=4;p->brush=2;paint_dot(p,82,12);              /* sun */
 p->brush=3;paint_dot(p,82,12);
 p->color=2;p->brush=1;                                  /* house roof */
 paint_stroke(p,28,34,44,20);paint_stroke(p,44,20,60,34);
 paint_stroke(p,28,34,60,34);
 p->color=3;paint_stroke(p,32,34,32,54);paint_stroke(p,56,34,56,54);
 paint_stroke(p,32,54,56,54);
 p->color=7;p->tool=1;paint_fill(p,44,44);p->tool=0;    /* walls blue */
 p->color=0;p->brush=1;paint_stroke(p,41,54,41,44);
 paint_stroke(p,47,54,47,44);paint_stroke(p,41,44,47,44); /* door */
 p->color=9;paint_dot(p,14,50);paint_dot(p,20,53);
 paint_dot(p,70,51);paint_dot(p,76,54);                  /* flowers */
 p->color=1;p->brush=2;paint_stroke(p,10,14,22,14);
 paint_stroke(p,14,11,26,11);                            /* cloud */
 p->color=8;p->brush=1;paint_stroke(p,4,62,91,62);
 p->color=7;p->brush=1;p->tool=0;}
void paint_draw(gp_fb*f,int x,int y,int w,int h,const paint*p){
 gp_rect(f,x,y,w,h,GP_RGB(24,20,38));
 gp_text(f,x+16,y+12,"PAINT",GP_RGB(216,180,254),3);
 const char*tool=p->tool==1?"TOOL FILL":p->tool==2?"TOOL ERASER":"TOOL BRUSH";
 gp_text(f,x+w-16-gp_text_w(tool,2),y+16,tool,GP_RGB(196,181,253),2);
 int cx=x+16,cy=y+44,cw=w-32,ch=h-44-64;
 int scale=cw/PAINT_W; if(ch/PAINT_H<scale)scale=ch/PAINT_H;
 if(scale<1)scale=1;
 int dw=PAINT_W*scale,dh=PAINT_H*scale; cx=x+(w-dw)/2;
 for(int j=0;j<PAINT_H;j++)for(int i=0;i<PAINT_W;i++)
  gp_rect(f,cx+i*scale,cy+j*scale,scale,scale,p->canvas[j*PAINT_W+i]);
 gp_frame(f,cx-1,cy-1,dw+2,dh+2,GP_RGB(139,92,246));
 int py=cy+dh+14,sw=44;
 for(int i=0;i<PAINT_COLORS;i++){
  int sx=x+16+i*(sw+8);
  gp_rect(f,sx,py,sw,36,paint_palette[i]);
  gp_frame(f,sx,py,sw,36,i==p->color?GP_RGB(255,255,255):GP_RGB(80,70,110));
  if(i==p->color)gp_frame(f,sx-2,py-2,sw+4,40,GP_RGB(255,255,255));}
 int bx=x+16+PAINT_COLORS*(sw+8)+12;
 gp_text(f,bx,py+2,"BRUSH",GP_RGB(196,181,253),2);
 gp_circle(f,bx+24,py+26,3+p->brush*3,paint_palette[p->color]);}
