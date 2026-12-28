use std::ffi::{c_char, CStr};

// Tie the spelling to this callback argument. No source token is sent
// through the literal ABI, even if the user's text contains a NUL.
#[repr(transparent)]
pub(super) struct Spelling(*const c_char);

impl Spelling {
    pub(super) fn text(&self) -> &str {
        // SAFETY: the trusted bootstrap modules pass only NUL-terminated ASCII literals.
        unsafe { CStr::from_ptr(self.0) }.to_str().unwrap()
    }
}
