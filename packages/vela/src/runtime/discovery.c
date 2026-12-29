// Deterministic depth-first file discovery. Keep one open descriptor
// per directory on the current path. Return an error if the process
// cannot descend, without exposing a partial list.
#include <dirent.h>
#include <sys/types.h>

typedef struct {
    char path[PATH_MAX];
    char *data;
    size_t used, capacity;
} vx_paths;

static void vx_path_add(vx_paths *out, size_t length) {
    if (memchr(out->path, '\n', length) || !vx_utf8(out->path, length)) return;
    if (out->used > PTRDIFF_MAX / 2 - length - 1) vx_oom();
    if (out->used + length + 1 > out->capacity) {
        out->capacity = (out->used + length + 1) * 2;
        out->data = realloc(out->data, out->capacity);
        if (!out->data) vx_oom();
    }
    if (out->used) out->data[out->used++] = '\n';
    memcpy(out->data + out->used, out->path, length);
    out->used += length;
}

typedef struct { char *name; int directory; } vx_dir_item;
static int vx_path_order(const void *a, const void *b) {
    return strcmp(((const vx_dir_item *)a)->name, ((const vx_dir_item *)b)->name);
}

typedef struct vx_ancestor {
    dev_t device;
    ino_t inode;
    const struct vx_ancestor *parent;
} vx_ancestor;

// The path buffer is only for output. Anchor each descent to the open
// parent, even if an entry is renamed or replaced after readdir.
static int vx_walk(vx_paths *out, size_t end, int parent, const char *name, const vx_ancestor *above) {
    int fd = openat(parent, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return errno;
    struct stat st;
    if (fstat(fd, &st)) { int error = errno; close(fd); return error; }
    for (const vx_ancestor *p = above; p; p = p->parent) {
        if (st.st_dev == p->device && st.st_ino == p->inode) { close(fd); return 0; }
    }
    vx_ancestor here = {st.st_dev, st.st_ino, above};
    DIR *dir = fdopendir(fd);
    if (!dir) { int error = errno; close(fd); return error; }
    vx_dir_item *entries = NULL;
    size_t count = 0, capacity = 0;
    int error = 0, checked = 0;
    for (;;) {
        errno = 0;
        struct dirent *e = readdir(dir);
        if (!e) { error = errno; break; }
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        int type = e->d_type;
        // Check search permission on the first name, even if the filesystem
        // supplies all types. A readable directory need not be searchable.
        if (!checked || type == DT_UNKNOWN) {
            if (fstatat(fd, e->d_name, &st, AT_SYMLINK_NOFOLLOW)) { error = errno; break; }
            checked = 1;
            type = S_ISDIR(st.st_mode) ? DT_DIR : S_ISREG(st.st_mode) ? DT_REG : DT_UNKNOWN;
        }
        if (type != DT_REG && type != DT_DIR) continue;
        if (count == capacity) {
            if (capacity > PTRDIFF_MAX / sizeof(*entries) / 2) vx_oom();
            capacity = capacity ? capacity * 2 : 16;
            entries = realloc(entries, capacity * sizeof(*entries));
            if (!entries) vx_oom();
        }
        char *copy = strdup(e->d_name);
        if (!copy) vx_oom();
        entries[count++] = (vx_dir_item){copy, type == DT_DIR};
    }
    if (count > 1) qsort(entries, count, sizeof(*entries), vx_path_order);
    if (end && out->path[end - 1] != '/') out->path[end++] = '/';
    for (size_t i = 0; i < count; ++i) {
        char *child = entries[i].name;
        if (!error) {
            size_t length = strlen(child);
            if (end + length >= PATH_MAX) error = ENAMETOOLONG;
            else {
                memcpy(out->path + end, child, length + 1);
                if (entries[i].directory) error = vx_walk(out, end + length, fd, child, &here);
                else vx_path_add(out, end + length);
            }
        }
        free(child);
    }
    free(entries);
    closedir(dir);
    return error;
}

static vx_result vx_files_at(int parent, const char *name, const char *path, int reject_link) {
    struct stat st;
    if (fstatat(parent, name, &st, AT_SYMLINK_NOFOLLOW)) return vx_io_error(path, errno);
    if (reject_link && S_ISLNK(st.st_mode)) return vx_error("refusing to follow a symbolic link");
    vx_paths out = {0};
    size_t length = strlen(path);
    if (length >= PATH_MAX) return vx_io_error(path, ENAMETOOLONG);
    memcpy(out.path, path, length + 1);
    int error = 0;
    if (S_ISDIR(st.st_mode)) error = vx_walk(&out, length, parent, name, NULL);
    else if (S_ISREG(st.st_mode)) vx_path_add(&out, length);
    vx_result result = error ? vx_io_error(path, error) : vx_ok(out.data, out.used);
    free(out.data);
    return result;
}

vx_result vx_files(const char *directory) {
    return vx_files_at(AT_FDCWD, directory, directory, 0);
}

// Parent directories need search permission, but listing their siblings is
// unnecessary. glibc exposes O_PATH as __O_PATH without _GNU_SOURCE.
#ifdef O_SEARCH
#define VX_DIR_SEARCH O_SEARCH
#elif defined(O_PATH)
#define VX_DIR_SEARCH O_PATH
#elif defined(__O_PATH)
#define VX_DIR_SEARCH __O_PATH
#else
#define VX_DIR_SEARCH O_RDONLY
#endif

// Pin every intermediate directory under the caller-selected root. A check
// followed by a walk of the full path would let a replaced link slip through.
vx_result vx_files_under(const char *root, const char *relative) {
    size_t base = vx_len(root), len = vx_len(relative);
    if (!base || !len || base > PATH_MAX || len > PATH_MAX || base + len + 2 > PATH_MAX)
        return vx_error("invalid discovery path");
    char path[PATH_MAX];
    memcpy(path, root, base);
    if (path[base-1] != '/') path[base++] = '/';
    int parent = AT_FDCWD;
    size_t start = 0, offset = 0;
    int inaccessible = 0;
    vx_result result;
    for (size_t i = 0; ; ++i) {
        if (i < len && relative[i] != '/') {
            path[base+i] = relative[i];
            continue;
        }
        size_t n = i-start;
        if (!n || (relative[start]=='.' && (n==1 || (n==2 && relative[start+1]=='.')))) {
            result = vx_error("expected a relative path without dot components");
            break;
        }
        path[base+i] = 0;
        if (inaccessible) {
            result = vx_io_error(path, inaccessible);
            break;
        }
        if (i == len) {
            result = vx_files_at(parent, path + offset, path, 1);
            break;
        }
        int next = openat(parent, path + offset, VX_DIR_SEARCH | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (next < 0) {
            int error = errno;
            struct stat st;
            if (fstatat(parent, path + offset, &st, AT_SYMLINK_NOFOLLOW)) {
                result = vx_io_error(path, error);
                break;
            }
            if (S_ISLNK(st.st_mode)) {
                result = vx_error("refusing to follow a symbolic link");
                break;
            }
            // The component exists. Report the first child we cannot reach.
            inaccessible = error;
        } else {
            if (parent != AT_FDCWD) close(parent);
            parent = next;
        }
        path[base+i] = '/';
        start = i+1;
        offset = base + start;
    }
    if (parent != AT_FDCWD) close(parent);
    return result;
}

#undef VX_DIR_SEARCH
