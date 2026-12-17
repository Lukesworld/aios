/* AIOS v1 common header — from-scratch kernel, freestanding C17. */
#ifndef K_H
#define K_H
typedef unsigned char u8; typedef unsigned short u16;
typedef unsigned int u32; typedef unsigned long u64;
typedef long i64; typedef int i32;
static inline void outb(u16 p,u8 v){__asm__ volatile("outb %0,%1"::"a"(v),"Nd"(p));}
static inline u8 inb(u16 p){u8 v;__asm__ volatile("inb %1,%0":"=a"(v):"Nd"(p));return v;}
static inline void outw(u16 p,u16 v){__asm__ volatile("outw %0,%1"::"a"(v),"Nd"(p));}
static inline u16 inw(u16 p){u16 v;__asm__ volatile("inw %1,%0":"=a"(v):"Nd"(p));return v;}
static inline void outl(u16 p,u32 v){__asm__ volatile("outl %0,%1"::"a"(v),"Nd"(p));}
static inline u32 inl(u16 p){u32 v;__asm__ volatile("inl %1,%0":"=a"(v):"Nd"(p));return v;}
static inline u64 rdtsc(void){u32 lo,hi;__asm__ volatile("rdtsc":"=a"(lo),"=d"(hi));return ((u64)hi<<32)|lo;}
int slen(const char*s); int seq(const char*a,const char*b);
int starts(const char*s,const char*p); void scopy(char*d,const char*s,int max);
void smemset(void*d,int v,u64 n); void smemcpy(void*d,const void*s,u64 n);
int atoi_k(const char*s);
void serial_init(void); void serial_putc(char c);
int serial_ready(void); char serial_getc(void);
void print(const char*s); void print_u64(u64 v); void print_i64(i64 v);
void print_hex(u64 v,int digits); void print_ip(u32 ip);
void sha256(const u8*data,int len,u8 out[32]);
/* ledger */
#define LEDGER_MAX 128
struct entry{u32 seq;u64 tsc;char actor[16];char op[64];u8 prev[32];u8 hash[32];};
extern struct entry ledger[LEDGER_MAX]; extern int ledger_n; extern u64 session_id;
void ledger_add(const char*actor,const char*op);
void ledger_export(void); void ledger_persist_hook(void);
/* memory */
void heap_init(void); void*kmalloc(u64 n); void kfree(void*p);
u64 frame_alloc(void); void frame_free(u64 a);
extern u64 frames_used, heap_used;
#define HEAP_SIZE 0x1000000ULL
/* interrupts / input */
extern volatile u64 ticks;
extern char kbd_buf[128]; extern volatile int kbd_head,kbd_tail;
extern int mouse_x,mouse_y,mouse_btn,mouse_clicked,mouse_released,mouse_click_x,mouse_click_y;
void idt_init(void); void pic_init(void); void mouse_init(void);
void delay_ticks(u64 n);
/* GUI */
extern int FBW,FBH,fb_ok,gui_dirty,gui_cursor_dirty,focus_win;
#define NWIN 15
/* windows: 0 term 1 browser 2 editor 3 files 4 qpu 5 ledger 6 ai 7 settings 8 about 9 photos 10 video */
struct win{int x,y,w,h;const char*title;int open;int minimized;};
extern struct win wins[NWIN];
void gui_init(void); void gui_draw(void); void gui_click_check(void); void gui_cursor_redraw(void);
void gui_open_app(int i); void gui_desktop(void);
void gui_maximise_focus(void); void gui_snap_focus(int side);
void gui_notify(const char*title,const char*body);
void gui_show_welcome(void); void gui_dismiss_welcome(void);
void gui_toggle_palette(void); void gui_palette_set_query(const char*q);
int gui_key(int c);
extern int gui_kb_open,gui_kb_x,gui_kb_y,gui_kb_w,gui_kb_h;
void gui_keyboard_set(int open);void gui_keyboard_toggle(void);
void gui_keyboard_move(int x,int y);void gui_keyboard_resize(int w,int h);
extern int gui_palette_open, gui_welcome_open;
void gui_line(const char*s); void ai_line(const char*s);
void browser_line(const char*s); void browser_clear(void);
extern char shell_cmd_buf[160];extern int shell_cmd_pos;
extern char editor_buf[12][64]; extern int editor_lines,editor_pos;
extern char browser_url[96]; extern char net_status_line[96];
extern char train_status_line[96]; extern char ai_status_line[96];
extern int gui_theme,gui_accent;
extern float train_loss_hist[40]; extern int train_loss_n;
/* disk / persistence (disk.c) */
extern int disk_ok; extern u32 disk_sectors; extern u32 boot_count;
int disk_init(void); int disk_read(u32 lba,u32 count,void*buf);
int disk_write(u32 lba,u32 count,const void*buf);
void state_load(void); void state_save_super(void);
void state_save_ledger_entry(int idx); void state_save_weights(void);
void state_save_editor(void); void state_save_program(void);
extern int weights_loaded; extern int program_loaded;
/* filesystem on state disk (disk.c) */
struct fs_entry{char name[32];u32 size;u32 start;u8 type;u8 used;};
extern struct fs_entry fs_entries[64];extern int fs_n;
void fs_load(void);int fs_write(const char*name,const void*data,int len,int type);
int fs_read(const char*name,void*buf,int cap);int fs_delete(const char*name);
int fs_mkdir(const char*name);struct fs_entry*fs_find(const char*name);
/* user program (kernel.c) */
extern u8 user_prog[512]; extern int user_prog_len; extern char user_prog_name[32];
/* network (net.c) */
extern int net_ok, net_enabled; extern u8 mac_addr[6];
extern u32 my_ip, gw_ip, dns_ip, netmask_ip;
int net_init(void); void net_poll(void);
int net_dhcp(void); int net_ping(u32 ip,int count);
int net_dns(const char*name,u32*out);
int net_http(u32 ip,u16 port,const char*host,const char*path);
int parse_ip(const char*s,u32*out);
extern u32 proxy_ip;extern u16 proxy_port;
extern char http_status_line[128]; extern int http_bytes; extern char http_snippet[256];
/* media (media.c): BMP/PNG/JPEG decoders + MJPEG video */
extern int media_w,media_h;extern char media_info[128];extern char media_name[64];
u32*media_pixels(void);
int media_decode(const u8*d,int len);
int media_load_embedded_photo(void);int media_load_file(const char*name);
extern int video_w,video_h,video_fps,video_frames;
int video_load_embedded(void);int video_load_file(const char*name);
int video_decode_frame(int idx);
extern int gui_wallpaper_photo;
void gui_photo_show(const char*name);
void gui_video_control(int action,int arg);
void gui_set_wallpaper_photo(int on);
/* AI (ai.c) */
void ai_init_all(void); void ai_ask(const char*msg);
void ai_train(int steps); void ai_gen(const char*seed);
extern int train_steps_done; extern float train_loss_first,train_loss_last;
float kexpf(float x); float ktanhf(float x); float klogf(float x);
#endif

int httpd_serve_cmd(int port);
void gui_games_key(int c);

int iso_load_weights(u8*buf,int cap);
