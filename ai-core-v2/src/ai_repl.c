/* ai_repl.c - host/serial assistant program around ai_core.
 * Line protocol (serial-friendly): one request per line, replies are
 * plain lines ending with a line containing only "OK".
 *   <text>            ask the tiny model (Q:/A: completion)
 *   /explain          what this OS is (rule layer, exact)
 *   /cmd <goal>       suggest a shell command (rule layer + model tail)
 *   /ledger <text>    summarise pasted ledger lines (rule layer counts)
 *   /seed <n>  /temp <x>  /quit
 * Honest label: v2 model (~2.2M params), not Claude/Gemini-class. */
#define _POSIX_C_SOURCE 199309L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "ai_core.h"

static ai_model model;
static uint32_t seed = 42;
static float temperature = 0.7f;

static void explain(void){
    puts("aios: a new operating system built from scratch.");
    puts("boots from an iso, gui desktop for ben, serial channel for the ai.");
    puts("programs run isolated in ring three; every state change is");
    puts("appended to a hash-chained ledger on the state disk.");
    puts("i am its tiny built-in ai: trained from scratch on os docs,");
    puts("shell help, ledger format and qpu12. limits are real.");
}
static int contains(const char*s,const char*w){ return strstr(s,w)!=NULL; }
static void suggest_cmd(const char*goal){
    const char *cmd=NULL,*why="";
    if(contains(goal,"ledger")&&contains(goal,"add")){cmd="ledger add <text>";why="append a hash-chained entry";}
    else if(contains(goal,"ledger")){cmd="ledger";why="show the hash-chained ledger";}
    else if(contains(goal,"memory")||contains(goal,"mem")){cmd="mem";why="memory report";}
    else if(contains(goal,"qpu")||contains(goal,"quantum")){cmd="run qpu12";why="grover search demo, logs to ledger";}
    else if(contains(goal,"program")||contains(goal,"list")){cmd="progs";why="list built-in programs";}
    else if(contains(goal,"run")){cmd="run <name>";why="run a program by name";}
    else if(contains(goal,"clear")){cmd="clear";why="clear the gui output window";}
    else if(contains(goal,"reboot")||contains(goal,"restart")){cmd="reboot";why="seal ledger, then reboot";}
    else if(contains(goal,"halt")||contains(goal,"stop")||contains(goal,"off")){cmd="halt";why="seal ledger, then halt";}
    else if(contains(goal,"version")){cmd="version";why="os version and build hash";}
    else if(contains(goal,"tick")||contains(goal,"time")||contains(goal,"bench")){cmd="ticks";why="timer and timestamp for benchmarking";}
    else if(contains(goal,"help")||contains(goal,"command")){cmd="help";why="list shell commands";}
    if(cmd) printf("try: %s  (%s)\n",cmd,why);
    else{
        char prompt[256],out[256];
        snprintf(prompt,sizeof prompt,"Q: how do i %.200s?\nA:",goal);
        ai_generate(&model,prompt,out,sizeof out,140,temperature,seed,1);
        printf("model suggestion:%s\n",out);
        puts("(tiny model guess - verify with help)");
    }
}
static int count_occ(const char*s,const char*w){
    int n=0; const char*p=s;
    while((p=strstr(p,w))!=NULL){n++;p+=strlen(w);}
    return n;
}
static void ledger_summary(const char*text){
    int entries=count_occ(text,"seq=");
    if(!entries){ entries=1; for(const char*p=text;*p;p++) if(*p=='\n') entries++; }
    printf("ledger summary: %d entries, boot=%d grover=%d program=%d seal/halt=%d\n",
           entries,count_occ(text,"BOOT"),count_occ(text,"GROVER"),
           count_occ(text,"PROGRAM"),count_occ(text,"SEAL")+count_occ(text,"HALT"));
    puts("chain validity needs the kernel verifier; i only count and classify.");
}
int main(int argc,char**argv){
    const char*path=argc>1?argv[1]:"weights.bin";
    FILE*f=fopen(path,"rb");
    if(!f){fprintf(stderr,"cannot open %s\n",path);return 1;}
    fseek(f,0,SEEK_END); long len=ftell(f); fseek(f,0,SEEK_SET);
    void*w=malloc(len); if(fread(w,1,len,f)!=(size_t)len){fclose(f);return 1;} fclose(f);
    size_t need=ai_scratch_floats(w,len);
    float*scratch=malloc(need*sizeof(float));
    int rc=ai_init(w,len,scratch,need,&model);
    if(rc){fprintf(stderr,"ai_init failed rc=%d\n",rc);return 1;}
    if(argc>2&&!strcmp(argv[2],"--bench")){
        char out[1024]; struct timespec a,b;
        clock_gettime(CLOCK_MONOTONIC,&a);
        int n=ai_generate(&model,"Q: what is the ledger?\nA:",out,sizeof out,200,0,42,0);
        clock_gettime(CLOCK_MONOTONIC,&b);
        double s=(b.tv_sec-a.tv_sec)+(b.tv_nsec-a.tv_nsec)/1e9;
        printf("bench bytes=%d seconds=%.3f bytes_per_sec=%.1f\n",n,s,n/s);
        printf("sample:%s\n",out);
        return 0;
    }
    printf("ai-core v2 ready: params=%d vocab=%d ctx=%d layers=%d (tiny model, honest limits)\n",
           model.nparams,model.vocab,model.ctx,model.layers);
    puts("ask a question, or /explain /cmd <goal> /ledger <lines> /seed n /temp x /quit");
    char line[4096];
    for(;;){
        fputs("ai> ",stdout); fflush(stdout);
        if(!fgets(line,sizeof line,stdin)) break;
        line[strcspn(line,"\r\n")]=0;
        if(!line[0]) continue;
        if(!strcmp(line,"/quit")) break;
        else if(!strcmp(line,"/explain")) explain();
        else if(!strncmp(line,"/cmd ",5)) suggest_cmd(line+5);
        else if(!strncmp(line,"/ledger ",8)) ledger_summary(line+8);
        else if(!strncmp(line,"/seed ",6)){seed=(uint32_t)strtoul(line+6,NULL,10);printf("seed=%u\n",seed);}
        else if(!strncmp(line,"/temp ",6)){temperature=strtof(line+6,NULL);printf("temp=%.2f\n",temperature);}
        else if(line[0]=='/') puts("unknown ai command, try /explain /cmd /ledger /seed /temp /quit");
        else{
            char prompt[512],out[512];
            int ll=strlen(line);
            snprintf(prompt,sizeof prompt,"Q: %.400s%s\nA:",line,(ll&&line[ll-1]=='?')?"":"?");
            ai_generate(&model,prompt,out,sizeof out,180,temperature,seed,1);
            char *nl=strchr(out,'\n'); if(nl)*nl=0;
            printf("%s\n",out[0]==' '?out+1:out);
        }
        puts("OK"); fflush(stdout);
    }
    return 0;
}
