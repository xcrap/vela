// Native code exchanges reference-counted strings through vela.h. The
// standalone runtime copies owned results into its arena at the ABI boundary.
#define _GNU_SOURCE
#define VX_STANDALONE_ADAPTER
#include "vela.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#include "runtime/text.c"
#include "runtime/x86_values.c"

#ifdef VELA_SQLITE
#include "runtime/simd.h"
#include "runtime/encoding.c"
#include "../../packages/vela-sqlite/src/sqlite.c"

// Missing bindings and empty strings have different meanings. Avoid
// passing stack words for absent values across the standalone ABI.
typedef const char *Text;
#define SQL_ENTRY(mode) \
    vx_result vx_ext_sql_##mode##_2(Text p, Text q) \
        { return vx_sql(p, q, NULL, NULL, NULL, NULL, mode); } \
    vx_result vx_ext_sql_##mode##_3(Text p, Text q, Text a) \
        { return vx_sql(p, q, a, NULL, NULL, NULL, mode); } \
    vx_result vx_ext_sql_##mode##_4(Text p, Text q, Text a, Text b) \
        { return vx_sql(p, q, a, b, NULL, NULL, mode); } \
    vx_result vx_ext_sql_##mode##_5(Text p, Text q, Text a, Text b, Text c) \
        { return vx_sql(p, q, a, b, c, NULL, mode); } \
    vx_result vx_ext_sql_##mode##_6(Text p, Text q, Text a, Text b, Text c, Text d) \
        { return vx_sql(p, q, a, b, c, d, mode); }
SQL_ENTRY(0)
SQL_ENTRY(1)
SQL_ENTRY(2)
SQL_ENTRY(3)
#endif
