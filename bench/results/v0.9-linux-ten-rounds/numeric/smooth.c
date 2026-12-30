#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
typedef uint64_t u64;
extern u64 smooth(u64,u64) __asm__("vx_user.vela_smooth");
static u64 ref_smooth(u64 n, u64 seed) {
    double mean = 0;
    u64 checksum = 0;
    while (n--) {
        seed = 1664525 * seed + 1013904223;
        const double sample = (uint32_t)seed / 65536;
        mean += (sample - mean) / 8.0;
        checksum += (u64)(mean * 65536.0);
    }
    return checksum;
}

static u64 now(void){
    struct timespec t;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t)) abort();
    return 1000000000ULL*t.tv_sec+t.tv_nsec;
}
int main(int argc, char **argv){
    int round=atoi(argv[1]);
    const u64 seed=UINT64_C(0x82ad92c7)+(u64)(round+1)*UINT64_C(0x100008007);
    const u64 n=1000000+(round<0 ? 0 : (round*11+1)%64);
    u64 answer=ref_smooth(n,seed);
    if(smooth(n,seed)!=answer) return 1;
    if(round<0) return 0;
    u64 begin=now();
    for(int k=0;k<16;++k) if(smooth(n,seed)!=answer) return 2;
    u64 elapsed=now()-begin;
    printf("%" PRIu64 " %" PRIu64 "\n",answer,elapsed);
}
