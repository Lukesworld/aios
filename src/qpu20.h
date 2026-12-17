/* QPU-20: statevector simulator, up to 20 qubits (1,048,576 amplitudes).
   Freestanding: caller supplies the amplitude buffer, no libc, no malloc.
   In-kernel use needs a static/heap buffer: 16 bytes/amplitude, so
   12q=64KiB, 16q=1MiB, 20q=16MiB (kernel heap is 16MiB total today,
   so 20q in-OS needs a dedicated static region - see README).
   Honest scope: classical simulation of Grover; no quantum hardware,
   no mining advantage. Cost doubles per added qubit. */
#ifndef GP_QPU20_H
#define GP_QPU20_H
#include "fb.h"
#define QPU_MAX_QUBITS 20
typedef struct { double re, im; } qpu_amp;
typedef struct {
 qpu_amp *amp;          /* caller buffer, 1<<nqubits entries */
 int nqubits;
 gp_u64 n;              /* 1<<nqubits */
 double sum_re, sum_im; /* tracked for O(1)-pass diffusion */
} qpu;
gp_u64 qpu_buffer_bytes(int nqubits);
int  qpu_init(qpu*q,qpu_amp*buf,int nqubits); /* |0...0>, 0 ok, -1 bad */
void qpu_h_all(qpu*q);                        /* uniform superposition */
void qpu_h(qpu*q,int qubit);
void qpu_x(qpu*q,int qubit);
void qpu_oracle(qpu*q,gp_u64 marked);         /* phase-flip marked state */
void qpu_diffusion(qpu*q);                    /* inversion about mean */
int  qpu_grover_iters(gp_u64 n);              /* round(pi/4*sqrt(n)) */
void qpu_grover(qpu*q,gp_u64 marked,int iters);/* iters<0 = optimal */
double qpu_prob(const qpu*q,gp_u64 state);
gp_u64 qpu_measure(qpu*q,gp_u32*seed);        /* sample by |amp|^2 */
gp_u64 qpu_argmax(const qpu*q);
void qpu_draw(gp_fb*f,int x,int y,int w,int h,const qpu*q,gp_u64 marked,
              const char*title);
#endif
