// Keep typed instruction matching and IR mutation in the host. The Vela
// planner checks escapes, budgets aligned stack slots and marks releases.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_text_slots")]
    fn vela_text_slots(
        uses: *const usize,
        words: usize,
        facts: *mut usize,
        registers: usize,
        sites: *mut usize,
        count: usize,
        start: usize,
        join_limit: usize,
    ) -> usize;
}

pub(super) fn text_plan(
    code: &[Inst],
    regs: &mut usize,
    storage: &mut usize,
) -> BTreeMap<usize, Option<(usize, R)>> {
    let mut edits = BTreeMap::new();
    let mut sites = Vec::new();
    for (i, pair) in code.windows(2).enumerate() {
        let [Call(Some(result), name, args), Copy(local, Reg(src))] = pair else {
            continue;
        };
        if result != src {
            continue;
        }
        let (kind, prefix) = match (name.as_str(), args.as_slice()) {
            ("vx_text", [_]) => (0, 0),
            ("vx_strings_join", [_, _]) => (1, 0),
            ("vx_append_num", [Reg(prefix), _]) => (2, *prefix),
            _ => continue,
        };
        sites.extend([i, *result, *local, kind, prefix, usize::MAX]);
    }
    if sites.is_empty() {
        return edits;
    }
    let mut facts = vec![0; *regs * 4];
    let mut uses = Vec::with_capacity(code.len() * 3);
    for op in code {
        if let Literal(r, text) = op {
            facts[4 * r + 2] = text.len() + 1;
        }
        let reader = matches!(op, Call(_, name, _) if matches!(name.as_str(),
            "puts" | "vx_contains" | "vx_equal" | "vx_dict_get" | "vx_dict_has"
            | "vx_dict_set" | "vx_release" | "vx_concat" | "vx_append_num"));
        op.visit(|r| {
            let read = match op {
                Length(d, Reg(s)) | Load(d, Reg(s), _) => *d != r && *s == r,
                Call(d, _, _) => reader && *d != Some(r),
                _ => false,
            };
            uses.push((r << 1) | read as usize);
        });
    }
    let slots = unsafe {
        // The helper borrows three distinct initialized word arrays for one call.
        vela_text_slots(
            uses.as_ptr(),
            uses.len(),
            facts.as_mut_ptr(),
            facts.len(),
            sites.as_mut_ptr(),
            sites.len(),
            *storage,
            JOIN_LIMIT,
        )
    };
    if slots == *storage {
        return edits;
    }
    *storage = slots;
    for site in sites.chunks_exact(6) {
        if site[5] != usize::MAX {
            edits.insert(site[0], Some((site[5], fresh(regs))));
        }
    }
    for (i, op) in code.iter().enumerate() {
        if let Call(_, name, args) = op {
            if name == "vx_release"
                && args
                    .iter()
                    .any(|a| matches!(a, Reg(r) if facts[4 * r + 3] != 0))
            {
                edits.insert(i, None);
            }
        }
    }
    edits
}
