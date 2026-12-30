// Reuse the checked Darwin descriptor API with the common hosted runtime.
// The remaining internal service calls go through the libSystem adapter.
.text
.macro nonnegative_int value
    hos_uint \value
.endm
.macro host_path value
    hos_path \value
.endm
.macro span base, length, minimum
    hos_span \base, \length, \minimum
.endm
.macro slice
    hos_slice
.endm
.macro invoke number
    mov x8, #\number
    b _vela_darwin_syscall
.endm
