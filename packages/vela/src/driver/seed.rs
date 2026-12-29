use super::*;

pub fn parse<'a>(cmd: &str, args: &'a [String]) -> Result<Plan<'a>, String> {
    let mut bare = cmd == "asm" && args.get(1).is_some_and(|s| s == "--no-runtime");
    let input = if bare { 2 } else { 1 };
    let file = args.get(input).ok_or("expected an input path")?;
    let mut output = None;
    let mut json = false;
    let mut run_args: &[String] = &[];
    let mut options = &args[input + 1..];
    if cmd == "asm" && !bare && options.first().is_some_and(|s| s == "--no-runtime") {
        bare = true;
        options = &options[1..];
    }
    let mut explicit_target = None;
    if let [flag, target, rest @ ..] = options {
        if cmd == "build" && flag == "--target" {
            bare = target == freestanding::TARGET;
            if !bare && target != linux::TARGET && target != wasm::TARGET {
                return Err(format!(
                    "unsupported target '{target}'. Try {}, {} or {}",
                    linux::TARGET,
                    freestanding::TARGET,
                    wasm::TARGET
                ));
            }
            explicit_target = Some(target.as_str());
            options = rest;
        }
    }
    let wasm = explicit_target == Some(wasm::TARGET);
    let mut sysroot = None;
    if let [flag, path, rest @ ..] = options {
        if flag == "--sysroot" {
            if explicit_target != Some(linux::TARGET) {
                return Err("--sysroot requires --target aarch64-linux-gnu".into());
            }
            sysroot = Some(Path::new(path));
            options = rest;
        }
    }
    let mut native = None;
    if matches!(cmd, "run" | "build") {
        if let [flag, file, rest @ ..] = options {
            if flag == "--native" {
                if wasm {
                    return Err("--native cannot be used with a WebAssembly library".into());
                }
                if bare {
                    return Err("--native cannot be used with a freestanding build".into());
                }
                native = Some(link::Link::load(Path::new(file))?);
                options = rest;
            }
        }
    }
    if explicit_target.is_some() && !matches!(options, [flag, _] if flag == "-o") {
        if wasm {
            return Err("WebAssembly builds require an explicit -o FILE.wasm destination".into());
        }
        return Err("Linux builds require an explicit -o EXE destination".into());
    }
    match options {
        [flag, rest @ ..] if cmd == "run" && flag == "--" => run_args = rest,
        [] => {}
        [flag] if flag == "--json" && matches!(cmd, "check" | "map" | "explain") => json = true,
        [flag, path] if flag == "-o" && matches!(cmd, "asm" | "build") => {
            output = Some(PathBuf::from(path))
        }
        _ => return Err(format!("invalid options for '{cmd}'. See --help")),
    }
    Ok(Plan {
        file,
        target: match explicit_target {
            _ if bare => Target::Freestanding,
            Some(wasm::TARGET) => Target::Wasm,
            Some(linux::TARGET) => Target::LinuxArm,
            _ => Target::host(),
        },
        needs_main: matches!(cmd, "run" | "build") && !wasm,
        trusted: native.is_some() || (bare && cmd == "build"),
        optimize: cmd != "check" && !wasm,
        standalone: matches!(cmd, "run" | "build") && !wasm && native.is_none(),
        default_output: cmd == "build" && output.is_none(),
        output,
        json,
        run_args,
        sysroot,
        native,
    })
}
