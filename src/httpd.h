/* AIOS in-OS HTTP server module — freestanding, no libc, no heap.
 * Core (parser+router) is pure: request bytes + snapshot -> response bytes.
 * Transport is a 5-function TCP abstraction the kernel net.c must provide
 * (exact additions specified in README.md; net.c is NOT edited by this pack).
 * Host test harness implements the same tcp_* with a mock and drives the
 * identical httpd_poll() path. */
#ifndef AIOS_HTTPD_H
#define AIOS_HTTPD_H
typedef unsigned char hu8;
typedef unsigned short hu16;
typedef unsigned int hu32;
typedef unsigned long hu64;

/* ---- TCP transport abstraction (implemented by net.c in-OS, mock on host) ----
 * All non-blocking. The caller drives net_poll() between httpd_poll() calls. */
typedef struct tcp_conn tcp_conn;                 /* opaque, owned by net.c */
int  tcp_listen(hu16 port);                       /* 0 ok, <0 error. One listener. */
int  tcp_accept(tcp_conn **out, hu32 *peer_ip);   /* 1 accepted, 0 none yet, <0 error */
int  tcp_recv(tcp_conn *c, hu8 *buf, int cap);    /* >0 bytes, 0 would-block, <0 closed/err */
int  tcp_send(tcp_conn *c, const hu8 *buf, int len); /* >=0 bytes taken (may be partial), <0 err */
void tcp_close(tcp_conn *c);                      /* send FIN, release conn */

/* ---- State snapshot the routes render (filled by glue in-OS, mock on host) ---- */
typedef struct {
  hu32 seq; hu64 tsc; char actor[16]; char op[64]; hu8 hash[32];
} httpd_entry;                                    /* mirrors k.h struct entry */
typedef struct {
  hu64 session_id, ticks, heap_used, frames_used;
  int ledger_n, net_ok, net_enabled;
  hu32 my_ip;                                     /* kernel byte order: print_ip order */
  /* Fetch entry i (0 = oldest). Return 1 ok, 0 out of range. May be NULL. */
  int (*get_entry)(void *ctx, int i, httpd_entry *out);
  void *entry_ctx;
} httpd_snapshot;

/* Pure request handler. Writes a complete HTTP/1.1 response (Connection: close)
 * into out[cap]; returns response length, or -1 if cap too small.
 * Routes: GET / (HTML), GET /status, GET /health, GET /ledger (JSON).
 * HEAD supported (headers only). Other methods 405, unknown path 404,
 * malformed request line 400. Query string is ignored. /ledger shows the
 * most recent HTTPD_LEDGER_SHOW entries. */
#define HTTPD_LEDGER_SHOW 32
int httpd_handle_request(const char *req, int reqlen,
                         const httpd_snapshot *snap, char *out, int cap);

/* ---- Polling server: one connection at a time, caller-owned state ---- */
#define HTTPD_REQ_CAP 2048
#define HTTPD_RESP_CAP 8192
typedef struct {
  tcp_conn *conn;
  char req[HTTPD_REQ_CAP]; int reqlen;
  char resp[HTTPD_RESP_CAP]; int resplen, respsent;
  int state;              /* 0 idle/listening, 1 reading, 2 writing */
  hu64 deadline_ticks;    /* set by caller via httpd_poll now_ticks */
  unsigned requests_served;
} httpd_server;
void httpd_server_init(httpd_server *s);
/* Call after tcp_listen(). now_ticks: kernel ticks (any monotonic unit);
 * a connection idle past HTTPD_TIMEOUT_TICKS in that unit is dropped.
 * snap is sampled fresh for each completed request.
 * Returns 1 if it did work (accept/recv/send/close), 0 if idle. */
#define HTTPD_TIMEOUT_TICKS 500
int httpd_poll(httpd_server *s, const httpd_snapshot *snap, hu64 now_ticks);
#endif
