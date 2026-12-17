/* Freestanding HTTP parser/router + polling server. See httpd.h. */
#include "httpd.h"

/* ---- bounded output builder ---- */
typedef struct { char *buf; int cap, len, overflow; } ob;
static void ob_putc(ob*o,char c){
  if(o->len<o->cap)o->buf[o->len]=c; else o->overflow=1;
  o->len++;
}
static void ob_puts(ob*o,const char*s){while(*s)ob_putc(o,*s++);}
static void ob_u64(ob*o,hu64 v){
  char b[20];int i=0;
  if(!v){ob_putc(o,'0');return;}
  while(v){b[i++]=(char)('0'+v%10);v/=10;}
  while(i)ob_putc(o,b[--i]);
}
static void ob_ip(ob*o,hu32 ip){ /* kernel print_ip byte order */
  for(int i=0;i<4;i++){ob_u64(o,(ip>>(i*8))&255);if(i<3)ob_putc(o,'.');}
}
static void ob_hex(ob*o,const hu8*p,int n){
  const char*h="0123456789abcdef";
  for(int i=0;i<n;i++){ob_putc(o,h[p[i]>>4]);ob_putc(o,h[p[i]&15]);}
}
static void ob_json_str(ob*o,const char*s,int max){
  ob_putc(o,'"');
  for(int i=0;i<max&&s[i];i++){
    unsigned char c=(unsigned char)s[i];
    if(c=='"'||c=='\\'){ob_putc(o,'\\');ob_putc(o,(char)c);}
    else if(c<0x20){ob_puts(o,"\\u00");ob_hex(o,&c,1);}
    else ob_putc(o,(char)c);
  }
  ob_putc(o,'"');
}
static void ob_html_str(ob*o,const char*s,int max){
  for(int i=0;i<max&&s[i];i++){
    char c=s[i];
    if(c=='&')ob_puts(o,"&amp;");
    else if(c=='<')ob_puts(o,"&lt;");
    else if(c=='>')ob_puts(o,"&gt;");
    else if(c=='"')ob_puts(o,"&quot;");
    else ob_putc(o,c);
  }
}
static int slen_(const char*s){int n=0;while(s[n])n++;return n;}
static int seqn(const char*a,const char*b,int n){
  for(int i=0;i<n;i++)if(a[i]!=b[i])return 0;
  return 1;
}

/* Body is built first at out+hdr_reserve, then header written in front and
 * body shifted down. Simpler: build body into resp tail via offset trick in
 * httpd_handle_request below using a fixed 256-byte header reserve. */
#define HDR_RESERVE 256
static int finish(char*out,int cap,int bodylen,const char*status,
                  const char*ctype,int head_only){
  ob h={out,cap,0,0};
  ob_puts(&h,"HTTP/1.1 ");ob_puts(&h,status);ob_puts(&h,"\r\n");
  ob_puts(&h,"Content-Type: ");ob_puts(&h,ctype);ob_puts(&h,"\r\n");
  ob_puts(&h,"Content-Length: ");ob_u64(&h,(hu64)bodylen);ob_puts(&h,"\r\n");
  ob_puts(&h,"Connection: close\r\nCache-Control: no-store\r\n");
  ob_puts(&h,"X-Content-Type-Options: nosniff\r\nServer: AIOS-httpd\r\n\r\n");
  if(h.overflow||h.len>HDR_RESERVE)return -1;
  if(head_only)return h.len;
  if(h.len+bodylen>cap)return -1;
  for(int i=0;i<bodylen;i++)out[h.len+i]=out[HDR_RESERVE+i];
  return h.len+bodylen;
}

