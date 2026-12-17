/* AIOS v1 network: e1000 driver + Ethernet/ARP/IPv4/ICMP/UDP/DHCP/DNS/TCP/HTTP.
   Polling driver, single TCP connection, ledger-logged connections. */
#include "k.h"
int net_ok=0,net_enabled=1;u8 mac_addr[6]={0x52,0x54,0x00,0x12,0x34,0x56};
u32 my_ip=0,gw_ip=0,dns_ip=0,netmask_ip=0;
char http_status_line[128]="";int http_bytes=0;char http_snippet[256]="";
u32 proxy_ip=0;u16 proxy_port=0;
static volatile u8*nic=0;
#define REG(x) (*(volatile u32*)(nic+(x)))
#define NRX 32
#define NTX 8
struct rxd{u64 addr;u16 len;u16 csum;u8 status;u8 err;u16 special;}__attribute__((packed));
struct txd{u64 addr;u16 len;u8 cso;u8 cmd;u8 status;u8 css;u16 special;}__attribute__((packed));
static struct rxd rx_ring[NRX]__attribute__((aligned(16)));
static struct txd tx_ring[NTX]__attribute__((aligned(16)));
static u8 rx_buf[NRX][2048]__attribute__((aligned(16)));
static u8 tx_buf[NTX][2048]__attribute__((aligned(16)));
static int rx_cur=0,tx_cur=0;
static u32 pci_read(int bus,int dev,int fn,int reg){
 outl(0xcf8,0x80000000|(bus<<16)|(dev<<11)|(fn<<8)|(reg&0xfc));
 return inl(0xcfc);}
static void pci_write(int bus,int dev,int fn,int reg,u32 v){
 outl(0xcf8,0x80000000|(bus<<16)|(dev<<11)|(fn<<8)|(reg&0xfc));outl(0xcfc,v);}
int net_init(void){
 int found=0,bus=0,dev=0;
 for(dev=0;dev<32&&!found;dev++){
  u32 id=pci_read(0,dev,0,0);
  if((id&0xffff)==0x8086){u32 d=id>>16;
   if(d==0x100e||d==0x100f||d==0x10d3||d==0x153a||d==0x10ea)found=1;}}
 if(!found){print("net: no e1000 NIC found\n");return 0;}
 dev--;
 u32 bar=pci_read(bus,dev,0,0x10);
 nic=(volatile u8*)(u64)(bar&~0xfu);
 u32 cmd=pci_read(bus,dev,0,4);pci_write(bus,dev,0,4,cmd|0x6);
 REG(0x00)|=(1u<<26); /* RST */
 delay_ticks(2);
 REG(0x00)=0x41; /* FD|SLU */
 REG(0xd0)=0; (void)REG(0xc0);
 u32 ral=REG(0x5400),rah=REG(0x5404);
 if(ral||(rah&0xffff)){mac_addr[0]=ral;mac_addr[1]=ral>>8;mac_addr[2]=ral>>16;
  mac_addr[3]=ral>>24;mac_addr[4]=rah;mac_addr[5]=rah>>8;}
 else{REG(0x5400)=mac_addr[0]|mac_addr[1]<<8|mac_addr[2]<<16|(u32)mac_addr[3]<<24;
  REG(0x5404)=(mac_addr[4]|mac_addr[5]<<8)|(1u<<31);}
 for(int i=0;i<128;i++)REG(0x5200+i*4)=0;
 for(int i=0;i<NRX;i++){rx_ring[i].addr=(u64)rx_buf[i];rx_ring[i].status=0;}
 REG(0x2800)=(u32)(u64)rx_ring;REG(0x2804)=(u32)((u64)rx_ring>>32);
 REG(0x2808)=NRX*16;REG(0x2810)=0;REG(0x2818)=NRX-1;
 REG(0x100)=0x04008002; /* RCTL EN|BAM|SECRC, 2048B buffers */
 for(int i=0;i<NTX;i++){tx_ring[i].addr=(u64)tx_buf[i];tx_ring[i].status=1;}
 REG(0x3800)=(u32)(u64)tx_ring;REG(0x3804)=(u32)((u64)tx_ring>>32);
 REG(0x3808)=NTX*16;REG(0x3810)=0;REG(0x3818)=0;
 REG(0x410)=0x0060200a;
 REG(0x400)=0x000400f0|0x2|0x8; /* TCTL EN|PSP|CT|COLD */
 net_ok=1;
 print("net: e1000 MAC ");for(int i=0;i<6;i++){print_hex(mac_addr[i],2);if(i<5)print(":");}
 print(" link ");print((REG(0x08)&2)?"up":"down?");print("\n");
 scopy(net_status_line,"E1000 LINK UP - DHCP PENDING",96);
 return 1;}
