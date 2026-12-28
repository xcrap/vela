// Private completed reports, one per client. Fingerprint the entire ordered
// input set, since a duplicate in a different file can affect any one row.
#include "vela.h"
#include <CommonCrypto/CommonDigest.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define LIMIT (64 * 1024 * 1024)
typedef struct {
    unsigned char version[8], inputs[32], body[32];
} Header;
static Header expected;
static CC_SHA256_CTX hash;
static char file[48], temporary[80];
static int folder = -1;
static FILE *sink;

static void cleanup(void) {
    if (sink) fclose(sink);
    sink = NULL;
    if (folder != -1) {
        if (*temporary) unlinkat(folder, temporary, 0);
        close(folder);
    }
    folder = -1;
    temporary[0] = 0;
}

static int subdir(int parent, const char *path) {
    if (parent == -1) return -1;
    mkdirat(parent, path, 0700);
    int fd = openat(parent, path, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    close(parent);
    return fd;
}

uint64_t vx_ext_cacheOpen(const char *root, const char *name) {
    cleanup();
    if (strspn(name,"abcdefghijklmnopqrstuvwxyz") != vx_len(name) || vx_len(name)>24) return 0;
    int base = open(root, O_RDONLY|O_DIRECTORY|O_CLOEXEC);
    folder = subdir(subdir(base, ".cache"), "vela-tokens");
    struct stat st;
    if (folder == -1 || fstat(folder,&st) || st.st_uid!=getuid() || (st.st_mode&077)) {
        cleanup();
        return 0;
    }
    snprintf(file,sizeof file,"%s.v1",name);
    memcpy(expected.version,"VXUSAGE1",8);
    CC_SHA256_Init(&hash);
    CC_SHA256_Update(&hash,name,(CC_LONG)vx_len(name));
    const char *tz = getenv("TZ");
    if (tz) CC_SHA256_Update(&hash,tz,(CC_LONG)strlen(tz));
    if (!stat("/etc/localtime",&st)) {
        CC_SHA256_Update(&hash,&st.st_ino,sizeof st.st_ino);
        CC_SHA256_Update(&hash,&st.st_mtimespec,sizeof st.st_mtimespec);
    }
    return 1;
}

uint64_t vx_ext_cacheInclude(const char *path) {
    struct stat st;
    if (lstat(path,&st) || !S_ISREG(st.st_mode)) return 0;
    CC_SHA256_Update(&hash,path,(CC_LONG)vx_len(path)+1);
    CC_SHA256_Update(&hash,&st.st_dev,sizeof st.st_dev);
    CC_SHA256_Update(&hash,&st.st_ino,sizeof st.st_ino);
    CC_SHA256_Update(&hash,&st.st_size,sizeof st.st_size);
    CC_SHA256_Update(&hash,&st.st_mtimespec,sizeof st.st_mtimespec);
    CC_SHA256_Update(&hash,&st.st_ctimespec,sizeof st.st_ctimespec);
    return 1;
}

const char *vx_ext_cacheFetch(void) {
    CC_SHA256_Final(expected.inputs,&hash);
    int fd = openat(folder,file,O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    struct stat st;
    Header found;
    if (fd == -1) return vx_ok("",0).value;
    const char *result = NULL;
    if (!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_uid==getuid() && !(st.st_mode&077) &&
        st.st_size > (off_t)sizeof found && st.st_size <= LIMIT &&
        read(fd,&found,sizeof found) == sizeof found && !memcmp(&found,&expected,40)) {
        size_t length = st.st_size - sizeof found;
        char *data = malloc(length);
        unsigned char digest[32];
        if (data && read(fd,data,length)==(ssize_t)length &&
            !memcmp(CC_SHA256(data,(CC_LONG)length,digest),found.body,32)) {
            vx_result doc = vx_ok(data,length);
            result = doc.value;
            vx_release(doc.error);
        }
        free(data);
    }
    close(fd);
    return result ?: vx_ok("",0).value;
}

void vx_ext_cacheCreate(void) {
    CC_SHA256_Final(expected.inputs,&hash);
    char temp[80];
    snprintf(temp,sizeof temp,".%s-%08x",file,arc4random());
    int fd = openat(folder,temp,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    if (fd == -1) return;
    strlcpy(temporary,temp,sizeof temporary);
    sink = fdopen(fd, "wb");
    if (!sink) { close(fd); cleanup(); return; }
    CC_SHA256_Init(&hash);
    if (fwrite(&expected,sizeof expected,1,sink)!=1) cleanup();
}

void vx_ext_cacheAppend(const char *line) {
    if (!sink) return;
    size_t n = vx_len(line);
    if (n > LIMIT || fwrite(line,1,n,sink)!=n || ftell(sink) > LIMIT) { cleanup(); return; }
    CC_SHA256_Update(&hash,line,(CC_LONG)n);
}

void vx_ext_cacheClose(void) {
    if (sink) {
        CC_SHA256_Final(expected.body,&hash);
        int ready = !fseek(sink,0,SEEK_SET) && fwrite(&expected,sizeof expected,1,sink)==1;
        if (fclose(sink)) ready = 0;
        sink = NULL;
        if (ready && !renameat(folder,temporary,folder,file)) temporary[0] = 0;
    }
    cleanup();
}
