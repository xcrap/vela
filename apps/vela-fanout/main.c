#include <arpa/inet.h>
#include <errno.h>
#include <inttypes.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    char *end;
    long port = strtol(argv[1], &end, 10);
    if (*end || port < 1 || port > 65535) return 1;
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(port),
                               .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    struct pollfd fds[4];
    uint64_t sizes[4] = {0}, sums[4] = {0};
    for (int i = 0; i < 4; ++i) {
        fds[i] = (struct pollfd){socket(AF_INET, SOCK_STREAM, 0), POLLIN, 0};
        if (fds[i].fd < 0 || connect(fds[i].fd, (struct sockaddr *)&addr, sizeof addr)) return 1;
    }
    uint8_t bytes[65536];
    int pending = 4;
    while (pending) {
        if (poll(fds, 4, 5000) <= 0) return 1;
        for (int i = 0; i < 4; ++i) {
            if (!fds[i].revents) continue;
            ssize_t n = recv(fds[i].fd, bytes, sizeof bytes, MSG_DONTWAIT);
            if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (n < 0) return 1;
            if (!n) {
                printf("bytes %" PRIu64 "\nsum %" PRIu64 "\n", sizes[i], sums[i]);
                close(fds[i].fd);
                fds[i].fd = -1;
                --pending;
                continue;
            }
            sizes[i] += n;
            for (ssize_t j = 0; j < n; ++j) sums[i] += bytes[j];
        }
    }
    return 0;
}
