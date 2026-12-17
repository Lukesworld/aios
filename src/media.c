/* AIOS v2 media: real image decoders written in-OS.
   BMP (24/32bpp + 8bpp palette), PNG (inflate: stored/fixed/dynamic
   Huffman, all filters, colour types 0/2/3/4/6, 8/16-bit, no interlace),
   JPEG baseline (Huffman, IDCT, 4:4:4/4:2:2/4:2:0/grey, restart markers).
   MJPEG container for video. H.264 is later — labelled honestly in UI. */
#include "k.h"
#define IMG_MAX_W 1280
#define IMG_MAX_H 1024
static u32 img_px[1024*640];
static u8 file_buf[700*1024];
int media_w=0,media_h=0;
char media_info[128]="No image loaded";
char media_name[64]="";
u32*media_pixels(void){return img_px;}
static u16 rd16le(const u8*p){return p[0]|(p[1]<<8);}
static u32 rd32le(const u8*p){return p[0]|(p[1]<<8)|(p[2]<<16)|((u32)p[3]<<24);}
static u32 rd32be(const u8*p){return ((u32)p[0]<<24)|(p[1]<<16)|(p[2]<<8)|p[3];}
static void append_u32(char*dst,u32 v,int max){
 char rev[12];int rn=0;if(!v)rev[rn++]='0';
 while(v){rev[rn++]='0'+v%10;v/=10;}
 int n=slen(dst);
 while(rn&&n<max-1)dst[n++]=rev[--rn];
 dst[n]=0;}
static void set_info(const char*fmt,int w,int h,int bytes){
 media_w=w;media_h=h;media_info[0]=0;
 scopy(media_info,fmt,128);
 int n=slen(media_info);media_info[n]=' ';media_info[n+1]=0;
 append_u32(media_info,(u32)w,128);
 n=slen(media_info);media_info[n]='x';media_info[n+1]=0;
 append_u32(media_info,(u32)h,128);
 n=slen(media_info);media_info[n]=' ';media_info[n+1]=0;
 append_u32(media_info,(u32)(bytes/1024),128);
 scopy(media_info+slen(media_info)," KB",128-slen(media_info));}
/* ---------------- BMP ---------------- */
static int decode_bmp(const u8*d,int len){
 if(len<54||d[0]!='B'||d[1]!='M')return 0;
 u32 off=rd32le(d+10);u32 hdr=rd32le(d+14);
 if(hdr<40)return 0;
 int w=(int)rd32le(d+18);int h=(int)rd32le(d+22);
 int bpp=rd16le(d+28);u32 comp=rd32le(d+30);
 int topdown=0;if(h<0){topdown=1;h=-h;}
 if(w<=0||h<=0||w>1024||h>640||comp!=0)return 0;
 if(bpp!=24&&bpp!=32&&bpp!=8)return 0;
 int stride=((w*bpp+31)/32)*4;
 for(int y=0;y<h;y++){
  int sy=topdown?y:(h-1-y);
  const u8*row=d+off+(u32)sy*stride;
  if((int)(row-d)+w*(bpp/8)>len)return 0;
  for(int x=0;x<w;x++){u32 c;
   if(bpp==8){const u8*pal=d+14+hdr+row[x]*4;
    c=((u32)pal[2]<<16)|((u32)pal[1]<<8)|pal[0];}
   else{const u8*p=row+x*(bpp/8);
    c=((u32)p[2]<<16)|((u32)p[1]<<8)|p[0];}
   img_px[y*w+x]=c;}}
 set_info("BMP",w,h,len);return 1;}
/* ---------------- inflate (DEFLATE) ---------------- */
struct bits{const u8*d;int len;int pos;u32 acc;int nbits;};
static int getbits(struct bits*b,int n){
 while(b->nbits<n){if(b->pos>=b->len)return -1;
  b->acc|=(u32)b->d[b->pos++]<<b->nbits;b->nbits+=8;}
 int v=b->acc&((1u<<n)-1);b->acc>>=n;b->nbits-=n;return v;}
struct huff{int counts[16];int symbols[320];};
static int huff_build(struct huff*h,const u8*lengths,int n){
 for(int i=0;i<16;i++)h->counts[i]=0;
 for(int i=0;i<n;i++)h->counts[lengths[i]]++;
 if(h->counts[0]==n)return 0;
 int offs[16];offs[1]=0;
 for(int i=1;i<15;i++)offs[i+1]=offs[i]+h->counts[i];
 for(int i=0;i<n;i++)if(lengths[i])h->symbols[offs[lengths[i]]++]=i;
 return 1;}
