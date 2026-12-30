// Standalone Apple Silicon SQLite adapter. The caller freezes all strings
// before entry. Each argument points to NUL-terminated bytes with the byte
// length at -8. Return a managed string in x0 or an error string in x1.
// The caller turns that pair into an ordinary Vela Result.
.section __TEXT,__const
Lsql_path:       .asciz "expected SQLite database path"
Lsql_open:       .asciz "could not open SQLite database"
Lsql_one:        .asciz "expected one SQL statement"
Lsql_count:      .asciz "SQLite binding count mismatch"
Lsql_readonly:   .asciz "expected a final read-only query"
Lsql_usequery:   .asciz "use sqlite.query for statements that return rows"
Lsql_size:       .asciz "SQLite result too large"
Lsql_unexpected: .asciz "unexpected row"
Lsql_encode:     .asciz "cannot encode SQLite row as JSON"
Lsql_txn:        .asciz "SQLite batch left a transaction open"
Lsql_fallback:   .asciz "operation failed"
Lsql_pragma:     .asciz "PRAGMA main.cache_size=-64"
Lsql_file:       .asciz "file:"
Lsql_main:       .asciz "main"
Lsql_spaces:     .asciz " \r\n\t"
Lsql_decimal:    .asciz "%!.17g"
Lsql_int:        .asciz "%lld"
Lsql_null:       .asciz "null"
Lsql_hex:        .ascii "0123456789abcdef"

.text
.p2align 2
.macro sql_address reg, symbol
    adrp \reg, \symbol@PAGE
    add \reg, \reg, \symbol@PAGEOFF
.endm
.macro sql_char byte
    mov x0, x21
    mov w1, #1
    mov w2, #\byte
    bl _sqlite3_str_appendchar
.endm
.macro sql_error message
    sql_address x0, \message
    b Lsql_fail
.endm

