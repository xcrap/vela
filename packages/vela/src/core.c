// One translation unit lets Clang inline shared routines and generate assembly
// with unique local labels. Only the requested system packages are linked.
#if defined(__linux__) && defined(__x86_64__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif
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
#endif
#if defined(__linux__) && defined(__x86_64__)
#include "runtime/x86_values.c"
#include "runtime/x86_host.c"
#include "runtime/x86_sockets.c"
#endif