static int huff_decode(struct bits*b,struct huff*h){
 int code=0,first=0,index=0;
 for(int len=1;len<=15;len++){
  int bit=getbits(b,1);if(bit<0)return -1;
  code=(code<<1)|bit;
  int count=h->counts[len];
  if(code-first<count)return h->symbols[index+(code-first)];
  index+=count;first=(first+count)<<1;}
 return -1;}
static const int len_base[29]={3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,
 35,43,51,59,67,83,99,115,131,163,195,227,258};
static const int len_extra[29]={0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,
 3,3,3,3,4,4,4,4,5,5,5,5,0};
static const int dist_base[30]={1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,
 193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577};
static const int dist_extra[30]={0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,
 7,7,8,8,9,9,10,10,11,11,12,12,13,13};
static int inflate(const u8*d,int len,u8*out,int cap){
 struct bits b={d,len,0,0,0};int outn=0,final=0;
 while(!final){
  final=getbits(&b,1);int type=getbits(&b,2);
  if(final<0||type<0||type==3)return -1;
  if(type==0){
   b.nbits=0;b.acc=0;
   if(b.pos+4>len)return -1;
   int n=rd16le(d+b.pos);b.pos+=4;
   if(b.pos+n>len||outn+n>cap)return -1;
   for(int i=0;i<n;i++)out[outn++]=d[b.pos++];
   continue;}
  struct huff lit,dist;
  if(type==1){
   u8 ll[288],dl[32];
   for(int i=0;i<288;i++)ll[i]=i<144?8:(i<256?9:(i<280?7:8));
   for(int i=0;i<32;i++)dl[i]=5;
   if(!huff_build(&lit,ll,288)||!huff_build(&dist,dl,32))return -1;}
  else{
   int hlit=getbits(&b,5)+257,hdist=getbits(&b,5)+1,hclen=getbits(&b,4)+4;
   if(hlit>288||hdist>32)return -1;
   static const int order[19]={16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15};
   u8 cl[19];for(int i=0;i<19;i++)cl[i]=0;
   for(int i=0;i<hclen;i++){int v=getbits(&b,3);if(v<0)return -1;
    cl[order[i]]=(u8)v;}
   struct huff ch;if(!huff_build(&ch,cl,19))return -1;
   u8 lengths[320];int total=hlit+hdist,n=0;
   while(n<total){int sym=huff_decode(&b,&ch);if(sym<0)return -1;
    if(sym<16)lengths[n++]=(u8)sym;
    else if(sym==16){if(!n)return -1;int rep=3+getbits(&b,2);
     if(n+rep>total)return -1;
     while(rep--){lengths[n]=lengths[n-1];n++;}}
    else if(sym==17){int rep=3+getbits(&b,3);
     if(n+rep>total)return -1;while(rep--)lengths[n++]=0;}
    else{int rep=11+getbits(&b,7);
     if(n+rep>total)return -1;while(rep--)lengths[n++]=0;}}
   if(!huff_build(&lit,lengths,hlit)||
      !huff_build(&dist,lengths+hlit,hdist))return -1;}
  for(;;){int sym=huff_decode(&b,&lit);if(sym<0)return -1;
   if(sym<256){if(outn>=cap)return -1;out[outn++]=(u8)sym;}
   else if(sym==256)break;
   else{sym-=257;if(sym>=29)return -1;
    int length=len_base[sym];
    if(len_extra[sym]){int e=getbits(&b,len_extra[sym]);
     if(e<0)return -1;length+=e;}
    int dsym=huff_decode(&b,&dist);if(dsym<0||dsym>=30)return -1;
    int distance=dist_base[dsym];
    if(dist_extra[dsym]){int e=getbits(&b,dist_extra[dsym]);
     if(e<0)return -1;distance+=e;}
    if(distance>outn||outn+length>cap)return -1;
    for(int i=0;i<length;i++){out[outn]=out[outn-distance];outn++;}}}}
 return outn;}
/* ---------------- PNG ---------------- */
static u8 png_raw[1700*1024];
static u8 idat_buf[600*1024];
static int paeth(int a,int b,int c){
 int p=a+b-c,pa=p>a?p-a:a-p,pb=p>b?p-b:b-p,pc=p>c?p-c:c-p;
 if(pa<=pb&&pa<=pc)return a;if(pb<=pc)return b;return c;}
