/* In-OS glue: snapshot from kernel state + 'serve' shell command body.
 * Compile ONLY in the kernel build (needs k.h); host tests do not use it.
 * Requires the tcp_* additions to net.c specified in README.md.
 * Integration: copy crypto.{c,h} httpd.{c,h} httpd_os_glue.c into src/,
 * add objects to build-v2.sh, declare httpd_serve_cmd in k.h, dispatch
 * "serve [port]" from the shell in kernel.c. See README.md. */
#include "k.h"
#include "httpd.h"

static int glue_get_entry(void*ctx,int i,httpd_entry*out){
  (void)ctx;
  if(i<0||i>=ledger_n)return 0;
  out->seq=ledger[i].seq;
  out->tsc=ledger[i].tsc;
  scopy(out->actor,ledger[i].actor,16);
  scopy(out->op,ledger[i].op,64);
  smemcpy(out->hash,ledger[i].hash,32);
  return 1;
}
static void glue_snapshot(httpd_snapshot*s){
  s->session_id=session_id;
  s->ticks=ticks;
  s->heap_used=heap_used;
  s->frames_used=frames_used;
  s->ledger_n=ledger_n;
  s->net_ok=net_ok;
  s->net_enabled=net_enabled;
  s->my_ip=my_ip;
  s->get_entry=glue_get_entry;
  s->entry_ctx=0;
}
/* Blocking serve loop for the shell 'serve' command. Exits on 'q' from
 * serial or keyboard. One connection at a time (httpd_poll design). */
static httpd_server server;
int httpd_serve_cmd(int port){
  if(!net_ok){print("serve: net not up (run net/dhcp first)\n");return 0;}
  if(tcp_listen((hu16)port)!=0){print("serve: tcp_listen failed\n");return 0;}
  httpd_server_init(&server);
  print("serve: http://");print_ip(my_ip);print(":");
  print_u64((u64)port);print("/  (q to stop)\n");
  ledger_add("httpd","serve start");
  for(;;){
    net_poll();
    httpd_snapshot snap; glue_snapshot(&snap);
    httpd_poll(&server,&snap,ticks);
    if(serial_ready()&&serial_getc()=='q')break;
    if(kbd_head!=kbd_tail){
      char c=kbd_buf[kbd_tail&127]; kbd_tail++;
      if(c=='q')break;
    }
    __asm__ volatile("hlt");
  }
  ledger_add("httpd","serve stop");
  print("serve: stopped, requests=");print_u64(server.requests_served);print("\n");
  return 1;
}