static int eth_send(const u8*dst,u16 type,const u8*payload,int len){
 if(!net_ok||!net_enabled||len>1500)return 0;
 int i=tx_cur;
 for(int t=0;t<100000&&!(tx_ring[i].status&1);t++){}
 u8*f=tx_buf[i];smemcpy(f,dst,6);smemcpy(f+6,mac_addr,6);
 f[12]=type>>8;f[13]=type;smemcpy(f+14,payload,len);
 int flen=14+len;if(flen<60){for(int k=flen;k<60;k++)f[k]=0;flen=60;}
 tx_ring[i].len=flen;tx_ring[i].cmd=0x0b;tx_ring[i].status=0;
 tx_cur=(i+1)%NTX;REG(0x3818)=tx_cur;
 return 1;}
static u16 csum(const u8*p,int len,u32 init){
 u32 s=init;for(int i=0;i+1<len;i+=2)s+=(p[i]<<8)|p[i+1];
 if(len&1)s+=p[len-1]<<8;
 while(s>>16)s=(s&0xffff)+(s>>16);
 return (u16)~s;}
static void put16(u8*p,int off,u16 v){p[off]=v>>8;p[off+1]=v;}
static u16 get16(const u8*p,int off){return (p[off]<<8)|p[off+1];}
static void putip(u8*p,int off,u32 ip){for(int i=0;i<4;i++)p[off+i]=(ip>>(i*8))&255;}
static u32 getip(const u8*p,int off){u32 v=0;for(int i=0;i<4;i++)v|=((u32)p[off+i])<<(i*8);return v;}
int parse_ip(const char*s,u32*out){u32 ip=0;int part=0,val=0,digits=0;
 for(int i=0;;i++){char c=s[i];
  if(c>='0'&&c<='9'){val=val*10+c-'0';digits++;if(val>255)return 0;}
  else if(c=='.'||c==0){if(!digits||part>3)return 0;ip|=((u32)val)<<(part*8);
   part++;val=0;digits=0;if(c==0)break;}
  else return 0;}
 if(part!=4)return 0;*out=ip;return 1;}
/* ARP cache */
struct arp_ent{u32 ip;u8 mac[6];int valid;};
static struct arp_ent arp_cache[8];
static void arp_learn(u32 ip,const u8*mac){
 for(int i=0;i<8;i++)if(arp_cache[i].valid&&arp_cache[i].ip==ip){
  smemcpy(arp_cache[i].mac,mac,6);return;}
 for(int i=0;i<8;i++)if(!arp_cache[i].valid){arp_cache[i].ip=ip;
  smemcpy(arp_cache[i].mac,mac,6);arp_cache[i].valid=1;return;}}
static int arp_lookup(u32 ip,u8*mac){
 for(int i=0;i<8;i++)if(arp_cache[i].valid&&arp_cache[i].ip==ip){
  smemcpy(mac,arp_cache[i].mac,6);return 1;}return 0;}
