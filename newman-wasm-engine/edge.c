#include <stdint.h>
static uint8_t data[65536];
uint32_t buffer(void) { return (uint32_t)(uintptr_t)data; }
uint32_t crc32(uint32_t n) { if(n>sizeof data) return 0; uint32_t c=~0u; for(uint32_t i=0;i<n;i++){c^=data[i];for(int j=0;j<8;j++)c=(c>>1)^(0xedb88320u & (0u-(c&1u)));}return ~c; }
uint32_t runs(uint32_t n) { if(n>sizeof data||!n)return 0;uint32_t r=1;for(uint32_t i=1;i<n;i++)r+=data[i]!=data[i-1];return r; }
