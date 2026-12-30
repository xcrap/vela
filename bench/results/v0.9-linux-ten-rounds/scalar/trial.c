#define main original_main
#include "driver.c"
#undef main

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    const workload *w = NULL;
    for (size_t j=0; j<LEN(cases); ++j)
        if (!strcmp(cases[j].name,argv[1])) w=&cases[j];
    if (!w) return 2;
    unsigned round = strtoul(argv[2], NULL, 10), calls = strtoul(argv[3], NULL, 10);
    u64 seed = UINT64_C(0x82ad92c7) + (u64)(round + 1) * UINT64_C(0x100008007);
    u64 n = w->steps + (round * 11 + 1) % 64;
    u64 expected = w->reference(n,seed);
    // Warm up outside the sample. Exclude startup and reference computation.
    check(w, VELA, n, seed, w->run[VELA](n,seed), expected);
    if (!calls) return 0;
    u64 start = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID);
    for (unsigned j=0; j<calls; ++j)
        check(w, VELA, n, seed, w->run[VELA](n,seed), expected);
    u64 cpu = clock_gettime_nsec_np(CLOCK_THREAD_CPUTIME_ID)-start;
    printf("%" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n", n, seed, expected, cpu);
    return 0;
}