static void arp_request(u32 ip){
 u8 p[28];smemset(p,0,28);put16(p,0,1);put16(p,2,0x0800);p[4]=6;p[5]=4;put16(p,6,1);
 smemcpy(p+8,mac_addr,6);putip(p,14,my_ip);putip(p,24,ip);
 u8 bc[6]={255,255,255,255,255,255};eth_send(bc,0x0806,p,28);}
static int resolve_mac(u32 ip,u8*mac){
 u32 target=ip;
 if(my_ip&&netmask_ip&&((ip&netmask_ip)!=(my_ip&netmask_ip)))target=gw_ip;
 if(arp_lookup(target,mac))return 1;
 for(int t=0;t<5;t++){arp_request(target);
  u64 end=ticks+50;while(ticks<end){net_poll();if(arp_lookup(target,mac))return 1;
   __asm__ volatile("hlt");}}
 if(gw_ip&&target!=gw_ip&&arp_lookup(gw_ip,mac))return 1;
 return 0;}
static u16 ip_id=1;
static int ip_send(u32 dst,u8 proto,const u8*payload,int len){
 u8 mac[6];u8 pkt[1600];
 if(dst==0xffffffffu){for(int i=0;i<6;i++)mac[i]=255;}
 else if(!resolve_mac(dst,mac))return 0;
 smemset(pkt,0,20);pkt[0]=0x45;put16(pkt,2,20+len);put16(pkt,4,ip_id++);
 put16(pkt,6,0x4000);pkt[8]=64;pkt[9]=proto;
 putip(pkt,12,my_ip);putip(pkt,16,dst);
 put16(pkt,10,csum(pkt,20,0));smemcpy(pkt+20,payload,len);
 return eth_send(mac,0x0800,pkt,20+len);}
static int udp_send(u32 dst,u16 sport,u16 dport,const u8*data,int len){
 u8 pkt[1600];put16(pkt,0,sport);put16(pkt,2,dport);put16(pkt,4,8+len);put16(pkt,6,0);
 smemcpy(pkt+8,data,len);
 u32 pseudo=0;u8 ph[12];putip(ph,0,my_ip);putip(ph,4,dst);
 ph[8]=0;ph[9]=17;put16(ph,10,8+len);
 for(int i=0;i<12;i+=2)pseudo+=(ph[i]<<8)|ph[i+1];
 put16(pkt,6,csum(pkt,8+len,pseudo));
 return ip_send(dst,17,pkt,8+len);}
/* receive dispatch state */
static int dhcp_state=0;static u32 dhcp_offer_ip=0,dhcp_server=0;
static u32 dns_result=0;static int dns_done=0;
static int icmp_replies=0;
static void handle_udp(u32 src,const u8*p,int len){
 if(len<8)return;u16 sport=get16(p,0),dport=get16(p,2);
 const u8*d=p+8;int dlen=len-8;
 if(dport==68&&dlen>240&&d[0]==2){ /* DHCP reply */
  u32 yiaddr=getip(d,16);int msg=0;u32 server=0,mask=0,gw=0,dns=0;
  int i=240;while(i<dlen){u8 opt=d[i++];if(opt==255)break;if(opt==0)continue;
   if(i>=dlen)break;u8 olen=d[i++];
   if(opt==53&&olen>=1)msg=d[i];
   else if(opt==54&&olen>=4)server=getip(d,i);
   else if(opt==1&&olen>=4)mask=getip(d,i);
   else if(opt==3&&olen>=4)gw=getip(d,i);
   else if(opt==6&&olen>=4)dns=getip(d,i);
   i+=olen;}
  if(msg==2){dhcp_offer_ip=yiaddr;dhcp_server=server?server:src;
   netmask_ip=mask;gw_ip=gw;dns_ip=dns;dhcp_state=1;}
  else if(msg==5){my_ip=yiaddr;if(mask)netmask_ip=mask;if(gw)gw_ip=gw;
   if(dns)dns_ip=dns;dhcp_state=2;}}
 else if(dport==5353&&dlen>12){ /* DNS reply */
  int qd=get16(d,4),an=get16(d,6);int i=12;
  for(int q=0;q<qd;q++){while(i<dlen&&d[i])i+=d[i]+1;i+=5;}
  for(int a=0;a<an&&i+10<=dlen;a++){
   if((d[i]&0xc0)==0xc0)i+=2;else{while(i<dlen&&d[i])i+=d[i]+1;i++;}
   if(i+10>dlen)break;
   u16 type=get16(d,i),rdlen=get16(d,i+8);i+=10;
   if(type==1&&rdlen==4&&i+4<=dlen){dns_result=getip(d,i);dns_done=1;return;}
   i+=rdlen;}}
 (void)sport;}