int httpd_handle_request(const char*req,int reqlen,
                         const httpd_snapshot*snap,char*out,int cap){
  if(cap<HDR_RESERVE+64)return -1;
  ob b={out+HDR_RESERVE,cap-HDR_RESERVE,0,0};
  /* --- parse request line: METHOD SP PATH SP HTTP/x.y --- */
  int i=0;
  while(i<reqlen&&req[i]!=' '&&req[i]!='\r'&&req[i]!='\n')i++;
  int mlen=i;
  if(mlen==0||i>=reqlen||req[i]!=' '){
    ob_puts(&b,"{\"error\":\"bad request\"}");
    return finish(out,cap,b.len,"400 Bad Request","application/json",0);
  }
  int is_get=(mlen==3&&seqn(req,"GET",3));
  int is_head=(mlen==4&&seqn(req,"HEAD",4));
  int pstart=i+1; i=pstart;
  while(i<reqlen&&req[i]!=' '&&req[i]!='\r'&&req[i]!='\n')i++;
  int plen=i-pstart;
  /* strip query */
  int pathlen=plen;
  for(int j=0;j<plen;j++)if(req[pstart+j]=='?'){pathlen=j;break;}
  const char*path=req+pstart;
  if(plen==0||path[0]!='/'){
    ob_puts(&b,"{\"error\":\"bad request\"}");
    return finish(out,cap,b.len,"400 Bad Request","application/json",0);
  }
  if(!is_get&&!is_head){
    ob_puts(&b,"{\"error\":\"method not allowed\"}");
    return finish(out,cap,b.len,"405 Method Not Allowed","application/json",0);
  }
  const char*status="200 OK";
  const char*ctype="application/json";
  if(pathlen==1){ /* / */
    ctype="text/html; charset=utf-8";
    ob_puts(&b,"<!doctype html><html><head><meta charset=utf-8>"
      "<title>AIOS</title></head><body><h1>AIOS</h1><ul>"
      "<li>session ");ob_u64(&b,snap->session_id);
    ob_puts(&b,"</li><li>ledger entries ");ob_u64(&b,(hu64)snap->ledger_n);
    ob_puts(&b,"</li><li>net ");ob_puts(&b,snap->net_ok?"up":"down");
    ob_puts(&b," ");ob_ip(&b,snap->my_ip);
    ob_puts(&b,"</li><li>ticks ");ob_u64(&b,snap->ticks);
    ob_puts(&b,"</li></ul><p><a href=/status>status</a> "
      "<a href=/ledger>ledger</a> <a href=/health>health</a></p>");
    if(snap->get_entry&&snap->ledger_n>0){
      httpd_entry e;
      if(snap->get_entry(snap->entry_ctx,snap->ledger_n-1,&e)){
        ob_puts(&b,"<p>last: ");ob_html_str(&b,e.actor,16);
        ob_puts(&b," ");ob_html_str(&b,e.op,64);ob_puts(&b,"</p>");
      }
    }
    ob_puts(&b,"</body></html>");
  }else if(pathlen==7&&seqn(path,"/status",7)){
    ob_puts(&b,"{\"session_id\":");ob_u64(&b,snap->session_id);
    ob_puts(&b,",\"ticks\":");ob_u64(&b,snap->ticks);
    ob_puts(&b,",\"ledger_n\":");ob_u64(&b,(hu64)snap->ledger_n);
    ob_puts(&b,",\"net_ok\":");ob_puts(&b,snap->net_ok?"true":"false");
    ob_puts(&b,",\"net_enabled\":");ob_puts(&b,snap->net_enabled?"true":"false");
    ob_puts(&b,",\"ip\":\"");ob_ip(&b,snap->my_ip);
    ob_puts(&b,"\",\"heap_used\":");ob_u64(&b,snap->heap_used);
    ob_puts(&b,",\"frames_used\":");ob_u64(&b,snap->frames_used);
    ob_putc(&b,'}');
  }else if(pathlen==7&&seqn(path,"/health",7)){
    ob_puts(&b,"{\"ok\":true,\"session_id\":");ob_u64(&b,snap->session_id);
    ob_puts(&b,",\"ledger_n\":");ob_u64(&b,(hu64)snap->ledger_n);
    ob_puts(&b,",\"net_ok\":");ob_puts(&b,snap->net_ok?"true":"false");
    ob_putc(&b,'}');
  }else if(pathlen==7&&seqn(path,"/ledger",7)){
    int n=snap->ledger_n;
    int shown=n>HTTPD_LEDGER_SHOW?HTTPD_LEDGER_SHOW:n;
    int start=n-shown;
    ob_puts(&b,"{\"count\":");ob_u64(&b,(hu64)n);
    ob_puts(&b,",\"shown\":");ob_u64(&b,(hu64)shown);
    ob_puts(&b,",\"entries\":[");
    int first=1;
    for(int idx=start;idx<n;idx++){
      httpd_entry e; int ok=0;
      for(int k=0;k<(int)sizeof e;k++)((char*)&e)[k]=0;
      if(snap->get_entry)ok=snap->get_entry(snap->entry_ctx,idx,&e);
      if(!ok)continue;
      if(!first)ob_putc(&b,',');
      first=0;
      ob_puts(&b,"{\"seq\":");ob_u64(&b,e.seq);
      ob_puts(&b,",\"actor\":");ob_json_str(&b,e.actor,16);
      ob_puts(&b,",\"op\":");ob_json_str(&b,e.op,64);
      ob_puts(&b,",\"hash\":\"");ob_hex(&b,e.hash,32);
      ob_puts(&b,"\"}");
    }
    ob_puts(&b,"]}");
  }else{
    status="404 Not Found";
    ob_puts(&b,"{\"error\":\"not found\",\"path\":");
    /* path is not NUL-terminated; emit bounded */
    ob_putc(&b,'"');
    for(int j=0;j<pathlen&&j<128;j++){
      char c=path[j];
      if(c=='"'||c=='\\')ob_putc(&b,'\\');
      if((unsigned char)c>=0x20)ob_putc(&b,c);
    }
    ob_puts(&b,"\"}");
  }
  if(b.overflow){
    ob e={out+HDR_RESERVE,cap-HDR_RESERVE,0,0};
    ob_puts(&e,"{\"error\":\"response too large\"}");
    return finish(out,cap,e.len,"500 Internal Server Error","application/json",is_head);
  }
  (void)slen_;
  return finish(out,cap,b.len,status,ctype,is_head);
}

