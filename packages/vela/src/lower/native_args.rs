// The seed derives native access modes independently. A high bit records
// the marker diagnostic but does not raise it ahead of an earlier argument.
use super::*;

#[cfg(not(vela_bootstrap))]
pub(super) fn plan(name: &str, params: &[Ty], args: Args, out: &mut [u8]) -> bool {
    if args.len() != params.len() {
        return false;
    }
    for (index, ((marker, _), ty)) in args.iter().zip(params).enumerate() {
        let (mode, write) = match ty {
            Ty::Void if name.starts_with("net.") => (b'H', false),
            Ty::Reactor => match name {
                "net.id" | "net.pending" | "net.running" => (b'r', false),
                _ => (b'R', true),
            },
            Ty::Socket => match name {
                "net.port" | "net.peerHost" | "net.peerPort" => (b's', false),
                _ => (b'S', true),
            },
            Ty::Dict => (b'D', true),
            Ty::Bytes | Ty::Words => {
                let write = match name {
                    "copyBytes" => index == 0,
                    "net.read" | "hex.decode" | "jsonEvents" | "jsonNumericRows" | "jsonRows"
                    | "scan.putVarint" => true,
                    _ => false,
                };
                (if write { b'B' } else { b'b' }, write)
            }
            _ => (b'V', false),
        };
        out[index] = mode | (u8::from(marker != write) << 7);
    }
    true
}

#[cfg(vela_bootstrap)]
pub(super) fn plan(name: &str, params: &[Ty], args: Args, out: &mut [u8]) -> bool {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_native_arguments")]
        fn vela_native_arguments(
            name: *const u8,
            name_len: usize,
            nodes: *const u64,
            nodes_len: usize,
            first: u64,
            supplied: usize,
            plan: *mut u8,
            plan_len: usize,
        ) -> u64;
    }
    let (nodes, first) = match args.first() {
        Some((_, e)) => (e.tree.words.as_slice(), u64::from(e.id)),
        None => (&[][..], 0),
    };
    for (slot, ty) in out.iter_mut().zip(params) {
        *slot = layout::tag(ty);
    }
    // SAFETY: name and tree remain live, and the mutable plan is disjoint.
    // The tree length counts words, the other lengths count bytes.
    unsafe {
        vela_native_arguments(
            name.as_ptr(),
            name.len(),
            nodes.as_ptr(),
            nodes.len(),
            first,
            args.len(),
            out.as_mut_ptr(),
            out.len(),
        ) == 1
    }
}

pub(super) fn marker_error(mode: u8) -> &'static str {
    match mode & 127 {
        b'B' => "use mut for the output buffer",
        b'b' => "remove mut for a shared buffer",
        b'S' => "use mut for the socket",
        b's' => "remove mut for a shared socket",
        b'R' => "use mut for the reactor",
        b'r' => "remove mut for a shared reactor",
        b'D' => "use mut for the dictionary",
        b'H' => "pass the handler by name",
        b'V' => "pass this argument by value",
        _ => unreachable!("invalid native marker action"),
    }
}