static int decode_png(const u8*d,int len){
 static const u8 sig[8]={137,80,78,71,13,10,26,10};
 if(len<8)return 0;
 for(int i=0;i<8;i++)if(d[i]!=sig[i])return 0;
 int w=0,h=0,depth=0,ctype=0,interlace=0,idat_n=0;
 u8 palette[256][3];int pal_n=0;
 int pos=8;
 while(pos+12<=len){
  u32 clen=rd32be(d+pos);const u8*type=d+pos+4;const u8*data=d+pos+8;
  if(pos+12+(int)clen>len)return 0;
  if(type[0]=='I'&&type[1]=='H'&&type[2]=='D'&&type[3]=='R'){
   w=(int)rd32be(data);h=(int)rd32be(data+4);
   depth=data[8];ctype=data[9];interlace=data[12];}
  else if(type[0]=='P'&&type[1]=='L'&&type[2]=='T'&&type[3]=='E'){
   pal_n=clen/3;if(pal_n>256)pal_n=256;
   for(int i=0;i<pal_n;i++){palette[i][0]=data[i*3];
    palette[i][1]=data[i*3+1];palette[i][2]=data[i*3+2];}}
  else if(type[0]=='I'&&type[1]=='D'&&type[2]=='A'&&type[3]=='T'){
   if(idat_n+(int)clen>(int)sizeof(idat_buf))return 0;
   for(u32 i=0;i<clen;i++)idat_buf[idat_n++]=data[i];}
  else if(type[0]=='I'&&type[1]=='E')break;
  pos+=12+clen;}
 if(w<=0||h<=0||w>1024||h>640||interlace)return 0;
 if(depth!=8&&depth!=16)return 0;
 int channels=ctype==0?1:ctype==2?3:ctype==3?1:ctype==4?2:ctype==6?4:0;
 if(!channels)return 0;
 if(idat_n<2)return 0;
 /* zlib header 2 bytes, then raw DEFLATE */
 int raw_n=inflate(idat_buf+2,idat_n-2,png_raw,sizeof(png_raw));
 int bpp=channels*(depth/8);
 int stride=w*bpp;
 if(raw_n<h*(stride+1))return 0;
 for(int y=0;y<h;y++){
  u8*row=png_raw+y*(stride+1)+1;
  u8*prev=y?png_raw+(y-1)*(stride+1)+1:0;
  int filter=png_raw[y*(stride+1)];
  for(int x=0;x<stride;x++){
   int a=x>=bpp?row[x-bpp]:0;
   int b=prev?prev[x]:0;
   int c=(prev&&x>=bpp)?prev[x-bpp]:0;
   int v=row[x];
   if(filter==1)v+=a;else if(filter==2)v+=b;
   else if(filter==3)v+=(a+b)/2;
   else if(filter==4)v+=paeth(a,b,c);
   else if(filter!=0)return 0;
   row[x]=(u8)v;}
  for(int x=0;x<w;x++){
   const u8*p=row+x*bpp;int step=depth/8;u32 col;
   if(ctype==0)col=((u32)p[0]<<16)|((u32)p[0]<<8)|p[0];
   else if(ctype==3){int idx=p[0];
    if(idx>=pal_n)return 0;
    col=((u32)palette[idx][0]<<16)|((u32)palette[idx][1]<<8)|palette[idx][2];}
   else if(ctype==4)col=((u32)p[0]<<16)|((u32)p[0]<<8)|p[0];
   else col=((u32)p[0]<<16)|((u32)p[step]<<8)|p[2*step];
   img_px[y*w+x]=col;}}
 set_info("PNG",w,h,len);return 1;}
/* ---------------- JPEG baseline ---------------- */
static const int zigzag[64]={
 0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,
 12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,
 35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,
 58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63};
struct jhuff{int mincode[16],maxcode[16],valptr[16];u8 vals[256];int n;};
static struct jhuff jhuffs[2][2]; /* class DC/AC x id */
static int jhuff_build(struct jhuff*h,const u8*counts,const u8*vals){
 int code=0,k=0;
 for(int l=0;l<16;l++){
  if(counts[l]){h->valptr[l]=k;h->mincode[l]=code;
   code+=counts[l];h->maxcode[l]=code-1;
   k+=counts[l];if(k>256)return 0;
  }else h->maxcode[l]=-1;
  code<<=1;}
 h->n=k;
 for(int i=0;i<k;i++)h->vals[i]=vals[i];
 return 1;}
