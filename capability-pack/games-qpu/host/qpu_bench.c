/* QPU-20 benchmark: full Grover run+argmax at 12/16/20 qubits.
   "Shot" = one complete Grover run (init+iters) ending in a state
   ready to measure. Also reports per-iteration cost and memory. */
#define _POSIX_C_SOURCE 199309L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "../src/qpu20.h"
static double now_s(void){struct timespec ts;
 clock_gettime(CLOCK_MONOTONIC,&ts);
 return ts.tv_sec+ts.tv_nsec/1e9;}
int main(void){
 printf("%-8s %-10s %-8s %-12s %-14s %-14s %-10s\n",
  "qubits","N","iters","memory","sec/run","shots/sec","p(marked)");
 double prev_sec=0;
 for(int qi=0;qi<3;qi++){
  int nq=(int[]){12,16,20}[qi];
  gp_u64 bytes=qpu_buffer_bytes(nq);
  qpu_amp*buf=malloc((size_t)bytes);
  if(!buf){printf("%d qubits: malloc %llu failed\n",nq,
   (unsigned long long)bytes);return 1;}
  qpu q; qpu_init(&q,buf,nq);
  gp_u64 marked=q.n/2+0xA5A%(q.n/2);
  int iters=qpu_grover_iters(q.n);
  int reps=nq==12?200:(nq==16?20:1);
  double t0=now_s();
  for(int r=0;r<reps;r++){qpu_init(&q,buf,nq);qpu_grover(&q,marked,-1);}
  double dt=(now_s()-t0)/reps;
  double p=qpu_prob(&q,marked);
  gp_u64 am=qpu_argmax(&q);
  char mem[32];
  if(bytes>=1024*1024)snprintf(mem,sizeof mem,"%.1f MiB",bytes/1048576.0);
  else snprintf(mem,sizeof mem,"%.0f KiB",bytes/1024.0);
  printf("%-8d %-10llu %-8d %-12s %-14.6f %-14.2f %-10.6f argmax_ok=%d\n",
   nq,(unsigned long long)q.n,iters,mem,dt,1.0/dt,p,am==marked);
  if(prev_sec>0)printf("         cost vs previous size: %.1fx time, "
   "16x memory (4 more qubits)\n",dt/prev_sec);
  prev_sec=dt;
  if(p<=0.90||am!=marked){printf("FAIL grover %dq\n",nq);free(buf);return 1;}
  free(buf);}
 /* measurement sampling rate at 12q (cumulative scan per shot) */
 qpu_amp*buf=malloc((size_t)qpu_buffer_bytes(12));
 qpu q;qpu_init(&q,buf,12);qpu_grover(&q,0xA5A,-1);
 gp_u32 seed=999;int hits=0,shots=20000;
 double t0=now_s();
 for(int i=0;i<shots;i++)if(qpu_measure(&q,&seed)==0xA5A)hits++;
 double dt=now_s()-t0;
 printf("measure sampling 12q: %d shots in %.3fs = %.0f shots/sec, "
        "hits %d/%d\n",shots,dt,shots/dt,hits,shots);
 free(buf);
 return 0;}
