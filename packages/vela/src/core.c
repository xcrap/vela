// One translation unit lets Clang inline shared routines and generate assembly
// with unique local labels. Only the requested system packages are linked.
#ifdef VX_service
#define VX_full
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
#include "runtime/dict.c"
#include "runtime/vectors.c"
#include "runtime/lists.c"
#include "runtime/sort.c"
#include "runtime/encoding.c"
#include "runtime/scan.c"
#include "runtime/hex.c"
#include "runtime/search.c"
#include "runtime/progression.c"
#include "runtime/word_ops.c"
#include "../../vela-json/src/scan.c"
#if defined(VX_db) || defined(VX_dbserver) || defined(VX_full)
#include "../../vela-sqlite/src/sqlite.c"
#endif
#if defined(VX_server) || defined(VX_dbserver)
#define VX_SERVER_ONLY
#endif
#if defined(VX_web) || defined(VX_full) || defined(VX_SERVER_ONLY)
#include "../../vela-http/src/http.c"
#include "runtime/net.c"
#endif