struct jbits{const u8*d;int len;int pos;u32 acc;int nbits;int marker;};
static int jfill(struct jbits*b){
 while(b->nbits<=24){
  if(b->pos>=b->len){b->acc=(b->acc<<8)|0xff;b->nbits+=8;continue;}
  u8 c=b->d[b->pos++];
  if(c==0xff){
   u8 m=b->pos<b->len?b->d[b->pos]:0;
   if(m==0)b->pos++;
   else if(m>=0xd0&&m<=0xd7){b->pos++;continue;}
   else{b->marker=m;b->acc=(b->acc<<8)|0xff;b->nbits+=8;continue;}}
  b->acc=(b->acc<<8)|c;b->nbits+=8;}
 return 1;}
static int jget(struct jbits*b,int n){
 if(!n)return 0;
 if(b->nbits<n)jfill(b);
 int v=(b->acc>>(b->nbits-n))&((1u<<n)-1);
 b->nbits-=n;b->acc&=b->nbits?(1u<<b->nbits)-1:0;
 return v;}
static int jdecode(struct jbits*b,struct jhuff*h){
 if(b->nbits<16)jfill(b);
 int code=jget(b,1);
 for(int l=0;l<16;l++){
  if(h->maxcode[l]>=0&&code<=h->maxcode[l])
   return h->vals[h->valptr[l]+code-h->mincode[l]];
  code=(code<<1)|jget(b,1);}
 return -1;}
static int jreceive(struct jbits*b,int n){
 if(!n)return 0;int v=jget(b,n);
 if(v<(1<<(n-1)))v-=(1<<n)-1;
 return v;}
static void idct_block(const int in[64],u8*out,int stride){
 /* float separable IDCT with standard constants */
 static const float C[8]={0.353553f,0.490393f,0.461940f,0.415735f,
  0.353553f,0.277785f,0.191342f,0.097545f};
 static const float COS[8][8]={
  {1,1,1,1,1,1,1,1},
  {0.980785f,0.831470f,0.555570f,0.195090f,-0.195090f,-0.555570f,-0.831470f,-0.980785f},
  {0.923880f,0.382683f,-0.382683f,-0.923880f,-0.923880f,-0.382683f,0.382683f,0.923880f},
  {0.831470f,-0.195090f,-0.980785f,-0.555570f,0.555570f,0.980785f,0.195090f,-0.831470f},
  {0.707107f,-0.707107f,-0.707107f,0.707107f,0.707107f,-0.707107f,-0.707107f,0.707107f},
  {0.555570f,-0.980785f,0.195090f,0.831470f,-0.831470f,-0.195090f,0.980785f,-0.555570f},
  {0.382683f,-0.923880f,0.923880f,-0.382683f,-0.382683f,0.923880f,-0.923880f,0.382683f},
  {0.195090f,-0.555570f,0.831470f,-0.980785f,0.980785f,-0.831470f,0.555570f,-0.195090f}};
 float tmp[64];
 for(int y=0;y<8;y++)for(int x=0;x<8;x++){
  float s=0;
  for(int u=0;u<8;u++)s+=C[u]*in[y*8+u]*COS[u][x];
  tmp[y*8+x]=s;}
 for(int y=0;y<8;y++)for(int x=0;x<8;x++){
  float s=0;
  for(int v=0;v<8;v++)s+=C[v]*tmp[v*8+x]*COS[v][y];
  int val=(int)(s+128.5f);
  if(val<0)val=0;if(val>255)val=255;
  out[y*stride+x]=(u8)val;}}