static void handle_icmp(u32 src,const u8*p,int len){
 if(len<8)return;
 if(p[0]==0)icmp_replies++;
 else if(p[0]==8){u8 r[64];int n=len>64?64:len;smemcpy(r,p,n);
  r[0]=0;r[2]=0;r[3]=0;put16(r,2,csum(r,n,0));ip_send(src,1,r,n);}}
/* TCP client */
static struct{int state;u32 rip;u16 rport,lport;u32 seq,ack;
 u8*buf;int cap,len;int fin;}tcp;
static int tcp_send_seg(u8 flags,const u8*data,int len){
 u8 pkt[1600];int hlen=20;
 put16(pkt,0,tcp.lport);put16(pkt,2,tcp.rport);
 pkt[4]=tcp.seq>>24;pkt[5]=tcp.seq>>16;pkt[6]=tcp.seq>>8;pkt[7]=tcp.seq;
 pkt[8]=tcp.ack>>24;pkt[9]=tcp.ack>>16;pkt[10]=tcp.ack>>8;pkt[11]=tcp.ack;
 pkt[12]=0x50;pkt[13]=flags;put16(pkt,14,8192);put16(pkt,16,0);put16(pkt,18,0);
 if(data&&len)smemcpy(pkt+hlen,data,len);
 u8 ph[12];putip(ph,0,my_ip);putip(ph,4,tcp.rip);ph[8]=0;ph[9]=6;
 put16(ph,10,hlen+len);u32 pseudo=0;
 for(int i=0;i<12;i+=2)pseudo+=(ph[i]<<8)|ph[i+1];
 put16(pkt,16,csum(pkt,hlen+len,pseudo));
 return ip_send(tcp.rip,6,pkt,hlen+len);}

/* TCP server side (capability pack httpd): one conn, in-order only */
struct tcp_conn{int state;u32 rip;u16 rport,lport;u32 seq,ack;
 u8 rx[2048];int rxlen,rxpos,fin,handed;};
static struct tcp_conn srv;static u16 listen_port;static int listen_on;
static int srv_send_seg(u8 flags,const u8*data,int len){
 u8 pkt[1600];int hlen=20;
 put16(pkt,0,srv.lport);put16(pkt,2,srv.rport);
 pkt[4]=srv.seq>>24;pkt[5]=srv.seq>>16;pkt[6]=srv.seq>>8;pkt[7]=srv.seq;
 pkt[8]=srv.ack>>24;pkt[9]=srv.ack>>16;pkt[10]=srv.ack>>8;pkt[11]=srv.ack;
 pkt[12]=0x50;pkt[13]=flags;put16(pkt,14,8192);put16(pkt,16,0);put16(pkt,18,0);
 if(data&&len)smemcpy(pkt+hlen,data,len);
 u8 ph[12];putip(ph,0,my_ip);putip(ph,4,srv.rip);ph[8]=0;ph[9]=6;
 put16(ph,10,hlen+len);u32 pseudo=0;
 for(int i=0;i<12;i+=2)pseudo+=(ph[i]<<8)|ph[i+1];
 put16(pkt,16,csum(pkt,hlen+len,pseudo));
 return ip_send(srv.rip,6,pkt,hlen+len);}
