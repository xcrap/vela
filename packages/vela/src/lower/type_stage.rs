// Look up names in the host symbol table. Vela checks the signature.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_valid_type")]
    fn vela_valid_type(kind: u64, checked: u64, declared: u64) -> u64;
}

pub(super) fn valid_type(p: Pos, t: &Ty, records: &Records) -> Res<()> {
    let (value, checked) = match t {
        Ty::Checked(inner) => (inner.as_ref(), true),
        Ty::Struct(_) => (t, false),
        _ => return Ok(()),
    };
    let declared = match value {
        Ty::Struct(name) => records.contains_key(name.as_str()),
        _ => true,
    };
    // SAFETY: the three facts are scalar machine words. No references cross the ABI.
    match unsafe { vela_valid_type(value.payload_tag(), checked.into(), declared.into()) } {
        0 => Ok(()),
        1 => {
            let Ty::Struct(name) = value else { unreachable!() };
            err(p, "unknown_type", format!("unknown type '{name}'"))
        }
        2 => err(p, "result_type", "a Result can carry text, a Blob, a number, a bool, an enum or a struct"),
        _ => unreachable!("invalid Vela type verdict"),
    }
}
