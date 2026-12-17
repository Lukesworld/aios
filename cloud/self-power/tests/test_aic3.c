#include "../aic3.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc,char**argv){
  if(argc<2){puts("usage: test_aic3 weights.bin");return 2;}
  FILE*f=fopen(argv[1],"rb"); if(!f){perror("open");return 2;}
  fseek(f,0,SEEK_END); long n=ftell(f); fseek(f,0,SEEK_SET);
  uint8_t*buf=malloc(n); if(fread(buf,1,n,f)!=(size_t)n)return 2; fclose(f);
  aic3_model m; int rc=aic3_load(buf,n,&m);
  if(rc){printf("FAIL load rc=%d\n",rc);return 1;}
  printf("loaded vocab=%d ctx=%d d=%d layers=%d heads=%d ffn=%d tensors=%d bytes=%ld\n",
         m.vocab,m.ctx,m.d,m.layers,m.heads,m.ffn,m.nt,n);
  uint8_t out1[256],out2[256];
  int l1=aic3_generate(&m,(const uint8_t*)"AIOS is",7,out1,48);
  int l2=aic3_generate(&m,(const uint8_t*)"AIOS is",7,out2,48);
  if(l1!=55||l2!=55||memcmp(out1,out2,55)){puts("FAIL generate/determinism");return 1;}
  unsigned sum=0; for(int i=0;i<55;i++)sum=sum*31+out1[i];
  printf("generate ok len=%d checksum=%u first16=",l1,sum);
  for(int i=0;i<16;i++)printf("%02x",out1[i]); puts("");
  /* truncated file must refuse */
  aic3_model bad; if(aic3_load(buf,n-10,&bad)==0){puts("FAIL truncated accepted");return 1;}
  puts("truncated refused ok");
  aic3_free(&m); free(buf); puts("PASS"); return 0;
}
