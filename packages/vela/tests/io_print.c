// Loaded in front of libSystem by io_print.py. Calls to writev stop early or
// report EINTR in a fixed pattern, and each one is logged with its length.
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/uio.h>
#include <unistd.h>

static ssize_t shorter(int fd, const struct iovec *parts, int count) {
    static int turn;
    size_t total = 0, limit = (size_t)atoi(getenv("LIMIT"));
    for (int i = 0; i < count; i++) total += parts[i].iov_len;
    char line[32];
    int n = snprintf(line, sizeof line, "%d %zu\n", fd, total);
    write(atoi(getenv("LOG")), line, (size_t)n);
    if (++turn % 3 == 0) {
        errno = EINTR;
        return -1;
    }
    if (!limit || total <= limit) return writev(fd, parts, count);
    // Send only the first bytes, which may end inside either part.
    for (int i = 0; i < count; i++) {
        if (parts[i].iov_len) {
            size_t take = parts[i].iov_len < limit ? parts[i].iov_len : limit;
            return write(fd, parts[i].iov_base, take);
        }
    }
    return 0;
}

__attribute__((used, section("__DATA,__interpose"))) static struct {
    const void *now, *was;
} table[] = {{(const void *)shorter, (const void *)writev}};