int tcp_listen(u16 port){if(!net_ok||!my_ip)return -1;
 listen_port=port;listen_on=1;smemset(&srv,0,sizeof(srv));srv.lport=port;return 0;}
int tcp_accept(struct tcp_conn**out,u32*peer){
 if(srv.state==2&&!srv.handed){srv.handed=1;*out=&srv;*peer=srv.rip;return 1;}
 return 0;}
int tcp_recv(struct tcp_conn*c,u8*buf,int cap){
 int avail=c->rxlen-c->rxpos;
 if(avail>0){int n=avail<cap?avail:cap;smemcpy(buf,c->rx+c->rxpos,n);
  c->rxpos+=n;if(c->rxpos>=c->rxlen){c->rxpos=0;c->rxlen=0;}return n;}
 return c->fin?-1:0;}
int tcp_send(struct tcp_conn*c,const u8*buf,int len){
 int n=len>1200?1200:len;if(n<=0)return 0;
 srv_send_seg(0x18,buf,n);c->seq+=n;return n;}
void tcp_close(struct tcp_conn*c){srv_send_seg(0x11,0,0);c->seq++;
 c->state=0;c->handed=0;c->fin=0;c->rxlen=0;c->rxpos=0;}
static void handle_tcp_srv(u32 src,const u8*p,int len){
 u16 sport=get16(p,0);u32 seq=((u32)p[4]<<24)|(p[5]<<16)|(p[6]<<8)|p[7];
 u8 flags=p[13];int hlen=(p[12]>>4)*4;if(hlen<20||hlen>len)return;
 int dlen=len-hlen;
 if(srv.state==0&&(flags&0x02)&&!(flags&0x10)){
  srv.rip=src;srv.rport=sport;srv.lport=listen_port;
  srv.ack=seq+1;srv.seq=(u32)rdtsc();srv.rxlen=0;srv.rxpos=0;srv.fin=0;srv.handed=0;
  srv_send_seg(0x12,0,0);srv.state=1;return;}
 if(src!=srv.rip||sport!=srv.rport)return;
 if(srv.state==1&&(flags&0x10)){srv.seq++;srv.state=2;}
 if(srv.state>=2){
  if(dlen>0){if(seq==srv.ack){int room=2048-srv.rxlen;
    int n=dlen<room?dlen:room;if(n>0)smemcpy(srv.rx+srv.rxlen,p+hlen,n);
    srv.rxlen+=n;srv.ack+=dlen;}
   srv_send_seg(0x10,0,0);}
  if(flags&0x01){srv.ack=seq+dlen+1;srv.fin=1;srv_send_seg(0x10,0,0);}
  if(flags&0x04)srv.state=0;}}
static void handle_tcp(u32 src,const u8*p,int len){
 if(len<20)return;
 u16 sport=get16(p,0),dport=get16(p,2);
 if(listen_on&&dport==listen_port){handle_tcp_srv(src,p,len);return;}
 if(src!=tcp.rip)return;
 if(sport!=tcp.rport||dport!=tcp.lport)return;
 u32 seq=((u32)p[4]<<24)|(p[5]<<16)|(p[6]<<8)|p[7];
 u8 flags=p[13];int hlen=(p[12]>>4)*4;if(hlen<20||hlen>len)return;
 int dlen=len-hlen;
 if(tcp.state==1&&(flags&0x12)==0x12){tcp.ack=seq+1;tcp.seq++;
  tcp.state=2;tcp_send_seg(0x10,0,0);return;}
 if(tcp.state>=2){
  if(dlen>0){
   if(seq==tcp.ack){int room=tcp.cap-tcp.len;int n=dlen<room?dlen:room;
    if(n>0&&tcp.buf)smemcpy(tcp.buf+tcp.len,p+hlen,n);
    tcp.len+=dlen;tcp.ack+=dlen;}
   tcp_send_seg(0x10,0,0);}
  if(flags&0x01){tcp.ack=seq+dlen+1;tcp.fin=1;tcp.state=3;
   tcp_send_seg(0x10,0,0);}
  if(flags&0x04)tcp.state=4;}}