struct jcomp{int id,hs,vs,tq,dc,ac,pred,w,h;};
static u8 jplanes[3][1024*640];
static int decode_jpeg(const u8*d,int len){
 if(len<4||d[0]!=0xff||d[1]!=0xd8)return 0;
 int qt[4][64];int have_qt[4]={0,0,0,0};
 struct jcomp comps[3];int ncomp=0,w=0,h=0,restart=0;
 int pos=2;
 while(pos+4<=len){
  if(d[pos]!=0xff){pos++;continue;}
  int marker=d[pos+1];
  if(marker==0xd9)break;
  if(marker>=0xd0&&marker<=0xd7){pos+=2;continue;}
  int seglen=(d[pos+2]<<8)|d[pos+3];
  if(seglen<2||pos+2+seglen>len+2)return 0;
  const u8*seg=d+pos+4;int segbody=seglen-2;
  if(marker==0xdb){int p=0;
   while(p<segbody){int pq=seg[p]>>4,tq=seg[p]&15;p++;
    if(tq>3)return 0;
    for(int i=0;i<64;i++){
     if(pq){qt[tq][zigzag[i]]=(seg[p]<<8)|seg[p+1];p+=2;}
     else qt[tq][zigzag[i]]=seg[p++];}
    have_qt[tq]=1;}}
  else if(marker==0xc4){int p=0;
   while(p<segbody){int cls=seg[p]>>4,id=seg[p]&15;p++;
    if(cls>1||id>1||p+16>segbody)return 0;
    int total=0;for(int i=0;i<16;i++)total+=seg[p+i];
    if(p+16+total>segbody)return 0;
    if(!jhuff_build(&jhuffs[cls][id],seg+p,seg+p+16))return 0;
    p+=16+total;}}
  else if(marker==0xc0||marker==0xc1){
   int prec=seg[0];h=(seg[1]<<8)|seg[2];w=(seg[3]<<8)|seg[4];
   ncomp=seg[5];
   if(prec!=8||w<=0||h<=0||w>1024||h>640||ncomp<1||ncomp>3)return 0;
   for(int i=0;i<ncomp;i++){
    comps[i].id=seg[6+i*3];
    comps[i].hs=seg[7+i*3]>>4;comps[i].vs=seg[7+i*3]&15;
    comps[i].tq=seg[8+i*3];comps[i].pred=0;}}
  else if(marker==0xdd){restart=(seg[0]<<8)|seg[1];}
  else if(marker==0xda){
   int ns=seg[0];
   if(ns!=ncomp)return 0;
   for(int i=0;i<ns;i++){
    int id=seg[1+i*2];
    for(int c=0;c<ncomp;c++)if(comps[c].id==id){
     comps[c].dc=seg[2+i*2]>>4;comps[c].ac=seg[2+i*2]&15;}}
   int hmax=1,vmax=1;
   for(int c=0;c<ncomp;c++){
    if(comps[c].hs>hmax)hmax=comps[c].hs;
    if(comps[c].vs>vmax)vmax=comps[c].vs;
    if(!have_qt[comps[c].tq])return 0;
    comps[c].w=(w*comps[c].hs+hmax-1)/hmax;
    comps[c].h=(h*comps[c].vs+vmax-1)/vmax;
    comps[c].pred=0;}
   int mcux=(w+8*hmax-1)/(8*hmax),mcuy=(h+8*vmax-1)/(8*vmax);
   struct jbits b={d,len,pos+2+seglen,0,0,0};
   int mcu=0;
   for(int my=0;my<mcuy;my++)for(int mx=0;mx<mcux;mx++){
    if(restart&&mcu&&mcu%restart==0){
     for(int c=0;c<ncomp;c++)comps[c].pred=0;
     b.nbits=0;b.acc=0;
     /* skip restart marker bytes if present */
     while(b.pos+1<len&&!(d[b.pos]==0xff&&
           d[b.pos+1]>=0xd0&&d[b.pos+1]<=0xd7))b.pos++;
     if(b.pos+1<len)b.pos+=2;}
    mcu++;
    for(int c=0;c<ncomp;c++){
     struct jcomp*cp=&comps[c];
     for(int by=0;by<cp->vs;by++)for(int bx=0;bx<cp->hs;bx++){
      int coef[64];for(int i=0;i<64;i++)coef[i]=0;
      int t=jdecode(&b,&jhuffs[0][cp->dc]);
      if(t<0||t>15)return 0;
      cp->pred+=jreceive(&b,t);
      coef[0]=cp->pred*qt[cp->tq][0];
      int k=1;
      while(k<64){
       int rs=jdecode(&b,&jhuffs[1][cp->ac]);
       if(rs<0)return 0;
       int run=rs>>4,size=rs&15;
       if(size==0){if(run<15)break;k+=16;continue;}
       k+=run;if(k>=64)return 0;
       coef[zigzag[k]]=jreceive(&b,size)*qt[cp->tq][zigzag[k]];
       k++;}
      int ox=(mx*cp->hs+bx)*8,oy=(my*cp->vs+by)*8;
      /* decode into plane with clipping via temp block */
      u8 block[64];idct_block(coef,block,8);
      for(int yy=0;yy<8;yy++)for(int xx=0;xx<8;xx++){
       int px=ox+xx,py=oy+yy;
       if(px<cp->w&&py<cp->h)jplanes[c][py*cp->w+px]=block[yy*8+xx];}}}}
   /* YCbCr -> RGB with nearest chroma upsample */
   for(int y=0;y<h;y++)for(int x=0;x<w;x++){
    int Y=jplanes[0][y*comps[0].w+x];
    u32 col;
    if(ncomp==1)col=((u32)Y<<16)|((u32)Y<<8)|Y;
    else{
     int cx=x*comps[1].w/w,cy=y*comps[1].h/h;
     int cb=jplanes[1][cy*comps[1].w+cx]-128;
     int cr=jplanes[2][cy*comps[2].w+cx]-128;
     int r=Y+(359*cr)/256;
     int g=Y-(88*cb+183*cr)/256;
     int bl=Y+(454*cb)/256;
     if(r<0)r=0;if(r>255)r=255;if(g<0)g=0;if(g>255)g=255;
     if(bl<0)bl=0;if(bl>255)bl=255;
     col=((u32)r<<16)|((u32)g<<8)|bl;}
    img_px[y*w+x]=col;}
   set_info("JPEG",w,h,len);return 1;}
  pos+=2+seglen;}
 return 0;}
