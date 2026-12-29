// The host owns the OS arguments, paths and link manifest. While the
// bootstrap is in progress, keep the seed's option parser independent.
use crate::{freestanding, link, linux, wasm};
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum Target {
    Darwin = b'D',
    LinuxArm = b'L',
    LinuxX86 = b'X',
    Freestanding = b'F',
    Wasm = b'W',
}

impl Target {
    fn host() -> Self {
        if cfg!(target_os = "linux") {
            if cfg!(target_arch = "x86_64") { Self::LinuxX86 } else { Self::LinuxArm }
        } else {
            Self::Darwin
        }
    }
}

pub struct Plan<'a> {
    pub file: &'a String,
    pub target: Target,
    pub needs_main: bool,
    pub trusted: bool,
    pub optimize: bool,
    pub standalone: bool,
    pub default_output: bool,
    pub output: Option<PathBuf>,
    pub json: bool,
    pub run_args: &'a [String],
    pub sysroot: Option<&'a Path>,
    pub native: Option<link::Link>,
}

#[cfg(not(vela_bootstrap))]
mod seed;
#[cfg(vela_bootstrap)]
mod stage;

#[cfg(not(vela_bootstrap))]
pub use seed::parse;
#[cfg(vela_bootstrap)]
pub use stage::parse;
