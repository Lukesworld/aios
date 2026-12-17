#include "snake.h"
static int on_snake(const snake*s,int x,int y,int skip_tail){
 int n=s->len-(skip_tail?1:0);
 for(int i=0;i<n;i++)if(s->x[i]==x&&s->y[i]==y)return 1; return 0;}
void snake_place_food(snake*s){
 if(s->len>=SNAKE_MAX){s->food_x=-1;s->food_y=-1;return;}
 for(int t=0;t<10000;t++){
  int x=(int)(gp_rng(&s->rng)%SNAKE_W), y=(int)(gp_rng(&s->rng)%SNAKE_H);
  if(!on_snake(s,x,y,0)){s->food_x=x;s->food_y=y;return;}}
 for(int y=0;y<SNAKE_H;y++)for(int x=0;x<SNAKE_W;x++)
  if(!on_snake(s,x,y,0)){s->food_x=x;s->food_y=y;return;}}
void snake_init(snake*s,gp_u32 seed){
 s->rng=seed?seed:1; s->len=3; s->score=0; s->alive=1; s->ticks=0;
 s->dir_x=1;s->dir_y=0;s->pend_x=1;s->pend_y=0;
 for(int i=0;i<3;i++){s->x[i]=(gp_u8)(SNAKE_W/2-i);s->y[i]=SNAKE_H/2;}
 snake_place_food(s);}
void snake_set_dir(snake*s,int dx,int dy){
 if(dx==-s->dir_x&&dy==-s->dir_y)return; /* no reverse */
 if(dx==0&&dy==0)return; s->pend_x=dx;s->pend_y=dy;}
int snake_step(snake*s){
 if(!s->alive)return SNAKE_DEAD;
 s->dir_x=s->pend_x;s->dir_y=s->pend_y;s->ticks++;
 int nx=s->x[0]+s->dir_x, ny=s->y[0]+s->dir_y;
 int eating=(nx==s->food_x&&ny==s->food_y);
 if(nx<0||ny<0||nx>=SNAKE_W||ny>=SNAKE_H){s->alive=0;return SNAKE_DEAD;}
 if(on_snake(s,nx,ny,!eating)){s->alive=0;return SNAKE_DEAD;}
 int newlen=eating?s->len+1:s->len;
 for(int i=newlen-1;i>0;i--){s->x[i]=s->x[i-1];s->y[i]=s->y[i-1];}
 s->x[0]=(gp_u8)nx;s->y[0]=(gp_u8)ny;s->len=newlen;
 if(eating){s->score+=10;
  if(s->len>=SNAKE_MAX){s->alive=0;return SNAKE_WON;}
  snake_place_food(s);return SNAKE_ATE;}
 return SNAKE_OK;}
void snake_draw(gp_fb*f,int x,int y,int w,int h,const snake*s){
 gp_rect(f,x,y,w,h,GP_RGB(8,18,14));
 char buf[40]; const char*pre="SNAKE  SCORE ";
 int o=0; while(pre[o]){buf[o]=pre[o];o++;}
 char num[24]; gp_itoa(num,s->score);
 for(int i=0;num[i];i++)buf[o++]=num[i];
 const char*post=s->alive?"   ARROWS/WASD":"   GAME OVER";
 for(int i=0;post[i];i++)buf[o++]=post[i]; buf[o]=0;
 gp_text(f,x+16,y+12,buf,GP_RGB(167,243,208),3);
 int gx=x+16,gy=y+48,gw=w-32,gh=h-72;
 int cw=gw/SNAKE_W, ch=gh/SNAKE_H; if(cw>ch)cw=ch; else ch=cw;
 gw=cw*SNAKE_W; gh=ch*SNAKE_H; gx=x+(w-gw)/2;
 gp_rect(f,gx,gy,gw,gh,GP_RGB(13,34,24));
 for(int i=0;i<=SNAKE_W;i++)gp_rect(f,gx+i*cw,gy,1,gh,GP_RGB(20,52,38));
 for(int i=0;i<=SNAKE_H;i++)gp_rect(f,gx,gy+i*ch,gw,1,GP_RGB(20,52,38));
 if(s->food_x>=0)gp_circle(f,gx+s->food_x*cw+cw/2,gy+s->food_y*ch+ch/2,
                            cw/3>2?cw/3:2,GP_RGB(248,113,113));
 for(int i=s->len-1;i>=0;i--){
  gp_u32 c=i==0?GP_RGB(74,222,128):(i%2?GP_RGB(34,197,94):GP_RGB(22,163,74));
  gp_rect(f,gx+s->x[i]*cw+2,gy+s->y[i]*ch+2,cw-4,ch-4,c);}
 if(s->len>0){ /* eyes on head */
  int hx=gx+s->x[0]*cw+cw/2, hy=gy+s->y[0]*ch+ch/2;
  gp_rect(f,hx-5,hy-3,3,3,GP_RGB(6,30,16));
  gp_rect(f,hx+3,hy-3,3,3,GP_RGB(6,30,16));}
 gp_frame(f,gx-1,gy-1,gw+2,gh+2,GP_RGB(52,211,153));}