int media_decode(const u8*d,int len){
 u64 t0=ticks;int ok=0;
 if(len>=2&&d[0]=='B'&&d[1]=='M')ok=decode_bmp(d,len);
 else if(len>=8&&d[0]==137&&d[1]=='P')ok=decode_png(d,len);
 else if(len>=2&&d[0]==0xff&&d[1]==0xd8)ok=decode_jpeg(d,len);
 if(ok){print("media decode ");print(media_info);
  print(" ticks=");print_u64(ticks-t0);print("\n");}
 else scopy(media_info,"Unsupported or corrupt image",128);
 return ok;}
extern u8 photo_jpg_start[],photo_jpg_end[];
extern u8 clip_mjpeg_start[],clip_mjpeg_end[];
int media_load_embedded_photo(void){
 scopy(media_name,"sunset.jpg (embedded)",64);
 return media_decode(photo_jpg_start,
  (int)(photo_jpg_end-photo_jpg_start));}
int media_load_file(const char*name){
 int n=fs_read(name,file_buf,sizeof(file_buf));
 if(n<=0){scopy(media_info,"File not found",128);return 0;}
 scopy(media_name,name,64);
 return media_decode(file_buf,n);}
/* ---------------- MJPEG video ---------------- */
static const u8*vid_data=0;static int vid_len=0;
int video_w=0,video_h=0,video_fps=12,video_frames=0;
static int vid_offsets[512];
static int video_parse(const u8*d,int len){
 if(len<24)return 0;
 const char*magic="AIOSMJ1";
 for(int i=0;i<7;i++)if(d[i]!=magic[i])return 0;
 video_w=(int)rd32le(d+8);video_h=(int)rd32le(d+12);
 video_fps=(int)rd32le(d+16);video_frames=(int)rd32le(d+20);
 if(video_frames<=0||video_frames>512||video_w>1024||video_h>640)return 0;
 int pos=24+video_frames*4;
 for(int i=0;i<video_frames;i++){
  int fl=(int)rd32le(d+24+i*4);
  if(pos+fl>len)return 0;
  vid_offsets[i]=pos;pos+=fl;}
 vid_data=d;vid_len=len;
 print("video MJPEG ");print_u64(video_w);print("x");print_u64(video_h);
 print(" fps=");print_u64(video_fps);print(" frames=");
 print_u64(video_frames);print("\n");
 return 1;}
int video_load_embedded(void){
 return video_parse(clip_mjpeg_start,
  (int)(clip_mjpeg_end-clip_mjpeg_start));}
static u8 vid_file_buf[700*1024];
int video_load_file(const char*name){
 int n=fs_read(name,vid_file_buf,sizeof(vid_file_buf));
 if(n<=0)return 0;
 return video_parse(vid_file_buf,n);}
int video_decode_frame(int idx){
 if(!vid_data||idx<0||idx>=video_frames)return 0;
 int fl=(int)rd32le(vid_data+24+idx*4);
 return decode_jpeg(vid_data+vid_offsets[idx],fl);}
