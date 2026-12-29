// Both native links reuse the same Rust host. Their Vela objects come from
// different compilers. Keep standard argument, panic and exit handling.
fn main() -> std::process::ExitCode {
    vela_host::main()
}
