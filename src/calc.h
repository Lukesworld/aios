/* Calculator: fixed-point (1e6) expression parser, freestanding.
   No FPU/SSE assumption, so it runs in the current kernel as-is.
   Grammar: expr=term{(+|-)term}; term=factor{(*|/|%)factor};
   factor=unary[^factor]; unary=[-+]unary|primary;
   primary=number|'('expr')'|pi|e|sqrt/abs/min/max '(' args ')'.
   Values are gp_i64 scaled by CALC_SCALE; range about +/-9.2e12. */
#ifndef GP_CALC_H
#define GP_CALC_H
#include "fb.h"
#define CALC_SCALE 1000000LL
enum { CALC_OK=0, CALC_ERR_SYNTAX=1, CALC_ERR_DIV0=2,
       CALC_ERR_RANGE=3, CALC_ERR_DOMAIN=4 };
int  calc_eval(const char*expr,gp_i64*out_scaled);
void calc_format(char*out,int cap,gp_i64 scaled); /* trims trailing zeros */
typedef struct { char expr[64]; char result[32]; int err, just_evaled; } calc_ui;
void calc_ui_init(calc_ui*u);
void calc_ui_key(calc_ui*u,char key); /* digit . + - * / ( ) = C, 8=backspace */
void calc_draw(gp_fb*f,int x,int y,int w,int h,const calc_ui*u);
#endif