static void handle_frame(u8*f,int len){
 if(len<14)return;u16 type=get16(f,12);
 if(type==0x0806&&len>=42){u8*p=f+14;u16 op=get16(p,6);
  u32 sip=getip(p,14),tip=getip(p,24);arp_learn(sip,p+8);
  if(op==1&&tip==my_ip&&my_ip){u8 r[28];smemset(r,0,28);
   put16(r,0,1);put16(r,2,0x0800);r[4]=6;r[5]=4;put16(r,6,2);
   smemcpy(r+8,mac_addr,6);putip(r,14,my_ip);
   smemcpy(r+18,p+8,6);putip(r,24,sip);eth_send(p+8,0x0806,r,28);}}
 else if(type==0x0800&&len>=34){u8*p=f+14;int ihl=(p[0]&15)*4;
  if(ihl<20||14+ihl>len)return;
  u32 src=getip(p,12),dst=getip(p,16);
  if(my_ip&&dst!=my_ip&&dst!=0xffffffffu)return;
  int plen=get16(p,2)-ihl;if(plen<0||14+ihl+plen>len)plen=len-14-ihl;
  if(p[9]==17)handle_udp(src,p+ihl,plen);
  else if(p[9]==1)handle_icmp(src,p+ihl,plen);
  else if(p[9]==6)handle_tcp(src,p+ihl,plen);}}
void net_poll(void){
 if(!net_ok)return;
 while(rx_ring[rx_cur].status&1){
  int len=rx_ring[rx_cur].len;
  if(len>0&&len<=2048)handle_frame(rx_buf[rx_cur],len);
  rx_ring[rx_cur].status=0;
  REG(0x2818)=rx_cur;rx_cur=(rx_cur+1)%NRX;}}
static void wait_poll(u64 ticks_n){u64 end=ticks+ticks_n;
 while(ticks<end){net_poll();__asm__ volatile("hlt");}}
static void dhcp_send(int msg,u32 req_ip,u32 server){
 u8 p[300];smemset(p,0,300);p[0]=1;p[1]=1;p[2]=6;
 u32 xid=0xA1052026;for(int i=0;i<4;i++)p[4+i]=(xid>>(24-i*8))&255;
 put16(p,10,0x8000);
 smemcpy(p+28,mac_addr,6);
 p[236]=0x63;p[237]=0x82;p[238]=0x53;p[239]=0x63;
 int i=240;p[i++]=53;p[i++]=1;p[i++]=msg;
 if(msg==3){p[i++]=50;p[i++]=4;putip(p,i,req_ip);i+=4;
  p[i++]=54;p[i++]=4;putip(p,i,server);i+=4;}
 p[i++]=55;p[i++]=4;p[i++]=1;p[i++]=3;p[i++]=6;p[i++]=51;
 p[i++]=255;
 u32 saved=my_ip;my_ip=0;
 udp_send(0xffffffffu,68,67,p,i);
 my_ip=saved;}
