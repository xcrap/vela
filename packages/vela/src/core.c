// One translation unit lets Clang inline shared routines and generate assembly
// with unique local labels. Only the requested system packages are linked.
#include "vela.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#include "runtime/text.c"
#include "runtime/blob.c"
#include "runtime/files.c"
#include "runtime/discovery.c"
#include "runtime/dict.c"
#include "runtime/vectors.c"
#include "runtime/lists.c"
#include "runtime/sort.c"
#include "runtime/encoding.c"
#include "runtime/scan.c"
#include "runtime/equality.c"
#include "runtime/varint.c"
#include "runtime/hex.c"
#include "runtime/search.c"
#include "runtime/progression.c"
#include "runtime/word_ops.c"
#include "runtime/bitsets.c"
#include "../../vela-json/src/scan.c"
#if defined(VX_db) || defined(VX_dbserver)
#include "../../vela-sqlite/src/sqlite.c"
#endif
#if defined(VX_server) || defined(VX_dbserver)
#include <unistd.h>
#include <fcntl.h>
#include "runtime/net.c"
#else
// A native adapter object can include both query and watch functions.
// Programs with no net calls have no live Socket but still need to resolve
// that object's watch reference, even when dead stripping is disabled.
vx_count vx_net_watch_fd(vx_socket *slot, int fd) {
    (void)slot;
    (void)fd;
    return (vx_count){0, vx_error("socket runtime unavailable").error};
}
#endif
