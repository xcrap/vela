// Bridge from the host AST to bootstrap/layout.vel. Tags are explicit so
// reordering the host enum or changing its memory layout is harmless.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_record_layout")]
    fn vela_record_layout(fields: *const u8, len: usize) -> Layout;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_nested_layout")]
    fn vela_nested_layout(rows: *const u8, len: usize) -> Layout;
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

// One row per outer field. The host resolves names, Vela checks whether
// each declaration can be nested and computes the resulting width and mask.
pub(crate) fn nested(record: &Record, records: &Records, all: &[Record]) -> Res<Result<Layout, usize>> {
    let mut rows = [[0u8; 10]; 8];
    let rows = &mut rows[..record.fields.len()];
    for (row, field) in rows.iter_mut().zip(&record.fields) {
        row[0] = tag(&field.ty);
        if let Ty::Struct(name) = &field.ty {
            if let Some(inner) = records.get(name.as_str()) {
                row[1] = inner.fields.len() as u8;
                for (slot, f) in row[2..].iter_mut().zip(inner.fields) {
                    *slot = tag(&f.ty);
                }
            } else if all.iter().any(|r| &r.name == name) {
                row[1] = 255;
            }
        }
    }
    let bytes = rows.as_flattened();
    // SAFETY: the callee reads these initialized rows during this call only.
    let result = unsafe { vela_nested_layout(bytes.as_ptr(), bytes.len()) };
    if result.words != 0 { return Ok(Ok(result)); }
    match result.managed as usize {
        i @ 0..=7 => Ok(Err(i)),
        i @ 8..=15 => {
            let field = &record.fields[i - 8];
            let Ty::Struct(name) = &field.ty else { unreachable!() };
            err(field.pos, "nested_record", format!(
                "'{name}' cannot be nested, a nested struct holds only numbers, bools and enums"
            ))
        }
        16 => err(record.pos, "field_limit", "a struct and its nested fields must fit in eight words"),
        _ => unreachable!("invalid Vela nested layout verdict"),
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
