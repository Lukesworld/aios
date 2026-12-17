/* Snake: freestanding logic + draw. Deterministic per seed. */
#ifndef GP_SNAKE_H
#define GP_SNAKE_H
#include "fb.h"
#define SNAKE_W 24
#define SNAKE_H 18
#define SNAKE_MAX (SNAKE_W*SNAKE_H)
enum { SNAKE_OK=0, SNAKE_ATE=1, SNAKE_DEAD=2, SNAKE_WON=3 };
typedef struct {
 gp_u8 x[SNAKE_MAX], y[SNAKE_MAX];
 int len, dir_x, dir_y, pend_x, pend_y;
 int food_x, food_y, score, alive, ticks;
 gp_u32 rng;
} snake;
void snake_init(snake*s,gp_u32 seed);
void snake_set_dir(snake*s,int dx,int dy); /* 180-degree turn rejected */
int  snake_step(snake*s);                  /* returns SNAKE_* event */
void snake_place_food(snake*s);
void snake_draw(gp_fb*f,int x,int y,int w,int h,const snake*s);
#endif