int net_dhcp(void){
 if(!net_ok||!net_enabled){print("net: off or no NIC\n");return 0;}
 dhcp_state=0;my_ip=0;
 for(int t=0;t<4&&dhcp_state==0;t++){dhcp_send(1,0,0);wait_poll(100);}
 if(dhcp_state!=1){print("DHCP: no offer\n");return 0;}
 print("DHCP offer ");print_ip(dhcp_offer_ip);print(" from ");print_ip(dhcp_server);print("\n");
 for(int t=0;t<4&&dhcp_state!=2;t++){
  dhcp_send(3,dhcp_offer_ip,dhcp_server);wait_poll(100);}
 if(dhcp_state!=2){print("DHCP: no ACK\n");return 0;}
 print("DHCP lease ip=");print_ip(my_ip);print(" mask=");print_ip(netmask_ip);
 print(" gw=");print_ip(gw_ip);print(" dns=");print_ip(dns_ip);print("\n");
 scopy(net_status_line,"Net on - IP ",96);
 int n=slen(net_status_line);
 for(int i=0;i<4;i++){int v=(my_ip>>(i*8))&255;char tmp[4];int ti=0;
  if(v>=100)tmp[ti++]='0'+v/100;if(v>=10)tmp[ti++]='0'+(v/10)%10;tmp[ti++]='0'+v%10;
  for(int k=0;k<ti;k++)net_status_line[n++]=tmp[k];
  if(i<3)net_status_line[n++]='.';}
 net_status_line[n]=0;gui_dirty=1;
 ledger_add("net","DHCP lease acquired");
 return 1;}
int net_ping(u32 ip,int count){
 if(!net_ok||!net_enabled||!my_ip){print("ping: network not ready\n");return 0;}
 int got=0;
 for(int i=0;i<count;i++){u8 p[32];smemset(p,0,32);p[0]=8;
  put16(p,4,0xA105);put16(p,6,i+1);
  for(int k=8;k<32;k++)p[k]='a'+(k%26);
  put16(p,2,csum(p,32,0));
  int before=icmp_replies;u64 t0=ticks;
  if(!ip_send(ip,1,p,32)){print("ping: no route/ARP\n");break;}
  u64 end=ticks+150;
  while(ticks<end&&icmp_replies==before){net_poll();__asm__ volatile("hlt");}
  if(icmp_replies>before){got++;
   print("ping reply from ");print_ip(ip);print(" seq=");print_u64(i+1);
   print(" time=");print_u64((ticks-t0)*10);print("ms\n");}
  else{print("ping timeout seq=");print_u64(i+1);print("\n");}}
 ledger_add("net","PING done");
 return got;}
int net_dns(const char*name,u32*out){
 if(!net_ok||!net_enabled||!my_ip){print("dns: network not ready\n");return 0;}
 u8 p[512];smemset(p,0,512);put16(p,0,0xA105);put16(p,2,0x0100);put16(p,4,1);
 int i=12;const char*s=name;
 while(*s){int len=0;while(s[len]&&s[len]!='.')len++;
  p[i++]=len;for(int k=0;k<len;k++)p[i++]=s[k];
  s+=len;if(*s=='.')s++;}
 p[i++]=0;put16(p,i,1);put16(p,i+2,1);i+=4;
 dns_done=0;
 for(int t=0;t<3&&!dns_done;t++){
  udp_send(dns_ip?dns_ip:0x0302000a,5353,53,p,i);wait_poll(150);}
 if(!dns_done){print("DNS: no answer for ");print(name);print("\n");return 0;}
 *out=dns_result;
 print("DNS ");print(name);print(" -> ");print_ip(dns_result);print("\n");
 return 1;}
