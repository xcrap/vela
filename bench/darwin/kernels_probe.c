// Run chosen benchmark cases and report every outcome. Nothing is timed.
// The driver stops at its first mismatch and a crash says nothing about
// the case. This reuses its workload table and references as they are.
#define main driver_main
#include "../driver.c"
#undef main

typedef struct { const workload *work; int lang; u64 n, seed; } request;

static request requests[LEN(cases) * LANGS * 128];

int main(void) {
    char kernel[16], lang[16];
    u64 n, seed;
    size_t count = 0;
    // Read everything first. A crash must not lose track of the input.
    while (scanf("%15s %15s %" SCNu64 " %" SCNu64, kernel, lang, &n, &seed) == 4) {
        request r = {NULL, -1, n, seed};
        for (size_t i = 0; i < LEN(cases); i++)
            if (!strcmp(cases[i].name, kernel)) r.work = cases + i;
        for (int i = 0; i < LANGS; i++)
            if (!strcmp(names[i], lang)) r.lang = i;
        if (!r.work || r.lang < 0 || count == LEN(requests)) return 2;
        requests[count++] = r;
    }
    if (!feof(stdin)) return 2;
    // The last line names the case that was running if the process dies.
    setvbuf(stdout, NULL, _IOLBF, 0);
    for (size_t i = 0; i < count; i++) {
        const request r = requests[i];
        const u64 expected = r.work->reference(r.n, r.seed);
        puts("start");
        const u64 result = r.work->run[r.lang](r.n, r.seed);
        if (r.lang == BLOOD && blood_last_trap_code() != 0) {
            // The trap record may outlive this call. Use a new process.
            printf("trap %d\n", blood_last_trap_code());
            return 3;
        }
        if (result == expected) puts("ok");
        else printf("wrong %" PRIu64 " %" PRIu64 "\n", result, expected);
    }
    return 0;
}
