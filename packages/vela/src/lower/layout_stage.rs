// Bridge from the host AST to bootstrap/layout.vel. Tags are explicit so
// reordering the host enum or changing its memory layout is harmless.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_record_layout")]
    fn vela_record_layout(fields: *const u8, len: usize) -> Layout;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_type_layout")]
    fn vela_type_layout(kind: u64, words: usize, managed: u64) -> Layout;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_native_type")]
    fn vela_native_type(kind: u64, payload: u64, output: u64) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_collection")]
    fn vela_collection(kind: u64) -> u64;
}

pub(crate) fn tag(ty: &Ty) -> u8 {
    match ty {
        Ty::U64 => b'u',
        Ty::I64 => b'i',
        Ty::F64 => b'f',
        Ty::Bool => b'b',
        Ty::Str => b's',
        Ty::Blob => b'B',
        Ty::Bytes => b'a',
        Ty::Words => b'w',
        Ty::Floats => b'F',
        Ty::Dict => b'd',
        Ty::WordMap => b'm',
        Ty::Socket => b'S',
        Ty::Reactor => b'E',
        Ty::Vector => b'v',
        Ty::ByteVector => b'V',
        Ty::StringVector => b't',
        Ty::Vectors => b'r',
        Ty::ByteVectors => b'X',
        Ty::Result => b'R',
        Ty::Checked(_) => b'?',
        Ty::Callback(..) => b'C',
        Ty::Scoped(..) => b'c',
        Ty::Struct(_) => b'#',
        Ty::Enum(_) => b'e',
        Ty::Void => b'0',
    }
}

pub(crate) fn record(fields: &[Param]) -> Result<Layout, usize> {
    let mut tags = [0; 8];
    let slice = &mut tags[..fields.len()];
    for (slot, field) in slice.iter_mut().zip(fields) {
        *slot = tag(&field.ty);
    }
    // The Vela callee only reads this live stack slice during the call.
    let layout = unsafe { vela_record_layout(slice.as_ptr(), slice.len()) };
    if layout.words == 0 {
        Err(layout.managed as usize)
    } else {
        Ok(layout)
    }
}

pub(crate) fn of(ty: &Ty, records: &Records) -> Layout {
    let (words, managed) = match ty {
        Ty::Struct(name) => return records[name.as_str()].layout,
        Ty::Checked(value) => {
            let payload = of(value, records);
            (payload.words, payload.managed)
        }
        _ => (0, 0),
    };
    unsafe { vela_type_layout(tag(ty).into(), words, managed) }
}

pub(crate) fn native(ty: &Ty, output: bool) -> bool {
    let payload = if let Ty::Checked(t) = ty { tag(t) } else { 0 };
    unsafe { vela_native_type(tag(ty).into(), payload.into(), output.into()) != 0 }
}

pub(crate) fn collection(ty: &Ty) -> bool {
    unsafe { vela_collection(tag(ty).into()) != 0 }
}
