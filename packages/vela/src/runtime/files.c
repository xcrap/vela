#ifdef __linux__
// glibc passes argc and argv to main. Store the borrowed process arguments
// for the same lifetime as Darwin's _NSGetArgc and _NSGetArgv results.
static int vx_argc;
static char **vx_argv;
extern int vx_linux_entry(void);
int main(int argc, char **argv) {
    vx_argc = argc;
    vx_argv = argv;
    return vx_linux_entry();
}
#else
#include <crt_externs.h>
#endif
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

const char *vx_arg(uint64_t index) {
#ifdef __linux__
    if (index >= (uint64_t)vx_argc) return VX_EMPTY;
    const char *s = vx_argv[index];
#else
    if (index >= (uint64_t)*_NSGetArgc()) return VX_EMPTY;
    const char *s = (*_NSGetArgv())[index];
#endif
    size_t n = strlen(s);
    if (!vx_utf8(s, n)) vx_fail("argument is not UTF-8");
    return vx_copy(s, n);
}

static vx_result vx_io_error(const char *path, int code) {
    char msg[1024];
    snprintf(msg, sizeof msg, "%s: %s", path, strerror(code ? code : EIO));
    return vx_error(msg);
}

vx_result vx_read_blob(const char *path) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return vx_io_error(path, errno);
    struct stat st;
    size_t cap = 8192;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size > 0) {
        if (st.st_size > PTRDIFF_MAX - 18) {
            close(fd);
            return vx_error("file is too large");
        }
        cap = (size_t)st.st_size + 1;
    }
    char *data = vx_alloc(cap);
    size_t n = 0;
    // Read straight into the eventual Blob. Treat stat as a sizing hint,
    // allowing short reads, streams, and files that change while open.
    for (;;) {
        size_t room = cap - n;
        ssize_t count = read(fd, data + n, room > INT_MAX ? INT_MAX : room);
        if (count < 0) {
            if (errno == EINTR) continue;
            int code = errno;
            free(data - 16);
            close(fd);
            return vx_io_error(path, code);
        }
        if (!count) break;
        n += (size_t)count;
        if (n == cap) {
            if (cap > (PTRDIFF_MAX - 17) / 2) vx_oom();
            cap *= 2;
            char *block = realloc(data - 16, cap + 17);
            if (!block) vx_oom();
            data = block + 16;
        }
    }
    close(fd);
    ((uint64_t *)data)[-1] = n;
    data[n] = 0;
    return (vx_result){ data, VX_EMPTY };
}

vx_result vx_read_file(const char *path) {
    vx_result result = vx_read_blob(path);
    if (!*result.error && !vx_utf8(result.value, vx_len(result.value))) {
        vx_release(result.value);
        return vx_error("expected NUL-free UTF-8 text");
    }
    return result;
}

vx_result vx_write_file(const char *path, const char *data) {
    FILE *f = fopen(path, "wb");
    if (!f) return vx_io_error(path, errno);
    size_t n = vx_len(data);
    int status = fwrite(data, 1, n, f) == n ? 0 : (errno ? errno : EIO);
    if (fclose(f) && !status) status = errno;
    if (status) return vx_io_error(path, status);
    return (vx_result){ VX_EMPTY, VX_EMPTY };
}

#include <fts.h>
#include <sys/types.h>

const char *vx_home(void) {
    const char *path = getenv("HOME");
    if (!path || !vx_utf8(path, strlen(path))) return VX_EMPTY;
    return vx_copy(path, strlen(path));
}

static int vx_path_order(const FTSENT **a, const FTSENT **b) {
    return strcmp((*a)->fts_name, (*b)->fts_name);
}

// Deterministic depth-first traversal. Never descend through directory links.
// Newline is the record separator, so omit names that cannot be represented.
vx_result vx_files(const char *directory) {
    char *roots[] = { (char *)directory, NULL };
    FTS *tree = fts_open(roots, FTS_PHYSICAL | FTS_NOCHDIR, vx_path_order);
    if (!tree) return vx_io_error(directory, errno);
    char *buf = NULL;
    size_t used = 0, cap = 0;
    int error = 0;
    for (;;) {
        errno = 0;
        FTSENT *e = fts_read(tree);
        if (!e) { error = errno; break; }
        if (e->fts_info == FTS_DNR || e->fts_info == FTS_ERR || e->fts_info == FTS_NS) {
            error = e->fts_errno ? e->fts_errno : EIO;
            break;
        }
        if (e->fts_info != FTS_F || strchr(e->fts_path, '\n') || !vx_utf8(e->fts_path, e->fts_pathlen)) continue;
        size_t len = e->fts_pathlen;
        if (used > PTRDIFF_MAX / 2 - len - 1) vx_oom();
        if (used + len + 1 > cap) {
            cap = (used + len + 1) * 2;
            buf = realloc(buf, cap);
            if (!buf) vx_oom();
        }
        if (used) buf[used++] = '\n';
        memcpy(buf + used, e->fts_path, len);
        used += len;
    }
    fts_close(tree);
    vx_result result = error ? vx_io_error(directory, error) : vx_ok(buf, used);
    free(buf);
    return result;
}

// Inspect only the requested subtree. Reject links and parent components
// between the caller-selected root and its descendant before the physical walk.
vx_result vx_files_under(const char *root, const char *relative) {
    size_t base = vx_len(root), len = vx_len(relative);
    if (!base || !len || base > PATH_MAX || len > PATH_MAX || base + len + 2 > PATH_MAX)
        return vx_error("invalid discovery path");
    char path[PATH_MAX];
    memcpy(path, root, base);
    if (path[base-1] != '/') path[base++] = '/';
    size_t start = 0;
    for (size_t i = 0; i <= len; ++i) {
        if (relative[i] != '/' && i < len) {
            path[base+i] = relative[i];
            continue;
        }
        size_t n = i-start;
        if (!n || (relative[start]=='.' && (n==1 || (n==2 && relative[start+1]=='.'))))
            return vx_error("expected a relative path without dot components");
        path[base+i] = 0;
        struct stat st;
        if (lstat(path, &st) < 0) return vx_io_error(path, errno);
        if (S_ISLNK(st.st_mode)) return vx_error("refusing to follow a symbolic link");
        if (i < len) path[base+i] = '/';
        start = i+1;
    }
    return vx_files(path);
}
