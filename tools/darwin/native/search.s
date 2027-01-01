// NEON kernels for Apple Silicon. Each hook line names a Vela function in
// the hosted runtime and the label that serves it. assembly.vel branches to
// the label before the function's first instruction and links this file only
// if a served function survives pruning. Every other target runs the Vela
// body, which is also the reference for the differential tests.
//
// A kernel receives the function's arguments in x0 upwards, one word each.
// A u8[] or Blob is a payload address with its length at -8. With bit 63
// set it is a read-only view, [length at -8, address, owner]. Resolve both
// with vc_byte_data. Return in x0 and x1, or branch to LABEL_body with the
// arguments, sp and x30 intact to run the Vela code. Preserve x18 to x29
// and v8 to v15. Keep sp aligned to 16 bytes. The runtime can allocate and
// collect only inside calls such as vc_bytes, which scan the stack for
// owners, so save live references there first.
//
// hook user_9600_scan_find .Nfind
.text
.p2align 2
.Nfind:
    b .Nfind_body
