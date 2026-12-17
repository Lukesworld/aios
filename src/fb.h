/* Freestanding framebuffer drawing: no libc, no allocation.
   Host harness and AIOS gui.c both supply a u32 pixel buffer (0x00RRGGBB). */
#ifndef GP_FB_H
#define GP_FB_H
typedef unsigned char gp_u8; typedef unsigned short gp_u16;
typedef unsigned int gp_u32; typedef unsigned long gp_u64;
typedef long gp_i64; typedef int gp_i32;
#define GP_RGB(r,g,b) (((gp_u32)(r)<<16)|((gp_u32)(g)<<8)|(gp_u32)(b))
typedef struct { gp_u32 *px; int w, h, stride; } gp_fb; /* stride in pixels */
void gp_px(gp_fb*f,int x,int y,gp_u32 c);
gp_u32 gp_getpx(gp_fb*f,int x,int y);
void gp_rect(gp_fb*f,int x,int y,int w,int h,gp_u32 c);
void gp_frame(gp_fb*f,int x,int y,int w,int h,gp_u32 c);
void gp_circle(gp_fb*f,int cx,int cy,int r,gp_u32 c);
void gp_line(gp_fb*f,int x0,int y0,int x1,int y1,gp_u32 c,int thick);
/* 3x5 micro-font, uppercase-folded; scale>=1. Returns pixel width drawn. */
int gp_text(gp_fb*f,int x,int y,const char*s,gp_u32 c,int scale);
int gp_text_w(const char*s,int scale);
void gp_itoa(char*out,gp_i64 v);            /* out >= 24 bytes */
void gp_u32hex(char*out,gp_u32 v,int digits);
gp_u32 gp_rng(gp_u32*state);                /* xorshift32, state!=0 */
#endif
