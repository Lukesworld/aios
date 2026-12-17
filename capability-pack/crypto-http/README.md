# AIOS capability pack: crypto + in-OS HTTP server

Built 17 Dec 2026 in `capability-pack/crypto-http/` **without editing**
`src/*`, `ai-core*`, or `vcomputer`. Everything is freestanding C17: no libc,
no heap, no mutable globals in crypto/httpd core.

## Files

| file | what |
|---|---|
| `crypto.c/.h` | HMAC-SHA256, HKDF-SHA256, ChaCha20, Poly1305, ChaCha20-Poly1305 AEAD, constant-time compare, secure zero, incremental SHA-256 |
| `httpd.c/.h` | HTTP/1.1 parser+router (`/`, `/status`, `/health`, `/ledger`) + non-blocking polling server over a 5-function `tcp_*` abstraction |
| `httpd_os_glue.c` | in-OS only: snapshot from kernel state (ledger/session/net/ticks/heap) + blocking `httpd_serve_cmd(port)` for a shell `serve` command |
| `test_crypto.c` | host test, official vectors (below) |
| `test_httpd.c` | host harness: mock `tcp_*` (7-byte recv chunks, 13-byte partial sends) + mock 40-entry ledger, drives the real `httpd_poll()` |
| `run_tests.sh` | both suites + freestanding compile/`nm -u` audit |

Run: `./run_tests.sh` (exit 0 = all pass).

## Crypto design notes

- `k.h`'s `sha256()` is one-shot only, so HMAC/HKDF over arbitrary input
  would need a heap buffer. `crypto.c` therefore carries its own incremental
  SHA-256 core (~60 lines). Optional later cleanup: make `base.c`'s
  `sha256()` a wrapper over it and delete the duplicate. Not done here
  (src/ read-only for this pack).
- AEAD decrypt verifies the tag (constant-time) **before** producing any
  plaintext; on failure it returns -1 and writes nothing to the output.
- Poly1305 is 26-bit-limb (donna-32 style), no `__int128`, no libcalls:
  `nm -u crypto.o` under the kernel CFLAGS is **empty**.
- Caller obligations (documented in `crypto.h`): never reuse (key, nonce)
  for ChaCha/AEAD; Poly1305 key is one-time. There is no RNG in this pack —
  key/nonce generation needs a kernel entropy source (rdtsc alone is not one).

## HTTP design notes

- Pure core: `httpd_handle_request(req, len, snapshot, out, cap)` — same code
  runs in-OS and in the host harness. Snapshot carries session/ticks/heap/
  frames/ledger count/net state/IP plus a `get_entry(i)` callback mirroring
  `k.h`'s `struct entry`, so httpd never includes `k.h`.
- Routes: `GET /` HTML dashboard, `GET /status` JSON, `GET /health` JSON,
  `GET /ledger` JSON (most recent 32 entries, hash hex, JSON-escaped
  actor/op). `HEAD` = headers only. Unknown path 404, non-GET/HEAD 405,
  malformed request line 400. Query string ignored. `Connection: close`,
  correct `Content-Length`, `Cache-Control: no-store`, `nosniff`.
- Server: one connection at a time, caller-owned `httpd_server` (10,280 B
  BSS in glue: 2 KB request + 8 KB response buffer), idle timeout
  `HTTPD_TIMEOUT_TICKS` (500, in whatever unit the caller passes as
  `now_ticks` — kernel `ticks` in-OS).
- **No authentication.** Anyone who can reach the port can read the ledger.
  That is acceptable for QEMU user-net + hostfwd on localhost; do not expose
  beyond that without adding auth (HMAC token via this pack's crypto is the
  obvious next step).

## Integration into the v2 ISO

1. Copy into `src/`: `crypto.c crypto.h httpd.c httpd.h httpd_os_glue.c`.
2. `build-v2.sh`: add to the compile loop list
   `for f in kernel base gui net disk ai media crypto httpd httpd_os_glue; do`
   and add `build/v2/crypto.o build/v2/httpd.o build/v2/httpd_os_glue.o`
   to the `ld` line. (Text sizes: crypto 8,350 B, httpd 9,317 B, glue
   880 B + 10,280 B BSS — check the 540,000 B kernel cap still holds.)
3. `k.h`: add `int httpd_serve_cmd(int port);`
4. `kernel.c` `shell_cmd()`: add
   ```c
   else if(seq(cmd,"serve"))httpd_serve_cmd(8080);
   else if(starts(cmd,"serve "))httpd_serve_cmd(atoi_k(cmd+6));
   ```
   and a `help` line. In-OS usage: bring net up (existing dhcp path), then
   `serve` / `serve 80`; `q` on serial or keyboard stops it.
5. `net.c`: add the TCP **server** side specified next (the only real work
   left; everything above it is tested).

### Exact net.c additions needed (not done here — src/ read-only)