static u8 http_buf[16384];
int net_http(u32 ip,u16 port,const char*host,const char*path){
 if(!net_ok||!net_enabled||!my_ip){print("http: network not ready\n");return 0;}
 smemset(&tcp,0,sizeof(tcp));
 tcp.rip=proxy_ip?proxy_ip:ip;tcp.rport=proxy_ip?proxy_port:port;
 if(proxy_ip){print("via HTTP proxy ");print_ip(proxy_ip);print(":");print_u64(proxy_port);print("\n");}tcp.lport=40000+(rdtsc()&0x3fff);
 tcp.seq=(u32)rdtsc();tcp.buf=http_buf;tcp.cap=sizeof(http_buf)-1;
 tcp.state=1;
 print("TCP connect ");print_ip(ip);print(":");print_u64(port);print("\n");
 for(int t=0;t<4&&tcp.state==1;t++){tcp_send_seg(0x02,0,0);wait_poll(150);}
 if(tcp.state!=2){print("TCP: connect failed state=");print_u64(tcp.state);print("\n");
  ledger_add("net","HTTP connect FAILED");return 0;}
 char req[640];int n=0;
 char absurl[256];absurl[0]=0;
 if(proxy_ip){int m=0;const char*pre="http://";
  for(int k=0;pre[k];k++)absurl[m++]=pre[k];
  for(int k=0;host[k]&&m<200;k++)absurl[m++]=host[k];
  if(port!=80){absurl[m++]=':';char pb[8];int pi=0;int pv=port;
   while(pv){pb[pi++]='0'+pv%10;pv/=10;}
   while(pi)absurl[m++]=pb[--pi];}
  for(int k=0;path[k]&&m<250;k++)absurl[m++]=path[k];
  absurl[m]=0;}
 const char*parts[8]={"GET ",proxy_ip?absurl:path," HTTP/1.0\r\nHost: ",host,
  "\r\nUser-Agent: AIOS/2.0\r\nAccept: text/html\r\n\r\n",0,0};
 for(int pi=0;parts[pi];pi++)for(int k=0;parts[pi][k]&&n<500;k++)req[n++]=parts[pi][k];
 tcp_send_seg(0x18,(u8*)req,n);tcp.seq+=n;
 u64 end=ticks+800;int last_len=0;u64 last_change=ticks;
 while(ticks<end&&!tcp.fin&&tcp.state!=4){
  net_poll();
  if(tcp.len!=last_len){last_len=tcp.len;last_change=ticks;}
  if(tcp.len>0&&ticks-last_change>200)break;
  __asm__ volatile("hlt");}
 tcp_send_seg(0x11,0,0);
 http_bytes=tcp.len;http_buf[tcp.len<tcp.cap?tcp.len:tcp.cap]=0;
 /* status line */
 int i=0;while(http_buf[i]&&http_buf[i]!='\r'&&http_buf[i]!='\n'&&i<120){
  http_status_line[i]=http_buf[i];i++;}http_status_line[i]=0;
 print("HTTP ");print(http_status_line);print(" bytes=");print_u64(http_bytes);print("\n");
 /* body: strip tags into browser window + snippet */
 char*body=(char*)http_buf;
 for(int k=0;k+3<tcp.len;k++)if(body[k]=='\r'&&body[k+1]=='\n'&&body[k+2]=='\r'&&body[k+3]=='\n'){
  body+=k+4;break;}
 browser_clear();
 char line[72];int lp=0,sn=0;int intag=0,lastspace=1,skip=0;
 for(int k=0;body[k];k++){char c=body[k];
  if(c=='<'){
   /* tag boundary is a word boundary: never glue words together */
   if(!intag&&!skip&&!lastspace){lastspace=1;
    if(sn<240)http_snippet[sn++]=' ';
    if(lp<68)line[lp++]=' ';}
   if(starts(body+k,"<style")||starts(body+k,"<script"))skip=1;
   if(starts(body+k,"</style")||starts(body+k,"</script"))skip=0;
   intag=1;continue;}
  if(c=='>'){intag=0;continue;}
  if(intag||skip)continue;
  if(c=='\r')continue;
  if(c=='\n'||c=='\t')c=' ';
  if(c==' '&&lastspace)continue;
  lastspace=(c==' ');
  if(sn<240)http_snippet[sn++]=c;
  if(lp<68)line[lp++]=c;
  if(lp>=68){line[lp]=0;browser_line(line);lp=0;}}
 if(lp){line[lp]=0;browser_line(line);}
 http_snippet[sn]=0;
 print("HTTP body text: ");print(http_snippet);print("\n");
 gui_open_app(1);
 ledger_add("net","HTTP fetch done");
 return http_bytes>0;}
