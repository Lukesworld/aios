/* Music synth: freestanding tone sequencer.
   Renders 16-bit mono PCM into a caller buffer (host writes WAV;
   in-OS later: PC-speaker PIT divisor via synth_pit_divisor(), or
   AC97 DMA from the same PCM). Integer-only: parabolic sine approx. */
#ifndef GP_SYNTH_H
#define GP_SYNTH_H
#include "fb.h"
#define SYNTH_STEPS 16
enum { SYNTH_SQUARE=0, SYNTH_SINE=1, SYNTH_TRI=2 };
typedef struct { gp_i32 midi; /* 0=rest */ gp_u8 wave; gp_u8 len; } synth_note;
typedef struct {
 synth_note steps[SYNTH_STEPS];
 int bpm;        /* quarter notes per minute; one step = 8th note */
 int playing;    /* current step for UI highlight, -1 idle */
} synth;
extern const gp_u32 synth_freq_x100[25]; /* MIDI 60..84, Hz*100 */
gp_u32 synth_note_freq_x100(int midi);   /* 0 if out of 60..84 */
gp_u32 synth_pit_divisor(int midi);      /* 1193182/freq for PC speaker */
void synth_init_demo(synth*s);           /* deterministic demo tune */
int synth_render(const synth*s,gp_i32*pcm_out,int max_samples,int sample_rate);
int synth_tone(gp_i32*pcm_out,int n,int sample_rate,int midi,int wave);
/* 44-byte RIFF/WAVE header for 16-bit mono PCM; returns 44. */
int synth_wav_header(gp_u8 out[44],int sample_rate,int n_samples);
void synth_draw(gp_fb*f,int x,int y,int w,int h,const synth*s);
#endif
