// Stream JSONL records. Skip uninteresting lines before allocating a Vela
// string and yield regularly even across long runs of unrelated records.
#include "vela.h"
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static FILE *input;
static uint64_t offset, state;
void vx_ext_endFile(void) {
    if (input) fclose(input);
    input = NULL;
    offset = 0;
}
uint64_t vx_ext_startFile(const char *path) {
    vx_ext_endFile();
    state = offset = 0;
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return 0;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || !(input = fdopen(fd, "r"))) {
        close(fd);
        return 0;
    }
    setvbuf(input, NULL, _IOFBF, 256*1024);
    return 1;
}
uint64_t vx_ext_fileBytes(void) { return offset; }
uint64_t vx_ext_fileState(void) { return state; }
static int matches(const char *line,size_t n,const char *pattern) {
    return vx_len(pattern) && memmem(line,n,pattern,vx_len(pattern));
}
const char *vx_ext_nextLine(const char *a,const char *b,const char *c) {
    uint64_t start = offset;
    size_t n;
    while (input && offset-start < 2*1024*1024) {
        const char *line = fgetln(input,&n);
        if (!line) { state = ferror(input) ? 2 : 1; break; }
        offset += n;
        if (!matches(line,n,a) && !matches(line,n,b) && !matches(line,n,c)) continue;
        vx_result row = vx_ok(line,n);
        if (!vx_len(row.error)) return row.value;
        // An invalid session must not put arbitrary bytes on the terminal.
        vx_release(row.error);
        state = 2;
        return row.value;
    }
    return vx_ok("",0).value;
}
