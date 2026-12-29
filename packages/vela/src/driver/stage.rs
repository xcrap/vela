use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_driver")]
    fn vela_driver(
        data: *const u8,
        size: usize,
        offsets: *const usize,
        count: usize,
        plan: *mut usize,
        capacity: usize,
        host: u64,
    ) -> usize;
}

pub fn parse<'a>(cmd: &str, args: &'a [String]) -> Result<Plan<'a>, String> {
    let mut offsets = Vec::with_capacity(args.len() + 1);
    let mut data = Vec::with_capacity(args.iter().map(String::len).sum());
    offsets.push(0);
    for arg in args {
        data.extend_from_slice(arg.as_bytes());
        offsets.push(data.len());
    }
    let mut plan = [0; 13];
    // SAFETY: two immutable buffers with explicit bounds, disjoint from the
    // stack result. No pointer outlives this call. Both hosts use 64-bit words.
    let status = unsafe {
        vela_driver(
            data.as_ptr(),
            data.len(),
            offsets.as_ptr(),
            offsets.len(),
            plan.as_mut_ptr(),
            plan.len(),
            Target::host() as u64,
        )
    };
    let [input, target, root, manifest, output, rest, backend, json,
         needs_main, trusted, optimize, standalone, default_output] = plan;
    let arg = |i: usize| (i != 0).then(|| args[i].as_str());
    // An explicitly selected manifest is loaded before checking the tail.
    let native = arg(manifest)
        .map(|name| link::Link::load(Path::new(name)))
        .transpose()?;
    match u8::try_from(status).ok() {
        Some(0) => Ok(Plan {
            file: &args[input],
            target: match u8::try_from(backend).ok() {
                Some(b'D') => Target::Darwin,
                Some(b'L') => Target::LinuxArm,
                Some(b'X') => Target::LinuxX86,
                Some(b'F') => Target::Freestanding,
                Some(b'W') => Target::Wasm,
                _ => return Err("invalid compiler target plan".into()),
            },
            needs_main: needs_main != 0,
            trusted: trusted != 0,
            optimize: optimize != 0,
            standalone: standalone != 0,
            default_output: default_output != 0,
            output: arg(output).map(PathBuf::from),
            json: json != 0,
            run_args: if rest == 0 { &[] } else { &args[rest..] },
            sysroot: arg(root).map(Path::new),
            native,
        }),
        Some(b'i') => Err("expected an input path".into()),
        Some(b't') => Err(format!(
            "unsupported target '{}'. Try {}, {} or {}",
            args[target],
            linux::TARGET,
            freestanding::TARGET,
            wasm::TARGET
        )),
        Some(b's') => Err("--sysroot requires --target aarch64-linux-gnu".into()),
        Some(b'w') => Err("--native cannot be used with a WebAssembly library".into()),
        Some(b'f') => Err("--native cannot be used with a freestanding build".into()),
        Some(b'W') => Err("WebAssembly builds require an explicit -o FILE.wasm destination".into()),
        Some(b'L') => Err("Linux builds require an explicit -o EXE destination".into()),
        Some(b'o') => Err(format!("invalid options for '{cmd}'. See --help")),
        _ => Err("internal error in compiler option parser".into()),
    }
}
