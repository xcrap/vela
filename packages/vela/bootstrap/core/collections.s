// Bootstrap vectors hold words or immutable string pointers. The header
// stays put as the data grows: count, capacity, data. All allocations go
// through the kernel's bounded, zero-filled arena.
.text
vc_vector:
    mov x0, #3
    b vc_array

vc_vector_slot:
    ldr x9, [x0]
    cmp x1, x9
    b.hs .Kbad_slot
    ldr x0, [x0, #16]
    add x0, x0, x1, lsl #3
    ret

vc_push:
    ldp x2, x12, [x0]
    cmp x2, x12
    b.hs .Kgrow_words
.Kappend:
    ldr x12, [x0, #16]
    str x1, [x12, x2, lsl #3]
    add x2, x2, #1
    str x2, [x0]
    ret

.Kgrow_words:
    b.hi vc_trap
    mov x3, #3
// Grow a full vector. x3 is the shift from elements to bytes. Keep
// both the header (and thus the old buffer) and the new item rooted.
.Kgrow_vector:
    stp x0, x1, [sp, #-32]!
    stp x3, x30, [sp, #16]
    ldr x1, [x0, #16]
    adds x0, x12, x12
    b.cs vc_trap
    cbnz x0, .Kresize
    mov x0, #8
    b .Knew_data
.Kresize:
    // Preserve vc_array's word limit and vc_bytes' mapping threshold.
    cbz x3, .Kresize_bytes
    lsr x9, x0, #23
    cbnz x9, .Kvector_limit
    b .Ktry_extend
.Kresize_bytes:
    cmp x0, #256, lsl #12
    b.hs .Knew_data
.Ktry_extend:
    lsl x2, x0, x3
    bl .Kvector_extend
    cbz x1, .Knew_data
    ldr x9, [sp]
    str x0, [x9, #8]
    b .Kgrew
.Knew_data:
    cbz x3, .Knew_bytes
    bl vc_array
    b .Kmove_data
.Knew_bytes:
    bl vc_bytes
.Kmove_data:
    ldr x9, [sp]
    ldr x1, [x9, #16]
    ldur x10, [x0, #-8]
    stp x10, x0, [x9, #8]
    ldr x2, [x9]
    ldr x3, [sp, #16]
    lsl x2, x2, x3
    bl .Kcopy
.Kgrew:
    ldp x3, x30, [sp, #16]
    ldp x0, x1, [sp], #32
    ldr x2, [x0]
    cbz x3, .Vappend
    b .Kappend

// An ordered string dictionary is a vector of entry pointers plus a
// bucket array with one extra word for the last successful read.
// The hint holds an entry from this table, never the temporary key.
// Rehash and reset replace the table and discard the hint together.
// A 32-byte entry stores the key, value, 32-bit hash, 32-bit index
// and next pointer. The hash uses W registers, and the index fits
// because even the ordered table is bounded by vc_array at 2^23
// words. Values and both pointers keep all 64 bits.
// Header lengths 4 (dict), 5 (wordMap) and 6 (shared dictionary order)
// select the representation without reserving any
// key or value as a sentinel.
vc_dict:
    mov x0, #4
    b vc_array

vc_key_at:
    mov x2, #0
    b .Kentry_at
vc_value_at:
    mov x2, #8
.Kentry_at:
    ldr x9, [x0]
    cmp x1, x9
    b.hs .Kdict_bounds
    ldur x9, [x0, #-8]
    cbz x2, .Kordered
    tbnz x9, #1, .Kshared_value
.Kordered:
    ldr x0, [x0, #16]
    tbnz x9, #0, .Kword_at
    ldr x0, [x0, x1, lsl #3]
    ldr x0, [x0, x2]
    ret
.Kshared_value:
    ldr x0, [x0, #32]
    ldr x0, [x0, x1, lsl #3]
    ret
.Kword_at:
    add x0, x0, x1, lsl #4
    ldr x0, [x0, x2]
    ret

// x0 = source, x1 = insertion index to check, x2 = destination,
// x3 = value or increment. Preserve the original key across growth,
// including when the same map is both source and destination.
// Native string probes in x86bytes.vel reuse the source entry hash.
vc_index_intern:
    mov x4, #2
    b .Kindex_update
vc_index_add:
    mov x4, #1
    b .Kindex_update
vc_index_set:
    mov x4, #0
.Kindex_update:
    stp x2, x3, [sp, #-32]!
    stp x4, x30, [sp, #16]
    bl vc_key_at
    mov x1, x0
    ldr x0, [sp]
    ldr x4, [sp, #16]
    str x1, [sp, #16]
    tbnz x4, #1, .Kindex_intern
    cbz x4, .Kindex_set
    bl vc_get
    ldp x9, x2, [sp]
    add x2, x2, x0
    mov x0, x9
    ldr x1, [sp, #16]
    b .Kindex_write
.Kindex_set:
    ldr x2, [sp, #8]
.Kindex_write:
    bl vc_set
    b .Kindex_done
.Kindex_intern:
    bl vc_intern
.Kindex_done:
    ldp x1, x30, [sp, #16]
    add sp, sp, #32
    ret

// x0 = source, x1 = start, x2 = destination, x3 = end, x4 = intern.
// An empty destination and a valid range of distinct source entries
// prove that every probe inserts. Build each chain from its own head
// and reuse the immutable key and hash. Batches of 1024 also leave the
// normal append path a valid free successor after a partial last batch.
// Return success in x0, final key in x1 and sum of inserted IDs in x2.
vc_index_range:
    cmp x3, x1
    b.ls .Krange_miss
    sub x9, x3, x1
    cmp x9, #1024
    b.lo .Krange_miss
    ldur x10, [x0, #-8]
    cmp x10, #4
    b.ne .Krange_miss
    ldur x10, [x2, #-8]
    cmp x10, #4
    b.ne .Krange_miss
    ldr x10, [x0]
    cmp x3, x10
    b.hi .Krange_miss
    sub x12, x10, x9
    ldp x10, x11, [x2]
    cbnz x10, .Krange_miss
    cmp x9, x11
    b.hi .Krange_miss
    cbz x12, .Kshare_order
.Krange_copy:
    stp x19, x20, [sp, #-80]!
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x30, [sp, #48]
    stp x0, x2, [sp, #64]
    mov x19, x0
    tbnz x4, #1, .Krange_ready
    ldr x19, [x0, #16]
    add x19, x19, x1, lsl #3
.Krange_ready:
    mov x20, x2
    mov x21, x9
    mov x22, x4
    mov x23, x1
    mov x24, #0
    mov x25, #0
.Krange_batch:
    mov x0, #4096
    bl vc_array
    ldp x1, x2, [x20, #16]
    ldr x3, [x20, #8]
    sub x3, x3, #1
    add x4, x24, #1024
    cmp x4, x21
    csel x4, x4, x21, lo
    cmp x22, #2
    b.eq .Krestore_batch
    bl .Krange_batch_v2
.Krange_published:
    str x24, [x20]
    cmp x24, x21
    b.lo .Krange_batch
    mov x0, #1
    mov x1, x10
    mov x2, x25
    ldp x25, x30, [sp, #48]
    ldp x23, x24, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #80
    ret
.Krange_miss:
    mov x0, #0
    ret

// A complete range can retain the source order array. Key pointers and
// hashes are immutable, growth preserves the prefix and reset replaces
// the array. Never follow a source link or read a source value. The
// destination keeps its own values and two capacity-sized u32 arrays
// (bucket heads and next links, one-based) in the two reserved buffers.
.Kshare_order:
    ldr x0, [x0, #16]
    ldp x1, x5, [x2, #16]
    str x0, [x2, #16]
    str x1, [x2, #32]
    mov x10, #6
    stur x10, [x2, #-8]
    str x3, [x2]
    add x6, x5, x11, lsl #2
    sub x7, x11, #1
    mov x8, #0
    mov x9, #0
.Kshared_index_v1:
    ldr x10, [x0, x8, lsl #3]
    ldr w11, [x10, #16]
    and x11, x11, x7
    ldr w12, [x5, x11, lsl #2]
    str w12, [x6, x8, lsl #2]
    cbnz x4, .Kshared_intern
    str x8, [x1, x8, lsl #3]
.Kshared_intern:
    add x9, x9, x8
    add x8, x8, #1
    str w8, [x5, x11, lsl #2]
    cmp x8, x3
    b.lo .Kshared_index_v1
    mov x0, #1
    ldr x1, [x10]
    mov x2, x9
    ret

// Before appending a new key restore independent batches in place.
// The old order is rooted across allocations. Each value is consumed
// before the same slot receives its new entry pointer.
.Kdetach_order:
    ldp x3, x9, [x0]
    ldp x10, x11, [x0, #16]
    ldr x12, [x0, #32]
    str x12, [x0, #16]
    str xzr, [x0, #32]
    mov x12, #4
    stur x12, [x0, #-8]
.Kclear_heads:
    sub x9, x9, #1
    str xzr, [x11, x9, lsl #3]
    cbnz x9, .Kclear_heads
    mov x2, x0
    mov x0, x10
    mov x1, #0
    mov x4, #2
    mov x9, x3
    b .Krange_copy
.Krestore_batch:
    bl .Krange_insert
    b .Krange_published
.Krange_batch_v2:
    // Keep the native batch entry separate. Restoring arbitrary
    // values must not select the native copy or intern kernel.
    b .Krange_insert
.Krange_insert:
    ldr x9, [x19], #8
    ldr x10, [x9]
    ldr w11, [x9, #16]
    and x12, x11, x3
    ldr x13, [x2, x12, lsl #3]
    cmp x22, #0
    csel x14, x23, xzr, eq
    tbz x22, #1, .Krange_write
    ldr x14, [x1, x24, lsl #3]
.Krange_write:
    stp x10, x14, [x0]
    str w11, [x0, #16]
    str w24, [x0, #20]
    str x13, [x0, #24]
    str x0, [x1, x24, lsl #3]
    str x0, [x2, x12, lsl #3]
    add x0, x0, #32
    add x25, x25, x24
    add x24, x24, #1
    add x23, x23, #1
    cmp x24, x4
    b.lo .Krange_insert
    ret

vc_get:
    ldur x12, [x0, #-8]
    tbnz x12, #0, .Kword_get
    stp x0, x30, [sp, #-16]!
    bl .Kfind
    ldp x9, x30, [sp], #16
    cbz x0, .Kmissing
    ldur x10, [x9, #-8]
    tbnz x10, #1, .Kread_shared
    ldr x10, [x9, #8]
    ldr x11, [x9, #24]
    str x0, [x11, x10, lsl #3]
    ldr x0, [x0, #8]
.Kmissing:
    ret
.Kread_shared:
    ldr x0, [x0]
    ret

vc_has:
    ldur x12, [x0, #-8]
    tbnz x12, #0, .Kword_has
    stp x29, x30, [sp, #-16]!
    bl .Kfind
    ldp x29, x30, [sp], #16
    cmp x0, #0
    cset x0, ne
    ret

// Return the matching entry or zero in x0, and a reusable hash in x1.
// Fold the high bits of FNV-1a into the bucket index. Hash equality
// alone never decides whether two assembly symbol names match.
.Kfind:
    stp x19, x20, [sp, #-32]!
    stp x21, x30, [sp, #16]
    mov x20, x1
    mov w21, #0x9dc5
    movk w21, #0x811c, lsl #16
    mov w10, #0x193
    movk w10, #0x100, lsl #16
    ldur x9, [x1, #-8]
    cbz x9, .Kbucket
.Khash:
    ldrb w11, [x1], #1
    eor w21, w21, w11
    mul w21, w21, w10
    subs x9, x9, #1
    b.ne .Khash
.Kbucket:
    eor w21, w21, w21, lsr #16
    ldur x9, [x0, #-8]
    tbnz x9, #1, .Kshared_probe
    ldr x19, [x0, #24]
    cbz x19, .Kfound
    ldr x9, [x0, #8]
    sub x9, x9, #1
    and x9, x21, x9
    ldr x19, [x19, x9, lsl #3]
.Kprobe:
    cbz x19, .Kfound
    ldr w9, [x19, #16]
    cmp x9, x21
    b.ne .Knext
    // keyAt returns the stored immutable key itself. Other equal
    // strings still require the full comparison after a hash match.
    ldr x0, [x19]
    cmp x0, x20
    b.eq .Kfound
    mov x1, x20
    bl vc_equal
    cbnz x0, .Kfound
.Knext:
    ldr x19, [x19, #24]
    b .Kprobe
.Kfound:
    mov x0, x19
    mov x1, x21
    ldp x21, x30, [sp, #16]
    ldp x19, x20, [sp], #32
    ret

// Return the address of the matching value. A hash collision always
// compares the complete immutable string, just as in .Kprobe.
.Kshared_probe:
    stp x22, x23, [sp, #-32]!
    stp x24, x25, [sp, #16]
    ldr x9, [x0, #8]
    ldp x22, x10, [x0, #16]
    ldr x23, [x0, #32]
    add x24, x10, x9, lsl #2
    sub x9, x9, #1
    and x9, x9, x21
    ldr w25, [x10, x9, lsl #2]
    mov x19, #0
.Kshared_chain:
    cbz x25, .Kshared_done
    sub x25, x25, #1
    ldr x9, [x22, x25, lsl #3]
    ldr w10, [x9, #16]
    cmp x10, x21
    b.ne .Kshared_next
    ldr x0, [x9]
    cmp x0, x20
    b.eq .Kshared_hit
    mov x1, x20
    bl vc_equal
    cbnz x0, .Kshared_hit
.Kshared_next:
    ldr w25, [x24, x25, lsl #2]
    b .Kshared_chain
.Kshared_hit:
    add x19, x23, x25, lsl #3
.Kshared_done:
    ldp x24, x25, [sp, #16]
    ldp x22, x23, [sp], #32
    b .Kfound

// All three operations need a single lookup. Bit 0 requests an
// owned copy on insertion. Bit 1 returns the insertion index and
// leaves an existing value untouched.
vc_intern:
    ldur x12, [x0, #-8]
    tbnz x12, #0, .Kword_intern
    mov x2, #0
    mov x12, #2
    b .Kset_string
vc_set:
    ldur x12, [x0, #-8]
    tbnz x12, #0, .Kword_set
    mov x12, #0
    b .Kupdate_string_v2
// A caller-owned temporary is valid through this call. Only a new
// entry retains the key, so copy its bytes on the insertion path.
vc_set_local:
    mov x12, #1
// A read followed by a write often uses the same key. Check identity
// against the owned key, or compare all bytes for short temporaries.
// The two loads can overlap but neither extends beyond the string.
.Kupdate_string_v2:
    ldr x9, [x0, #24]
    cbz x9, .Kset_string
    ldr x10, [x0, #8]
    ldr x9, [x9, x10, lsl #3]
    cbz x9, .Kset_string
    ldr x10, [x9]
    cmp x10, x1
    b.eq .Kupdate_hit
    ldur x11, [x1, #-8]
    ldur x13, [x10, #-8]
    cmp x11, x13
    b.ne .Kset_string
    cmp x11, #16
    b.hi .Kset_string
    cmp x11, #8
    b.lo .Kshort_key
    ldr x13, [x10]
    ldr x14, [x1]
    cmp x13, x14
    b.ne .Kset_string
    sub x11, x11, #8
    ldr x13, [x10, x11]
    ldr x14, [x1, x11]
    cmp x13, x14
    b.ne .Kset_string
.Kupdate_hit:
    str x2, [x9, #8]
    mov x0, x9
    ret
.Kshort_key:
    cbz x11, .Kupdate_hit
    cmp x11, #4
    b.lo .Ktiny_key
    ldr w13, [x10]
    ldr w14, [x1]
    cmp w13, w14
    b.ne .Kset_string
    sub x11, x11, #4
    ldr w13, [x10, x11]
    ldr w14, [x1, x11]
    cmp w13, w14
    b.eq .Kupdate_hit
    b .Kset_string
.Ktiny_key:
    sub x11, x11, #1
    ldrb w13, [x10, x11]
    ldrb w14, [x1, x11]
    cmp w13, w14
    b.ne .Kset_string
    cbz x11, .Kupdate_hit
    ldrh w13, [x10]
    ldrh w14, [x1]
    cmp w13, w14
    b.eq .Kupdate_hit
// Native short-key insertion shares these flags and the batch layout.
.Kentry_batches_v3:
.Kset_string:
    stp x19, x20, [sp, #-48]!
    stp x21, x22, [sp, #16]
    stp x30, x12, [sp, #32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    bl .Kfind
    cbz x0, .Kinsert
    ldr x9, [sp, #40]
    ldur x10, [x19, #-8]
    tbnz x10, #1, .Kupdate_shared
    tbnz x9, #1, .Kindex
    str x21, [x0, #8]
    b .Kdone
.Kindex:
    ldr w0, [x0, #20]
    b .Kdone
.Kupdate_shared:
    tbnz x9, #1, .Kshared_id
    str x21, [x0]
    b .Kdone
.Kshared_id:
    ldr x9, [x19, #32]
    sub x0, x0, x9
    lsr x0, x0, #3
    b .Kdone
.Kinsert:
    mov x22, x1
    ldur x9, [x19, #-8]
    tbz x9, #1, .Kinsert_owned
    mov x0, x19
    bl .Kdetach_order
.Kinsert_owned:
    ldr x9, [sp, #40]
    tbz x9, #0, .Kowned_key
    mov x1, x20
    ldur x2, [x20, #-8]
    bl .Kstring
    mov x20, x0
.Kowned_key:
    // Entries share an array in batches of 1, 1, 2, 4, ... up to 1024.
    // Allocate on demand even for a large capacity hint. A new batch
    // starts at zero, at each power of two below 1024, and at every
    // multiple of 1024. Otherwise the previous entry has a free successor.
    ldp x9, x10, [x19]
    ldp x11, x12, [x19, #16]
    sub x13, x9, #1
    tst x9, #1023
    b.eq .Kentry_batch
    and x14, x9, x13
    cbz x14, .Kentry_batch
    ldr x0, [x11, x13, lsl #3]
    add x0, x0, #32
    b .Kappend_entry
.Kentry_batch:
    mov x0, #1024
    cmp x9, x0
    csel x0, x9, x0, lo
    cbnz x0, .Kbatch_size
    mov x0, #1
.Kbatch_size:
    lsl x0, x0, #2
    bl vc_array
    ldp x9, x10, [x19]
    ldp x11, x12, [x19, #16]
.Kappend_entry:
    str w9, [x0, #20]
    stp x20, x21, [x0]
    str w22, [x0, #16]
    cmp x9, x10
    b.hs .Kgrow_dict
    str x0, [x11, x9, lsl #3]
    add x13, x9, #1
    str x13, [x19]
    sub x10, x10, #1
    and x10, x22, x10
    ldr x13, [x12, x10, lsl #3]
    str x13, [x0, #24]
    str x0, [x12, x10, lsl #3]
    mov x0, x9
    b .Kdone
.Kgrow_dict:
    mov x1, x0
    mov x0, x19
    bl vc_push
    ldr x0, [x19, #8]
    // Capacity doubled. Rebuild only the bucket chains, keeping both
    // entry addresses and insertion order intact.
    add x0, x0, #1
    bl vc_array
    str x0, [x19, #24]
    mov x9, #0
    ldp x10, x11, [x19]
    sub x11, x11, #1
    ldr x12, [x19, #16]
.Kchain:
    ldr x13, [x12, x9, lsl #3]
    ldr w14, [x13, #16]
    and x14, x14, x11
    ldr x15, [x0, x14, lsl #3]
    str x15, [x13, #24]
    str x13, [x0, x14, lsl #3]
    add x9, x9, #1
    cmp x9, x10
    b.lo .Kchain
    sub x0, x10, #1
.Kdone:
    ldp x21, x22, [sp, #16]
    ldr x30, [sp, #32]
    ldp x19, x20, [sp], #48
    ret

vc_word_map:
    mov x1, #5
    b .Kdict_size
vc_dict_capacity:
    mov x1, #4
.Kdict_size:
    lsr x9, x0, #22
    cbnz x9, .Kallocation_error
    stp x0, x30, [sp, #-32]!
    // Reserve room for a separate values pointer on large dictionaries.
    // The logical header stays four words until a complete range arrives.
    cmp x0, #513
    mov x0, x1
    b.lo .Knew_header
    tbnz x1, #0, .Knew_header
    mov x0, #6
.Knew_header:
    bl vc_array
    stur x1, [x0, #-8]
    ldr x9, [sp]
    cbz x9, .Kdict_ready
    mov x10, #8
.Kcapacity_double:
    cmp x10, x9
    b.hs .Kcapacity_ready
    lsl x10, x10, #1
    b .Kcapacity_double
.Kcapacity_ready:
    ldur x9, [x0, #-8]
    tbnz x9, #0, .Kword_size
    str x10, [x0, #8]
    str x0, [sp, #16]
    mov x0, x10
    bl vc_array
    ldr x9, [sp, #16]
    str x0, [x9, #16]
    ldr x0, [x9, #8]
    add x0, x0, #1
    bl vc_array
    ldr x9, [sp, #16]
    str x0, [x9, #24]
    mov x0, x9
    b .Kdict_ready
.Kword_size:
    mov x1, x10
    bl .Kword_reserve
.Kdict_ready:
    ldr x30, [sp, #8]
    add sp, sp, #32
    ret

// A word map stores its ordered key/value pairs and lookup index in
// one allocation. There are twice as many 32-bit buckets as pairs.
// A zero index marks an empty bucket, leaving all key values usable.
// Entries never move except on growth and no operation removes a key.
//
// The low bit of x3 distinguishes reads from writes. Interning inserts
// zero for a missing key and always returns its insertion index.
// Native probes in x86bytes.vel share this layout and hash function.
.Kword_pairs_v1:
.Kword_has:
    mov x3, #3
    b .Kword_probe
.Kword_intern:
    mov x2, #0
    mov x3, #2
    b .Kword_probe
.Kword_get:
    mov x3, #1
    b .Kword_probe
.Kword_set:
    mov x3, #0
.Kword_probe:
    ldp x5, x6, [x0, #16]
    cbz x6, .Kword_miss
    ldr x7, [x0, #32]
    eor x12, x1, x1, lsr #32
    eor w12, w12, w12, lsr #16
    and x12, x12, x7
.Kword_slot:
    ldr w4, [x6, x12, lsl #2]
    cbz x4, .Kword_miss
    sub x4, x4, #1
    add x8, x5, x4, lsl #4
    ldr x9, [x8]
    eor x9, x9, x1
    cbz x9, .Kword_hit
    add x12, x12, #1
    and x12, x12, x7
    b .Kword_slot
.Kword_miss:
    tbnz x3, #0, .Kword_absent
    ldp x9, x10, [x0]
    eor x11, x9, x10
    cbz x11, .Kword_grow
    add x8, x5, x9, lsl #4
    stp x1, x2, [x8]
    add x4, x9, #1
    str x4, [x0]
    str w4, [x6, x12, lsl #2]
    mov x0, x9
    ret

.Kword_hit:
    cbz x3, .Kword_replace
    tbz x3, #1, .Kword_value
    tbz x3, #0, .Kword_index
    mov x0, #1
    ret
.Kword_replace:
    str x2, [x8, #8]
    ret
.Kword_value:
    ldr x0, [x8, #8]
    ret
.Kword_index:
    mov x0, x4
    ret
.Kword_absent:
    mov x0, #0
    ret

.Kword_grow:
    stp x0, x1, [sp, #-48]!
    stp x2, x3, [sp, #16]
    str x30, [sp, #32]
    lsl x1, x10, #1
    cbnz x1, .Kword_double
    mov x1, #8
.Kword_double:
    bl .Kword_reserve
    ldp x2, x3, [sp, #16]
    ldr x30, [sp, #32]
    ldp x0, x1, [sp], #48
    b .Kword_probe

// x0 = map, x1 = new capacity (power of two, at most 2^22). Keep
// the old storage rooted in the header across allocation. All three
// fields in the backing block are integers, never managed pointers.
.Kword_reserve:
    lsr x9, x1, #23
    cbnz x9, .Kallocation_error
    stp x0, x1, [sp, #-32]!
    str x30, [sp, #16]
    add x2, x1, x1, lsl #1
    lsl x2, x2, #3
    ldr x1, [x0, #16]
    mov x0, x2
    cbz x1, .Kword_allocate
    // On doubling, the new buckets lie entirely in the zeroed
    // extension. Retain the byte allocator's 1 MiB mapping threshold.
    cmp x2, #256, lsl #12
    b.hs .Kword_allocate
    bl .Kvector_extend
    cbz x1, .Kword_allocate
    mov x5, x1
    b .Kword_setup
.Kword_allocate:
    bl vc_bytes
    mov x5, x0
.Kword_setup:
    ldr x30, [sp, #16]
    ldp x0, x1, [sp], #32
    add x6, x5, x1, lsl #4
    lsl x7, x1, #1
    sub x7, x7, #1
    ldr x8, [x0, #16]
    ldr x9, [x0]
    str x1, [x0, #8]
    stp x5, x6, [x0, #16]
    str x7, [x0, #32]
    cbz x9, .Kword_ready
    mov x4, #0
    cmp x5, x8
    cset x3, eq
    add x1, x5, x9, lsl #4
.Kword_reindex:
    cbnz x3, .Kword_in_place
    ldp x10, x11, [x8], #16
    stp x10, x11, [x5], #16
    b .Kword_hash
.Kword_in_place:
    // The old two 32-bit buckets per key now overlap spare pair
    // slots. Clear those words before the collector sees them.
    str xzr, [x1], #8
    ldr x10, [x8], #16
.Kword_hash:
    add x4, x4, #1
    eor x12, x10, x10, lsr #32
    eor w12, w12, w12, lsr #16
.Kword_reprobe:
    and x12, x12, x7
    ldr w11, [x6, x12, lsl #2]
    cbz x11, .Kword_place
    add x12, x12, #1
    b .Kword_reprobe
.Kword_place:
    str w4, [x6, x12, lsl #2]
    cmp x4, x9
    b.lo .Kword_reindex
.Kword_ready:
    ret

// JSON projection resets values, preserving keys. Full indexing drops
// the previous tables. Escaped immutable strings remain valid.
vc_reset_dict:
    ldur x9, [x0, #-8]
    tbz x9, #1, .Kreset_normal
    cbnz x1, .Kzero_shared
    str xzr, [x0, #32]
    mov x9, #4
    stur x9, [x0, #-8]
.Kreset_normal:
    cbnz x1, .Kzero_values
    stp xzr, xzr, [x0]
    stp xzr, xzr, [x0, #16]
    ret
.Kzero_shared:
    ldr x1, [x0]
    ldr x0, [x0, #32]
.Kclear_shared:
    sub x1, x1, #1
    str xzr, [x0, x1, lsl #3]
    cbnz x1, .Kclear_shared
    ret
.Kzero_values:
    ldr x1, [x0]
    ldr x0, [x0, #16]
.Kzero_entry:
    cbz x1, .Kzero_done
    sub x1, x1, #1
    ldr x2, [x0, x1, lsl #3]
    str xzr, [x2, #8]
    b .Kzero_entry
.Kzero_done:
    ret

vc_pop:
    ldr x1, [x0]
    cbz x1, .Kpop_empty
    sub x1, x1, #1
    str x1, [x0]
    ldr x2, [x0, #16]
    ldr x0, [x2, x1, lsl #3]
    str xzr, [x2, x1, lsl #3]
    ret
vc_pop_byte:
    ldr x1, [x0]
    cbz x1, .Kpop_empty
    sub x1, x1, #1
    str x1, [x0]
    ldr x0, [x0, #16]
    ldrb w0, [x0, x1]
    ret

.section .rodata
.p2align 3
    .quad .Kdict_msg_end - .Kdict_msg
.Kdict_msg:
    .ascii "dictionary index out of bounds"
.Kdict_msg_end:
.p2align 3
    .quad .Kalloc_msg_end - .Kalloc_msg
.Kalloc_msg:
    .ascii "allocation failed"
.Kalloc_msg_end:
.p2align 3
    .quad .Kpop_msg_end - .Kpop_msg
.Kpop_msg:
    .ascii "cannot pop an empty vector"
.Kpop_msg_end:
.text
.Kpop_empty:
    adrp x1, .Kpop_msg
    add x1, x1, :lo12:.Kpop_msg
    b .Kdiagnostic
.Kdict_bounds:
    adrp x1, .Kdict_msg
    add x1, x1, :lo12:.Kdict_msg
    b .Kdiagnostic
.Kallocation_error:
    adrp x1, .Kalloc_msg
    add x1, x1, :lo12:.Kalloc_msg
.Kdiagnostic:
    mov x0, #2
    bl .Kline
    b vc_trap

// Tables own independent vector headers. A row swap transfers both
// backing storage and length, leaving borrowed header addresses stable.
.text
vc_rows:
    lsr x9, x0, #22
    cbnz x9, .Kallocation_error
    stp x19, x20, [sp, #-32]!
    stp x21, x30, [sp, #16]
    mov x20, x0
    bl vc_vector_capacity
    mov x19, x0
    str x20, [x19]
    ldr x21, [x19, #16]
.Krow_next:
    cbz x20, .Krow_done
    bl vc_vector
    str x0, [x21], #8
    sub x20, x20, #1
    b .Krow_next
.Krow_done:
    mov x0, x19
    ldp x21, x30, [sp, #16]
    ldp x19, x20, [sp], #32
    ret

vc_swap_row:
    ldp x2, x3, [x0]
    ldp x4, x5, [x1]
    ldr x6, [x0, #16]
    ldr x7, [x1, #16]
    stp x2, x3, [x1]
    stp x4, x5, [x0]
    str x6, [x1, #16]
    str x7, [x0, #16]
    ret

vc_vector_capacity:
    cbz x0, vc_vector
    lsr x9, x0, #23
    cbnz x9, .Kallocation_error
    stp x0, x30, [sp, #-16]!
    lsl x9, x0, #3
    bl .Kvector_pair
    cbnz x0, .Kpair_ready
    // Allocate the header first so its buffer can grow at the tail.
    // Both allocators preserve x1 and the collector scans it.
    bl vc_vector
    mov x1, x0
    ldr x0, [sp]
    bl vc_array
    b .Kvector_ready
.Kpair_ready:
    sub x1, x0, #48
.Kvector_ready:
    ldp x9, x30, [sp], #16
    stp x9, x0, [x1, #8]
    mov x0, x1
    ret

vc_vector_clone:
    stp x0, x30, [sp, #-32]!
    ldr x0, [x0]
    bl vc_vector_capacity
    str x0, [sp, #16]
    ldr x1, [sp]
    ldr x2, [x1]
    str x2, [x0]
    ldr x0, [x0, #16]
    ldr x1, [x1, #16]
    lsl x2, x2, #3
    bl .Kcopy
    ldr x0, [sp, #16]
    ldr x30, [sp, #8]
    add sp, sp, #32
    ret

// Preserve the source and length on the stack across allocation. Resolving
// the descriptor first lets shared numeric slices copy only their own range.
vc_array32_clone:
    mov x2, #2
    b .Karray_clone
vc_array_clone:
    mov x2, #3
.Karray_clone:
    stp x0, x30, [sp, #-48]!
    bl vc_byte_data
    // Save the byte extent for the copy, but allocate by element count.
    lsl x3, x1, x2
    stp x0, x3, [sp, #16]
    mov x0, x1
    cmp x2, #2
    b.eq .Kclone32
    bl vc_array
    b .Kclone_copy
.Kclone32:
    bl vc_array32
.Kclone_copy:
    str x0, [sp, #32]
    ldp x1, x2, [sp, #16]
    bl .Kcopy
    ldr x0, [sp, #32]
    ldr x30, [sp, #8]
    add sp, sp, #48
    ret

vc_byte_vector_clone:
    stp x0, x30, [sp, #-32]!
    ldr x0, [x0]
    bl vc_byte_vector
    str x0, [sp, #16]
    ldr x1, [sp]
    ldr x2, [x1]
    str x2, [x0]
    ldr x0, [x0, #16]
    ldr x1, [x1, #16]
    bl .Kcopy
    ldr x0, [sp, #16]
    ldr x30, [sp, #8]
    add sp, sp, #32
    ret

// The cold ends of the checks. Each prints one line to stderr and exits
// with status 70. The checks themselves only branch here on a failure.
.Kbad_slot:                       // x1 = index, x9 = length of a vector
    mov x2, x9
.Kbad_index:                      // x1 = index, x2 = length
    adrp x0, .Kindex_msg
    add x0, x0, :lo12:.Kindex_msg
// x0 holds the source location and "index ", x1 the index, x2 its limit.
.Klocated_index:
    adrp x3, .Klength_msg
    add x3, x3, :lo12:.Klength_msg
// Print the texts x0 and x3 with the numbers x1 and x2 after them. The
// stack keeps both texts and the finished part rooted in a collection.
.Ktwo_numbers:
    stp x1, x2, [sp, #-32]!
    stp x0, x3, [sp, #16]
    mov x0, x1
    bl vc_number
    mov x1, x0
    ldr x0, [sp, #16]
    bl vc_plus
    ldr x1, [sp, #24]
    bl vc_plus
    str x0, [sp, #16]
    ldr x0, [sp, #8]
    bl vc_number
    mov x1, x0
    ldr x0, [sp, #16]
    bl vc_plus
    mov x1, x0
    b .Kdiagnostic

// x0 is the requested count, and the limit is the largest count that the
// check lets through.
.Karray_limit:
    mov x2, #8388608
    b .Karray_length
.Karray32_limit:
    mov x2, #16777216
.Karray_length:
    sub x2, x2, #1
    mov x1, x0
    adrp x0, .Karray_msg
    add x0, x0, :lo12:.Karray_msg
.Kwith_limit:
    adrp x3, .Klimit_msg
    add x3, x3, :lo12:.Klimit_msg
    b .Ktwo_numbers
// A full vector of words cannot double its capacity to x0 again.
.Kvector_limit:
    lsr x2, x0, #1
    add x1, x2, #1
    adrp x0, .Kvector_msg
    add x0, x0, :lo12:.Kvector_msg
    b .Kwith_limit
// x0 is the number and x1 the count of the enum's cases.
vc_enum_range:
    mov x2, x1
    mov x1, x0
    adrp x0, .Kenum_msg
    add x0, x0, :lo12:.Kenum_msg
    b .Klocated_index
.Kzero_divisor:
    adrp x1, .Kzero_msg
    add x1, x1, :lo12:.Kzero_msg
    b .Kdiagnostic
.section .rodata
.p2align 3
    .quad 6
.Kindex_msg:
    .ascii "index "
.p2align 3
    .quad 9
.Klength_msg:
    .ascii ", length "
.p2align 3
    .quad 8
.Klimit_msg:
    .ascii ", limit "
.p2align 3
    .quad 13
.Karray_msg:
    .ascii "array length "
.p2align 3
    .quad 14
.Kvector_msg:
    .ascii "vector length "
.p2align 3
    .quad 12
.Kenum_msg:
    .ascii "enum number "
.p2align 3
    .quad 16
.Kzero_msg:
    .ascii "division by zero"
.p2align 3
    .quad 19
.Kwrite_msg:
    .ascii "cannot write output"
.text