Current `net.c` has one static client conn (`tcp` struct, `tcp_send_seg`,
`handle_tcp` gated on `src==tcp.rip && dport==tcp.lport`). Add:

```c
/* in httpd.h terms: tcp_conn is opaque to httpd; define it in net.c */
struct tcp_conn { int state; /*0 idle 1 syn-rcvd 2 estab 3 fin*/ u32 rip;
  u16 rport, lport; u32 seq, ack; u8 rx[2048]; int rxlen, rxpos, fin; };
static struct tcp_conn srv; static u16 listen_port; static int listen_on;
```
- Refactor `tcp_send_seg(flags,data,len)` to take a conn pointer
  (`tcp_send_seg2(struct tcp_conn*,...)`) reusing the existing header/
  checksum/pseudo-header code; keep the client path calling it with a
  client conn. Cap data per segment at 1200 B (existing `pkt[1600]`).
- `tcp_listen(port)`: if `!net_ok` return -1; set `listen_port/listen_on`,
  zero `srv`; return 0.
- `handle_tcp` dispatch: **before** the existing client gate, if
  `listen_on && dport==listen_port`, handle as server:
  - `srv.state==0 && (flags&0x02) && !(flags&0x10)` (SYN): record
    `rip/rport`, `ack=seq+1`, `seq=(u32)rdtsc()`, send SYN-ACK `0x12`,
    `state=1`.
  - `state==1 && (flags&0x10)` (final ACK): `seq++`, `state=2`.
  - `state>=2` data: if `seq==ack`, append to `srv.rx` (drop beyond
    2048 B), `ack+=dlen`; always send ACK `0x10`. (Same in-order-only
    policy as the existing client path — fine for LAN/QEMU, no reorder
    handling, no retransmission anywhere: document, don't pretend.)
  - FIN `0x01`: `ack=seq+dlen+1`, `fin=1`, send ACK.
  - RST `0x04`: `state=0`.
- `tcp_accept(out,peer)`: if `srv.state==2` and not yet handed out,
  `*out=&srv; *peer=srv.rip;` mark handed-out, return 1; else return 0.
  (One conn at a time: a second SYN while busy is ignored — peer retries.)
- `tcp_recv(c,buf,cap)`: copy from `c->rx[c->rxpos..rxlen]`, compact;
  return bytes, 0 if empty and not fin, -1 if fin and drained.
- `tcp_send(c,buf,len)`: send one segment of `min(len,1200)` with flags
  `0x18`, `c->seq+=n`, return n (httpd loops on partial sends).
- `tcp_close(c)`: send FIN|ACK `0x11`, `c->seq++`, `c->state=0`,
  clear handed-out. No TIME_WAIT (single-conn server; peer's final ACK
  then hits `state==0` and is ignored — acceptable, note it).
- Client ephemeral ports start at 40000, so listen on 80/8080 never
  collides with the outbound client conn.

### Reaching it from the host (QEMU user net)

Current run line uses `-netdev user,id=n0` with no forwarding, so nothing
outside can connect. Add hostfwd, e.g.
`-netdev user,id=n0,hostfwd=tcp::8080-:8080`, boot, run dhcp + `serve`,
then `curl http://127.0.0.1:8080/status` on the host.

## Verification labels

PROVEN (host, receipts in the build report):
- Crypto vs official vectors: SHA-256 FIPS 180-4 "abc" (+incremental),
  HMAC RFC 4231 cases 1/2/6, HKDF RFC 5869 case 1 (+oversize reject),
  Poly1305 RFC 8439 §2.5.2, ChaCha20 RFC 8439 §2.4.2 first block,
  AEAD RFC 8439 §2.8.2 ciphertext prefix + full tag (tag covers every
  ciphertext byte + AAD), decrypt/tamper/empty roundtrips, ct_eq, zero.
- HTTP parser/router/poll loop via mock TCP: all 4 routes, query strings,
  404/405/400, HEAD, LF-only, JSON escaping, ledger truncation to 32,
  Content-Length correctness, chunked recv, partial send, idle timeout.
- Freestanding compile of crypto/httpd/glue under exact kernel CFLAGS;
  `crypto.o` zero undefined symbols, `httpd.o` undefined = `tcp_*` only,
  glue undefined = existing `k.h` symbols + `tcp_listen` + httpd entry points.

UNVERIFIED:
- Anything in-OS: `tcp_*` server side does not exist in `net.c` yet
  (specified above), so no ISO was built and nothing ran under QEMU.
  First in-OS proof = integrate per above, `curl` the four routes via
  hostfwd, compare `/ledger` against the in-OS ledger window.
- Side-channel resistance beyond constant-time tag compare (ChaCha/Poly
  are naturally data-independent; SHA-256 compression likewise; no
  cache-timing audit done).
- Behaviour under packet loss/reordering (in-order-only, no retransmit —
  inherited from the existing client design).
