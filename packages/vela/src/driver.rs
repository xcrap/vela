// The host owns the OS arguments, paths and link manifest. While the
// bootstrap is in progress, keep the seed's option parser independent.
use crate::{freestanding, link, linux, wasm};
use std::path::{Path, PathBuf};

pub struct Plan<'a> {
    pub file: &'a String,
    pub bare: bool,
    pub output: Option<PathBuf>,
    pub json: bool,
    pub run_args: &'a [String],
    pub explicit_target: Option<&'a str>,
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
