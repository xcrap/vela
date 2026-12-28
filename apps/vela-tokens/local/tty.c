// Terminal adapter. The application owns the layout, controls and event loop.
#include "vela.h"
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

static struct termios saved;
static volatile sig_atomic_t active, interrupted, resized;
static const char *str(const char *s) { return vx_ok(s, strlen(s)).value; }

uint64_t vx_ext_attached(void) {
    const char *term = getenv("TERM");
    return isatty(0) && isatty(1) && (!term || strcmp(term,"dumb"));
}

static void output(const char *s, size_t n) {
    while (n) {
        ssize_t count = write(1, s, n);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) { interrupted = 1; break; }
        s += count;
        n -= count;
    }
}

void vx_ext_leave(void) {
    if (!active) return;
    active = 0;
    const char end[] = "\033[0m\033[?7h\033[?25h\033[?1049l";
    output(end, sizeof end - 1);
    tcsetattr(0, TCSAFLUSH, &saved);
}

static void notify(int sig) {
    if (sig == SIGWINCH) resized = 1;
    else interrupted = 1;
}

uint64_t vx_ext_enter(void) {
    if (!vx_ext_attached() || tcgetattr(0, &saved)) return 0;
    struct termios mode = saved;
    cfmakeraw(&mode);
    mode.c_oflag = saved.c_oflag;
    if (atexit(vx_ext_leave) != 0) return 0;
    signal(SIGWINCH, notify);
    signal(SIGINT, notify);
    signal(SIGTERM, notify);
    signal(SIGHUP, notify);
    signal(SIGPIPE, notify);
    if (tcsetattr(0, TCSAFLUSH, &mode)) return 0;
    active = 1;
    const char start[] = "\033[?1049h\033[?25l\033[?7l\033[2J\033[H";
    output(start, sizeof start - 1);
    return 1;
}

static struct winsize size(void) {
    struct winsize ws = {0};
    ioctl(1,TIOCGWINSZ,&ws);
    return ws;
}

uint64_t vx_ext_width(void) { return size().ws_col ?: 80; }
uint64_t vx_ext_height(void) { return size().ws_row ?: 24; }
const char *vx_ext_escape(void) { return str("\033"); }
uint64_t vx_ext_millis(void) { return clock_gettime_nsec_np(CLOCK_MONOTONIC) / 1000000; }

void vx_ext_draw(const char *frame) {
    output(frame, vx_len(frame));
}

static int read_key(int ms) {
    struct pollfd fd = { .fd=0, .events=POLLIN };
    unsigned char c;
    if (poll(&fd,1,ms) <= 0) return -1;
    return read(0,&c,1) == 1 ? c : 3;
}

const char *vx_ext_key(uint64_t wait) {
    if (interrupted) return str("quit");
    if (resized) { resized = 0; return str("resize"); }
    int ch = read_key((int)wait);
    if (ch == 3 || ch == 4 || ch == 26) return str("quit");
    if (ch == 13 || ch == 10) return str("enter");
    if (ch == 8 || ch == 127) return str("backspace");
    if (ch == 9) return str("tab");
    if (ch == 27) {
        int begin = read_key(18);
        if (begin != '[' && begin != 'O') return str("esc");
        int first = read_key(18), c = first;
        for (int i=0; i<20 && c>=32 && c<64; i++) c=read_key(18);
        if (c == 'A') return str("up");
        if (c == 'B') return str("down");
        if (c == 'C') return str("right");
        if (c == 'D') return str("left");
        if (c == 'Z') return str("backtab");
        if (c == 'H' || (c=='~' && first=='1')) return str("home");
        if (c == 'F' || (c=='~' && first=='4')) return str("end");
        if (c == '~' && first == '5') return str("pageup");
        if (c == '~' && first == '6') return str("pagedown");
        return str("");
    }
    if (ch < 32 || ch >= 127) return str("");
    return str((char[]){ch,0});
}

// Normalize ISO-8601 timestamps (including offsets) to the machine's local hour.
const char *vx_ext_dateHour(const char *stamp) {
    struct tm tm = {0}, local;
    char result[32];
    const char *tail = strptime(stamp, "%Y-%m-%dT%H:%M:%S", &tm);
    if (!tail) return str("Unknown");
    int year = tm.tm_year, month = tm.tm_mon, day = tm.tm_mday;
    time_t when = timegm(&tm);
    if (tm.tm_year!=year || tm.tm_mon!=month || tm.tm_mday!=day) return str("Unknown");
    if (*tail=='.') {
        tail++;
        while (*tail>='0' && *tail<='9') tail++;
    }
    if (*tail == '+' || *tail == '-') {
        int h, m, n = 0;
        if (sscanf(tail+1,"%2d:%2d%n",&h,&m,&n)!=2 || tail[1+n] ||
            h<0 || h>23 || m<0 || m>59) return str("Unknown");
        when -= (*tail=='+' ? 1 : -1) * (3600*h+60*m);
    } else if (*tail && strcmp(tail,"Z")) return str("Unknown");
    if (!localtime_r(&when,&local) || strftime(result,sizeof result,"%Y-%m-%d %H:00",&local)!=16)
        return str("Unknown");
    return str(result);
}

// Session display labels do not contain raw paths or client identifiers.
const char *vx_ext_shortId(const char *value) {
    uint64_t hash = UINT64_C(14695981039346656037);
    for (size_t i=0; i<vx_len(value); ++i) hash = (hash ^ (unsigned char)value[i])*1099511628211ULL;
    char id[17];
    snprintf(id, sizeof id, "%016llx", (unsigned long long)hash);
    return str(id);
}

uint64_t vx_ext_today(void) {
    time_t now = time(NULL);
    struct tm tm;
    if (!localtime_r(&now, &tm)) return 0;
    return (tm.tm_year + 1900)*10000 + (tm.tm_mon+1)*100 + tm.tm_mday;
}
