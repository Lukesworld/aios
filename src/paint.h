/* Paint: freestanding canvas + brush/palette/fill. Canvas lives in the
   struct (96x64 u32 = 24 KiB); caller allocates it (static in kernel). */
#ifndef GP_PAINT_H
#define GP_PAINT_H
#include "fb.h"
#define PAINT_W 96
#define PAINT_H 64
#define PAINT_COLORS 10
typedef struct {
 gp_u32 canvas[PAINT_W*PAINT_H];
 int color;      /* palette index */
 int brush;      /* radius 0..4 */
 int tool;       /* 0 brush, 1 fill, 2 eraser */
} paint;
extern const gp_u32 paint_palette[PAINT_COLORS];
void paint_init(paint*p);
void paint_clear(paint*p,gp_u32 c);
void paint_dot(paint*p,int x,int y);
void paint_stroke(paint*p,int x0,int y0,int x1,int y1);
void paint_fill(paint*p,int x,int y); /* flood fill with current color */
gp_u32 paint_pixel(const paint*p,int x,int y);
void paint_draw(gp_fb*f,int x,int y,int w,int h,const paint*p);
void paint_demo(paint*p); /* deterministic demo picture for screenshot */
#endif
