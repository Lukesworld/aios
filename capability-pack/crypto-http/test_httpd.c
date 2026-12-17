/* Host harness: mock tcp_* + mock ledger, drives the real httpd_poll()
 * with curl-equivalent requests (chunked recv, partial send). Exit 0 = pass. */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "httpd.h"

/* ---- mock TCP ---- */
struct tcp_conn { int dummy; };
static struct tcp_conn mock_conn;
static const char *mock_req; static int mock_req_len, mock_req_pos;
static char mock_resp[HTTPD_RESP_CAP]; static int mock_resp_len;
static int mock_pending, mock_closed, mock_listen_port;
int tcp_listen(hu16 port){mock_listen_port=port;return 0;}
int tcp_accept(tcp_conn**out,hu32*peer){
  if(!mock_pending)return 0;
  mock_pending=0;*out=&mock_conn;*peer=0x0100007f;return 1;
}
int tcp_recv(tcp_conn*c,hu8*buf,int cap){
  (void)c;
  if(mock_req_pos>=mock_req_len)return -1;
  int n=mock_req_len-mock_req_pos;
  if(n>7)n=7;                 /* force chunked reassembly */
  if(n>cap)n=cap;
  memcpy(buf,mock_req+mock_req_pos,n);mock_req_pos+=n;return n;
}
int tcp_send(tcp_conn*c,const hu8*buf,int len){
  (void)c;
  if(len>13)len=13;           /* force partial-send loop */
  memcpy(mock_resp+mock_resp_len,buf,len);mock_resp_len+=len;return len;
}
void tcp_close(tcp_conn*c){(void)c;mock_closed=1;}

/* ---- mock ledger/snapshot ---- */
static httpd_entry entries[40];
static int get_entry(void*ctx,int i,httpd_entry*out){
  (void)ctx; if(i<0||i>=40)return 0; *out=entries[i]; return 1;
}
static httpd_snapshot snap;
static int fails=0,total=0;
static void expect(const char*name,const char*req,const char*substr){
  total++;
  httpd_server srv; httpd_server_init(&srv);
  mock_req=req;mock_req_len=(int)strlen(req);mock_req_pos=0;
  mock_resp_len=0;mock_pending=1;mock_closed=0;
  hu64 now=1000;
  for(int step=0;step<10000&&!mock_closed;step++)
    httpd_poll(&srv,&snap,now++);
  mock_resp[mock_resp_len]=0;
  /* verify Content-Length matches body */
  int cl=-1; const char*clp=strstr(mock_resp,"Content-Length: ");
  if(clp)cl=atoi(clp+16);
  const char*body=strstr(mock_resp,"\r\n\r\n");
  int bodylen=body?(int)strlen(body+4):-1;
  int is_head=strncmp(req,"HEAD",4)==0;
  int cl_ok=is_head?(cl>0&&bodylen==0):(cl==bodylen);
  if(mock_closed&&strstr(mock_resp,substr)&&cl_ok&&srv.requests_served==1)
    printf("PASS %s (%d bytes)\n",name,mock_resp_len);
  else{fails++;printf("FAIL %s closed=%d served=%u cl=%d bodylen=%d\n---\n%s\n---\n",
    name,mock_closed,srv.requests_served,cl,bodylen,mock_resp);}
}
int main(void){
  for(int i=0;i<40;i++){
    memset(&entries[i],0,sizeof entries[i]);
    entries[i].seq=(hu32)i; entries[i].tsc=1000+i;
    strcpy(entries[i].actor,i%2?"ai":"kernel");
    snprintf(entries[i].op,sizeof entries[i].op,"op-%d \"quoted\" <tag>",i);
    for(int j=0;j<32;j++)entries[i].hash[j]=(hu8)(i+j);
  }
  memset(&snap,0,sizeof snap);
  snap.session_id=424242;snap.ticks=98765;snap.heap_used=123456;
  snap.frames_used=77;snap.ledger_n=40;snap.net_ok=1;snap.net_enabled=1;
  snap.my_ip=0x0f02000a; /* print_ip order => 10.0.2.15 */
  snap.get_entry=get_entry;
  if(tcp_listen(8080)!=0||mock_listen_port!=8080){printf("FAIL listen\n");return 1;}

  expect("GET / html","GET / HTTP/1.1\r\nHost: x\r\n\r\n","<h1>AIOS</h1>");
  expect("GET / shows session","GET / HTTP/1.0\r\n\r\n","session 424242");
  expect("GET /status json","GET /status HTTP/1.1\r\nHost: x\r\n\r\n",
         "\"ip\":\"10.0.2.15\"");
  expect("GET /status ledger_n","GET /status?x=1 HTTP/1.1\r\n\r\n","\"ledger_n\":40");
  expect("GET /health","GET /health HTTP/1.1\r\n\r\n","{\"ok\":true");
  expect("GET /ledger count/shown","GET /ledger HTTP/1.1\r\n\r\n",
         "\"count\":40,\"shown\":32");
  expect("GET /ledger most recent","GET /ledger HTTP/1.1\r\n\r\n","op-39");
  expect("GET /ledger json escaping","GET /ledger HTTP/1.1\r\n\r\n",
         "op-39 \\\"quoted\\\" <tag>");
  expect("GET /nope 404","GET /nope HTTP/1.1\r\n\r\n","404 Not Found");
  expect("POST / 405","POST / HTTP/1.1\r\nContent-Length: 0\r\n\r\n",
         "405 Method Not Allowed");
  expect("garbage 400","GARBAGE\r\n\r\n","400 Bad Request");
  expect("HEAD /status headers only","HEAD /status HTTP/1.1\r\n\r\n","200 OK");
  expect("LF-only request","GET /health HTTP/1.1\n\n","{\"ok\":true");
  /* idle poll does nothing, timeout drops a stalled connection */
  total++;
  {httpd_server srv;httpd_server_init(&srv);mock_pending=0;
   int idle=httpd_poll(&srv,&snap,1000);
   mock_req="GET /hea";mock_req_len=8;mock_req_pos=0;mock_pending=1;mock_closed=0;
   httpd_poll(&srv,&snap,1000);            /* accept */
   httpd_poll(&srv,&snap,1001);            /* partial recv */
   int dropped=httpd_poll(&srv,&snap,1001+HTTPD_TIMEOUT_TICKS+10);
   if(idle==0&&dropped==1&&mock_closed)printf("PASS idle+timeout\n");
   else{fails++;printf("FAIL idle+timeout idle=%d dropped=%d closed=%d\n",
     idle,dropped,mock_closed);}}
  printf("httpd: %d/%d passed\n",total-fails,total);
  return fails?1:0;
}