// x0..x5 = path, SQL, optional bindings. x6 = total arity, x7 = mode.
// x19 = database, x20 = statement, x21 = JSON builder, x22 = mode.
// x23 = statement tail, x24 = binding cursor, x25 = remaining count.
// The first two stack slots are outgoing Darwin variadic arguments.
vx_sql:
    sub sp, sp, #208
    stp x29, x30, [sp, #16]
    add x29, sp, #16
    stp x19, x20, [sp, #32]
    stp x21, x22, [sp, #48]
    stp x23, x24, [sp, #64]
    stp x25, x26, [sp, #80]
    stp x27, x28, [sp, #96]
    stp x0, x1, [sp, #112]
    stp x2, x3, [sp, #128]
    stp x4, x5, [sp, #144]
    stp xzr, xzr, [sp, #160]          // db and statement
    str xzr, [sp, #192]               // scan read-ahead state
    mov x19, #0
    mov x20, #0
    mov x21, #0
    mov x22, x7
    mov x23, x1
    add x24, sp, #128
    sub x25, x6, #2
    ldrb w9, [x0]
    cbnz w9, Lsql_connect
    sql_error Lsql_path

Lsql_connect:
    // Open one NOMUTEX handle per synchronous call. Exec and batch can
    // create a database. Query and scan must open an existing one.
    add x1, sp, #160
    mov w2, #0x8006
    tbz w22, #0, 1f
    mov w2, #0x8001
    cmp w22, #3
    b.ne 1f
    orr w2, w2, #0x40000               // SQLITE_OPEN_PRIVATECACHE
1:  mov x3, #0
    bl _sqlite3_open_v2
    ldr x19, [sp, #160]
    cbnz w0, Lsql_dberr
    mov x0, x19
    mov w1, #2000
    bl _sqlite3_busy_timeout
    // Disable statement profiling where supported. Older SQLite versions
    // return SQLITE_ERROR for this optional setting and keep their default.
    mov x0, x19
    mov w1, #1018                      // SQLITE_DBCONFIG_STMT_SCANSTATUS
    stp xzr, xzr, [sp]
    bl _sqlite3_db_config
    cmp w22, #3
    b.ne Lsql_prepare
    ldr x0, [sp, #112]
    sql_address x1, Lsql_file
    mov x2, #5
    bl _strncmp
    cbz w0, Lsql_prepare               // URI may select shared caching
    mov x0, x19
    bl Lsql_ahead
    str x0, [sp, #192]
    mov x0, x19
    sql_address x1, Lsql_pragma
    mov x2, #0
    mov x3, #0
    mov x4, #0
    bl _sqlite3_exec
    cbnz w0, Lsql_dberr

Lsql_prepare:
    // Let SQLite locate boundaries, including quoted semicolons and
    // trigger bodies. Only batches can have another statement in the tail.
    mov x0, x19
    mov x1, x23
    mov w2, #-1
    add x3, sp, #168
    add x4, sp, #176
    bl _sqlite3_prepare_v2
    ldr x20, [sp, #168]
    cbnz w0, Lsql_dberr
    cbz x20, Lsql_badone
    ldr x23, [sp, #176]
    mov x0, x23
    sql_address x1, Lsql_spaces
    bl _strspn
    add x23, x23, x0
    ldrb w9, [x23]
    cbz w9, Lsql_bindings
    cmp w22, #2
    b.eq Lsql_bindings
Lsql_badone:
    sql_error Lsql_one

Lsql_bindings:
    mov x0, x20
    bl _sqlite3_bind_parameter_count
    mov w26, w0
    subs w25, w25, w26
    b.lo Lsql_badcount
    b.eq 1f
    ldrb w9, [x23]
    cbnz w9, 1f
Lsql_badcount:
    sql_error Lsql_count
1:  mov w27, #0
Lsql_bind:
    cmp w27, w26
    b.eq Lsql_columns
    add w27, w27, #1
    mov x0, x20
    mov w1, w27
    ldr x2, [x24], #8
    ldur x3, [x2, #-8]
    mov x4, #0                         // SQLITE_STATIC until finalize
    mov w5, #1                         // SQLITE_UTF8
    bl _sqlite3_bind_text64
    cbnz w0, Lsql_dberr
    b Lsql_bind

Lsql_columns:
    mov x0, x20
    bl _sqlite3_column_count
    cbnz w0, Lsql_has_columns
    tbz w22, #0, Lsql_step
    b Lsql_badquery
Lsql_has_columns:
    cbnz w22, 1f
    sql_error Lsql_usequery
1:  ldrb w9, [x23]
    cbnz w9, Lsql_badquery
    mov x0, x20
    bl _sqlite3_stmt_readonly
    cbnz w0, Lsql_query
Lsql_badquery:
    sql_error Lsql_readonly

Lsql_query:
    mov x0, x19
    mov w1, #0                         // SQLITE_LIMIT_LENGTH
    mov w2, #-1
    bl _sqlite3_limit
    cmp w0, #3                         // [] plus terminating NUL
    b.lt Lsql_large
    str w0, [sp, #184]
    str wzr, [sp, #188]                // any rows yet?
    mov x0, x19
    bl _sqlite3_str_new
    mov x21, x0
    sql_char 91
Lsql_step:
    mov x0, x20
    bl _sqlite3_step
    cmp w0, #101                       // SQLITE_DONE
    b.eq Lsql_finalize
    cmp w0, #100                       // SQLITE_ROW
    b.ne Lsql_dberr
    cbnz x21, Lsql_row
    sql_error Lsql_unexpected
Lsql_row:
    ldr w9, [sp, #188]
    cbz w9, 1f
    sql_char 44
1:  // SQLite can reprepare a statement during the first step.
    mov x0, x20
    bl _sqlite3_column_count
    cmp w0, #0
    b.le Lsql_badrow
    mov w26, w0
    str w26, [sp, #188]
    mov w27, #0
    sql_char 123
Lsql_column:
    mov x0, x20
    mov w1, w27
    bl _sqlite3_column_name
    cbz x0, Lsql_badrow
    mov x28, x0
    bl _strlen
    mov x2, x0
    mov x1, x28
    bl Lsql_quote
    cbz w0, Lsql_badrow
    sql_char 58
    mov x0, x20
    mov w1, w27
    bl _sqlite3_column_type
    mov w9, w0
    mov x0, x20
    mov w1, w27
    cmp w9, #1
    b.eq Lsql_integer
    cmp w9, #2
    b.eq Lsql_float
    cmp w9, #3
    b.eq Lsql_text
    cmp w9, #5
    b.ne Lsql_badrow                   // BLOBs have no JSON representation
    mov x0, x21
    sql_address x1, Lsql_null
    mov w2, #4
    bl _sqlite3_str_append
    b Lsql_next
Lsql_integer:
    bl _sqlite3_column_int64
    str x0, [sp]                       // Apple variadic arguments use the stack
    mov x0, x21
    sql_address x1, Lsql_int
    bl _sqlite3_str_appendf
    b Lsql_next
Lsql_float:
    bl _sqlite3_column_double
    fmov x9, d0
    ubfx x10, x9, #52, #11
    cmp x10, #2047
    b.eq Lsql_badrow
    str x9, [sp]
    mov x0, x21
    sql_address x1, Lsql_decimal
    bl _sqlite3_str_appendf
    b Lsql_next
Lsql_text:
    bl _sqlite3_column_text
    cbz x0, Lsql_badrow
    mov x28, x0
    mov x0, x20
    mov w1, w27
    bl _sqlite3_column_bytes
    mov w2, w0
    mov x1, x28
    bl Lsql_quote
    cbz w0, Lsql_badrow
Lsql_next:
    add w27, w27, #1
    cmp w27, w26
    b.hs 1f
    sql_char 44
    b Lsql_column
1:  sql_char 125
    mov x0, x21
    bl _sqlite3_str_errcode
    cbz w0, Lsql_step
Lsql_badrow:
    sql_error Lsql_encode

Lsql_finalize:
    mov x0, x20
    bl _sqlite3_finalize
    mov x20, #0
    cbnz w0, Lsql_dberr
    ldrb w9, [x23]
    cbnz w9, Lsql_prepare
    cmp w22, #2
    b.ne Lsql_result
    mov x0, x19
    bl _sqlite3_get_autocommit
    cbnz w0, Lsql_result
    sql_error Lsql_txn
Lsql_result:
    cbnz x21, Lsql_finish
    bl vc_empty
    b Lsql_success
Lsql_finish:
    sql_char 93
    mov x0, x21
    bl _sqlite3_str_length
    ldr w9, [sp, #184]
    cmp w0, w9
    b.hs Lsql_large
    mov w28, w0
    mov x0, x21
    bl _sqlite3_str_value
    cbz x0, Lsql_large
    mov x1, x0
    mov x2, x28
    bl .Kstring
Lsql_success:
    mov x27, x0
    mov x28, #0
    b Lsql_done

Lsql_large:
    sql_error Lsql_size
Lsql_dberr:
    cbnz x19, 1f
    sql_error Lsql_open
1:  mov x0, x19
    bl _sqlite3_errmsg
Lsql_fail:
    cbz x0, Lsql_default
    mov x28, x0
    bl _strlen
    cbz x0, Lsql_default
    mov x2, x0
    mov x1, x28
    bl Lsql_utf8
    cbnz w0, 1f
Lsql_default:
    sql_address x1, Lsql_fallback
    mov x2, #16
1:  bl .Kstring
    mov x28, x0
    mov x27, #0
Lsql_done:
    // Copy results and errors before destroying any borrowed SQLite data.
    // Closing a handle with an unfinished transaction rolls it back.
    cbz x21, 1f
    mov x0, x21
    bl _sqlite3_str_finish
    bl _sqlite3_free
1:  mov x0, x20
    bl _sqlite3_finalize
    mov x0, x19
    bl _sqlite3_close
    cbnz w0, 2f
    ldr x0, [sp, #192]
    bl _free
2:  mov x0, x27
    mov x1, x28
    ldp x19, x20, [sp, #32]
    ldp x21, x22, [sp, #48]
    ldp x23, x24, [sp, #64]
    ldp x25, x26, [sp, #80]
    ldp x27, x28, [sp, #96]
    ldp x29, x30, [sp, #16]
    add sp, sp, #208
    ret

// Check a borrowed span without allocating a temporary string. Keep x1/x2
// intact. Reject NUL, overlong encodings, surrogates and non-scalars.
Lsql_utf8:
    mov x9, x1
    add x10, x1, x2
Lsql_lead:
    cmp x9, x10
    b.eq Lsql_valid
    ldrb w11, [x9], #1
    cbz w11, Lsql_invalid
    cmp w11, #128
    b.lo Lsql_lead
    cmp w11, #194
    b.lo Lsql_invalid
    cmp w11, #244
    b.hi Lsql_invalid
    mov x12, #1
    cmp w11, #224
    b.lo Lsql_continuation
    cmp x9, x10
    b.eq Lsql_invalid
    ldrb w13, [x9]
    mov x12, #2
    cmp w11, #224
    b.ne 1f
    cmp w13, #160
    b.lo Lsql_invalid
1:  cmp w11, #237
    b.ne 2f
    cmp w13, #160
    b.hs Lsql_invalid
2:  cmp w11, #240
    b.lo Lsql_continuation
    mov x12, #3
    b.ne 3f
    cmp w13, #144
    b.lo Lsql_invalid
3:  cmp w11, #244
    b.ne Lsql_continuation
    cmp w13, #144
    b.hs Lsql_invalid
Lsql_continuation:
    cmp x9, x10
    b.eq Lsql_invalid
    ldrb w13, [x9], #1
    sub w13, w13, #128
    cmp w13, #64
    b.hs Lsql_invalid
    subs x12, x12, #1
    b.ne Lsql_continuation
    b Lsql_lead
Lsql_valid:
    mov w0, #1
    ret
Lsql_invalid:
    mov w0, #0
    ret

// Quote a name or value. Append ordinary spans directly to the SQLite
// builder. A control character needs at most six bytes of scratch space.
Lsql_quote:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    stp x23, x24, [sp, #16]
    stp x25, x26, [sp, #32]
    bl Lsql_utf8
    cbz w0, Lsql_quote_end
    mov x23, x1
    add x24, x1, x2
    mov x25, x23
    sql_char 34
Lsql_scan:
    cmp x23, x24
    b.eq Lsql_flush
    ldrb w26, [x23]
    cmp w26, #32
    b.lo Lsql_flush
    cmp w26, #34
    b.eq Lsql_flush
    cmp w26, #92
    b.eq Lsql_flush
    add x23, x23, #1
    b Lsql_scan
Lsql_flush:
    subs x2, x23, x25
    b.eq 1f
    mov x0, x21
    mov x1, x25
    bl _sqlite3_str_append
1:  cmp x23, x24
    b.eq Lsql_quote_close
    add x1, sp, #48
    mov w9, #92
    strb w9, [x1]
    strb w26, [x1, #1]
    mov w2, #2
    cmp w26, #32
    b.hs 2f
    mov w9, #0x755c
    movk w9, #0x3030, lsl #16
    str w9, [x1]                        // backslash, u, 0, 0
    sql_address x9, Lsql_hex
    lsr w10, w26, #4
    and w11, w26, #15
    ldrb w10, [x9, x10]
    ldrb w11, [x9, x11]
    strb w10, [x1, #4]
    strb w11, [x1, #5]
    mov w2, #6
2:  mov x0, x21
    bl _sqlite3_str_append
    add x23, x23, #1
    mov x25, x23
    b Lsql_scan
Lsql_quote_close:
    sql_char 34
    mov w0, #1
Lsql_quote_end:
    ldp x23, x24, [sp, #16]
    ldp x25, x26, [sp, #32]
    ldp x29, x30, [sp], #64
    ret

// Private read-only scan cache. The first 152 bytes are a copy of the
// sqlite3_io_methods prefix through version 3. The next 32 hold the base
// table, first offset, next offset, length and read-ahead window, followed
// by 64 KiB of data. Leave SQLite's methods untouched on setup failure.
Lsql_ahead:
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    str xzr, [sp, #32]
    sql_address x1, Lsql_main
    mov w2, #7                          // SQLITE_FCNTL_FILE_POINTER
    add x3, sp, #32
    bl _sqlite3_file_control
    cbnz w0, Lsql_no_cache
    ldr x19, [sp, #32]
    cbz x19, Lsql_no_cache
    ldr x20, [x19]
    cbz x20, Lsql_no_cache
    ldr w9, [x20]
    cmp w9, #1
    b.lt Lsql_no_cache
    mov x0, #1
    mov x1, #184
    movk x1, #1, lsl #16
    bl _calloc
    cbz x0, Lsql_no_cache
    str x20, [x0, #152]
    mov x1, x20
    ldr w9, [x20]
    mov x2, #104
    cmp w9, #1
    b.eq 1f
    mov x2, #136
    cmp w9, #2
    b.eq 1f
    mov x2, #152
1:  bl _memcpy
    ldr w9, [x0]
    cmp w9, #3
    b.le 2f
    mov w9, #3
    str w9, [x0]
2:  sql_address x9, Lsql_read
    str x9, [x0, #16]
    sql_address x9, Lsql_lock
    str x9, [x0, #56]
    sql_address x9, Lsql_unlock
    str x9, [x0, #64]
    ldr x9, [x0, #112]
    cbz x9, 3f
    sql_address x9, Lsql_shm_lock
    str x9, [x0, #112]
3:  mov w9, #16384
    str w9, [x0, #180]
    str x0, [x19]
    b Lsql_cache_end
Lsql_no_cache:
    mov x0, #0
Lsql_cache_end:
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret

// Any lock change, including the WAL snapshot lock, ends reuse.
.macro sql_forward offset
    ldr x9, [x0]
    str wzr, [x9, #176]
    ldr x9, [x9, #152]
    ldr x9, [x9, #\offset]
    br x9
.endm
Lsql_lock:
    sql_forward 56
Lsql_unlock:
    sql_forward 64
Lsql_shm_lock:
    sql_forward 112

// xRead(file, destination, length, offset). Serve a hit only if the
// entire requested range lies inside the last successful window.
Lsql_read:
    ldr x9, [x0]
    cmp w2, #0
    b.le Lsql_direct
    uxtw x2, w2
    ldr x10, [x9, #168]
    add x11, x3, x2
    str x11, [x9, #168]
    ldr w11, [x9, #176]
    subs x11, x11, x2
    b.lo Lsql_miss
    ldr x12, [x9, #160]
    sub x12, x3, x12
    cmp x12, x11
    b.hi Lsql_miss
    add x9, x9, x12
Lsql_hit:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov x0, x1
    add x1, x9, #184
    bl _memcpy
    mov w0, #0
    ldp x29, x30, [sp], #16
    ret
Lsql_miss:
    cbz x3, Lsql_reset
    cmp x3, x10
    b.ne Lsql_reset
    ldr w10, [x9, #180]
    cmp w2, w10, lsr #1
    b.hi Lsql_direct
    str wzr, [x9, #176]
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    stp x2, x3, [sp, #32]
    stp x9, x10, [sp, #48]
    add x1, x9, #184
    mov w2, w10
    ldr x11, [x9, #152]
    ldr x11, [x11, #16]
    blr x11
    cmp w0, #0
    ldp x0, x1, [sp, #16]
    ldp x2, x3, [sp, #32]
    ldp x9, x10, [sp, #48]
    ldp x29, x30, [sp], #64
    b.ne Lsql_retry
    str x3, [x9, #160]
    str w10, [x9, #176]
    cmp w10, #65536
    b.hs Lsql_hit
    lsl w10, w10, #1
    str w10, [x9, #180]
    b Lsql_hit
Lsql_retry:
    // A speculative read can cross EOF. Retry the original request
    // unchanged and propagate its exact VFS return code.
    lsr w10, w10, #1
    str w10, [x9, #180]
    b Lsql_direct
Lsql_reset:
    mov w10, #16384
    str w10, [x9, #180]
Lsql_direct:
    ldr x9, [x9, #152]
    ldr x9, [x9, #16]
    br x9
