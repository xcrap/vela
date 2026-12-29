use crate::ast::{err, Func, Res, Ty};
use crate::parse;

const SOURCE: &str = include_str!("../runtime/linuxsys.vel");

fn parameters(f: &Func) -> impl Iterator<Item = (bool, &Ty)> {
    f.params.iter().map(|p| (p.mutable, &p.ty))
}

// Use the embedded module as the contract even for hand-written declarations.
// The linker sees a flat vx_ext_* namespace, so check the same suffix as lower.
pub(super) fn validate(funcs: &[Func]) -> Res<()> {
    if !funcs.iter().any(|f| f.external) {
        return Ok(());
    }
    let abi = parse::unit(&SOURCE.into(), 0)?;
    for f in funcs.iter().filter(|f| f.external && !f.name.starts_with("http.linuxsys.")) {
        let name = f.name.rsplit('.').next().unwrap();
        let Some(decl) = abi.funcs.iter().find(|d| d.external && d.name == name) else {
            return err(
                f.pos,
                "freestanding_extern",
                format!("'{name}' is unavailable on freestanding Linux. Use a linuxsys function"),
            );
        };
        if f.ret != decl.ret || !parameters(f).eq(parameters(decl)) {
            let expected = SOURCE[decl.pos..].lines().next().unwrap();
            return err(
                f.pos,
                "freestanding_signature",
                format!("freestanding Linux requires 'extern fn {expected}'"),
            );
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn module_and_parameter_names_do_not_change_the_abi() {
        for name in ["osTime", "osRealtime"] {
            let declaration = format!("extern fn {name}(mut clock: u8[]) -> u64");
            let mut unit = parse::unit(&declaration.into(), 0).unwrap();
            unit.funcs[0].name.insert_str(0, "timer.");
            validate(&unit.funcs).unwrap();
        }
    }

    #[test]
    fn reject_unknown_symbols_and_mismatched_declarations_at_their_source() {
        for source in [
            "extern fn osTime(clock: u8[]) -> u64",
            "extern fn osTime(mut clock: u64[]) -> u64",
            "extern fn osTime(p: u64, n: u64) -> u64",
            "extern fn osTime(mut clock: u8[]) -> i64",
            "extern fn osTime(mut clock: u8[], extra: u64) -> u64",
            "extern fn osTime() -> u64",
        ] {
            let unit = parse::unit(&source.into(), 125).unwrap();
            let error = validate(&unit.funcs).unwrap_err();
            assert_eq!(error.pos, 125 + "extern fn ".len());
            assert_eq!(error.code, "freestanding_signature");
            assert!(error
                .message
                .contains("extern fn osTime(mut data: u8[]) -> u64"));
        }
        let unit = parse::unit(&"extern fn osOther() -> u64".into(), 0).unwrap();
        assert_eq!(
            validate(&unit.funcs).unwrap_err().code,
            "freestanding_extern"
        );
    }
}
