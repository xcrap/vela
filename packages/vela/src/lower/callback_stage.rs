// Gather facts for the Vela callback signature policy, then report its verdict
// with the host's own diagnostics. The checks stay in the original order.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_callback_signature")]
    fn vela_callback_signature(words: *const u64, len: usize) -> u64;
}

pub(in crate::lower) fn validate(
    function: &Func,
    p: &Param,
    inputs: &[(bool, Ty)],
    output: &Ty,
    records: &Records,
) -> Res<()> {
    let local = match function.name.rsplit_once('.') {
        Some((module, _)) => format!("{module}.{}", p.name),
        None => p.name.clone(),
    };
    let reserved = is_builtin(&p.name) || p.name == "main" || records.contains_key(local.as_str());
    let mut words = Vec::with_capacity(6 + inputs.len() * 2);
    words.extend([
        u64::from(reserved),
        u64::from(matches!(p.ty, Ty::Scoped(..))),
        MAX_ARG_WORDS as u64,
        0,
        0,
        0,
    ]);
    for (mutable, ty) in inputs {
        let invalid = valid_type(p.pos, ty, records).is_err();
        let flags = u64::from(invalid) | u64::from(*mutable) << 1 | u64::from(ty.collection()) << 2;
        words.extend([flags, if invalid { 0 } else { width(ty, records) as u64 }]);
    }
    words[3] = u64::from(valid_type(p.pos, output, records).is_err());
    words[4] = u64::from(output.collection());
    words[5] = u64::from(matches!(output, Ty::Bytes | Ty::Words | Ty::Floats));
    // Vela borrows the live slice for this call only.
    let verdict = unsafe { vela_callback_signature(words.as_ptr(), words.len()) };
    assert!(verdict != !0, "invalid callback signature request");
    match verdict & 0xff {
        0 => Ok(()),
        1 => err(
            p.pos,
            "reserved",
            "choose a callback name that does not shadow a built-in or type",
        ),
        2 => valid_type(p.pos, &inputs[(verdict >> 8) as usize].1, records),
        3 => err(p.pos, "parameter", "use mut only for borrowed collections"),
        4 => err(
            p.pos,
            "parameter_limit",
            format!("callback exceeds {MAX_ARG_WORDS} machine words"),
        ),
        5 => valid_type(p.pos, output, records),
        6 => err(
            p.pos,
            "buffer_escape",
            "a callback cannot return a borrowed collection",
        ),
        _ => unreachable!("invalid Vela callback verdict"),
    }
}