/* ---- polling server over tcp_* ---- */
void httpd_server_init(httpd_server*s){
  s->conn=0;s->reqlen=0;s->resplen=0;s->respsent=0;s->state=0;
  s->deadline_ticks=0;s->requests_served=0;
}
static int headers_complete(const char*req,int len){
  for(int i=0;i+3<len;i++)
    if(req[i]=='\r'&&req[i+1]=='\n'&&req[i+2]=='\r'&&req[i+3]=='\n')return 1;
  for(int i=0;i+1<len;i++)
    if(req[i]=='\n'&&req[i+1]=='\n')return 1;
  return 0;
}
static void drop(httpd_server*s){
  if(s->conn)tcp_close(s->conn);
  s->conn=0;s->state=0;s->reqlen=0;s->resplen=0;s->respsent=0;
}
int httpd_poll(httpd_server*s,const httpd_snapshot*snap,hu64 now_ticks){
  if(s->state==0){
    tcp_conn*c=0;hu32 peer=0;
    int r=tcp_accept(&c,&peer);
    if(r==1&&c){
      s->conn=c;s->reqlen=0;s->state=1;
      s->deadline_ticks=now_ticks+HTTPD_TIMEOUT_TICKS;
      return 1;
    }
    return 0;
  }
  if(now_ticks>s->deadline_ticks){drop(s);return 1;}
  if(s->state==1){
    int room=HTTPD_REQ_CAP-1-s->reqlen;
    if(room<=0){ /* oversized header block: answer 400 via parser path */
      s->resplen=httpd_handle_request("BAD",3,snap,s->resp,HTTPD_RESP_CAP);
      s->respsent=0;s->state=2;return 1;
    }
    int n=tcp_recv(s->conn,(hu8*)s->req+s->reqlen,room);
    if(n<0){drop(s);return 1;}
    if(n==0)return 0;
    s->reqlen+=n;
    s->deadline_ticks=now_ticks+HTTPD_TIMEOUT_TICKS;
    if(headers_complete(s->req,s->reqlen)){
      s->resplen=httpd_handle_request(s->req,s->reqlen,snap,s->resp,HTTPD_RESP_CAP);
      if(s->resplen<0){drop(s);return 1;}
      s->respsent=0;s->state=2;
    }
    return 1;
  }
  /* state 2: writing */
  int n=tcp_send(s->conn,(const hu8*)s->resp+s->respsent,s->resplen-s->respsent);
  if(n<0){drop(s);return 1;}
  if(n==0)return 0;
  s->respsent+=n;
  s->deadline_ticks=now_ticks+HTTPD_TIMEOUT_TICKS;
  if(s->respsent>=s->resplen){s->requests_served++;drop(s);}
  return 1;
}
