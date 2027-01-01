// Sample the program counter of a process from inside it.
//
// bench/darwin/pcprofile.py inserts this library into an ordinary command. A
// helper thread stops the main thread about 5,000 times per second and records
// where it is. This needs no debugger rights and no developer mode. Samples go
// straight to a mapped file, so a program that exits by system call keeps them.
#include <fcntl.h>
#include <mach/mach.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

enum { ROOM = 1 << 20 };

struct file {
    uint64_t slide;
    uint64_t used;
    uint64_t pc[ROOM];
};

static struct file *out;
static thread_act_t target;

static void *watch(void *unused) {
    (void)unused;
    uint32_t pause = 7;
    while (out->used < ROOM) {
        // Vary the interval so it cannot lock onto one pass of a loop.
        pause = pause * 1103515245u + 12345u;
        usleep(120 + (pause >> 16) % 120);
        arm_thread_state64_t state;
        mach_msg_type_number_t count = ARM_THREAD_STATE64_COUNT;
        if (thread_suspend(target) != KERN_SUCCESS) break;
        kern_return_t ok = thread_get_state(target, ARM_THREAD_STATE64, (thread_state_t)&state, &count);
        thread_resume(target);
        if (ok == KERN_SUCCESS) out->pc[out->used++] = arm_thread_state64_get_pc(state);
    }
    return NULL;
}

__attribute__((constructor)) static void start(void) {
    const char *path = getenv("PCSAMPLE_OUT");
    if (!path) return;
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd < 0 || ftruncate(fd, sizeof *out)) return;
    void *map = mmap(NULL, sizeof *out, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (map == MAP_FAILED) return;
    out = map;
    // An inserted library can come first in the list of images.
    for (uint32_t i = 0; i < _dyld_image_count(); i++)
        if (_dyld_get_image_header(i)->filetype == MH_EXECUTE)
            out->slide = (uint64_t)_dyld_get_image_vmaddr_slide(i);
    target = mach_thread_self();
    pthread_t thread;
    if (!pthread_create(&thread, NULL, watch, NULL)) pthread_detach(thread);
}
