// The standard library's validator, alone and with the runtime's NUL rule.
#![crate_type = "staticlib"]

unsafe fn bytes<'a>(data: *const u8, len: usize) -> &'a [u8] {
    std::slice::from_raw_parts(data, len)
}

#[no_mangle]
pub unsafe extern "C" fn rust_scan(data: *const u8, len: usize) -> u64 {
    std::str::from_utf8(bytes(data, len)).is_ok() as u64
}

#[no_mangle]
pub unsafe extern "C" fn rust_text(data: *const u8, len: usize) -> u64 {
    let text = bytes(data, len);
    (std::str::from_utf8(text).is_ok() && !text.contains(&0)) as u64
}
