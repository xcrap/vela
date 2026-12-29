// The stage reads the original tree and directly plans the dispatch chain.
// Keep diagnostic text in the host, including qualified enum names.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_match_plan")]
    fn vela_match_plan(
        nodes: *const u64, node_words: usize,
        source: *const u8, source_len: usize,
        subject: u64,
        labels: *const u8, labels_len: usize,
        starts: *const u64, starts_len: usize,
        seen: *mut u8, count: usize,
        plan: *mut u64, plan_len: usize,
    ) -> u64;
}

pub(super) fn coverage(names: &Names, p: Pos, owner: &str, subject: Expr<'_>) -> Res<Vec<u64>> {
    let cases = &names.enums[owner].cases;
    let tree = subject.tree;
    let mut labels = String::new();
    let mut starts = Vec::with_capacity(cases.len() + 1);
    starts.push(0);
    for (_, name) in cases {
        labels.push_str(name);
        starts.push(labels.len() as u64);
    }
    // A tested arm needs at least one distinct case. A complete dispatch
    // uses at most two words per case and one final fallthrough marker.
    let mut plan = vec![0; cases.len() * 2 + 1];
    let mut seen = [0; 256];
    // SAFETY: immutable source slices remain live, both outputs are disjoint
    // and initialized. Enum declarations have 1..=256 cases.
    let code = unsafe {
        vela_match_plan(
            tree.words.as_ptr(), tree.words.len(),
            tree.source.as_ptr(), tree.source.len(),
            subject.id.into(),
            labels.as_ptr(), labels.len(),
            starts.as_ptr(), starts.len(),
            seen.as_mut_ptr(), cases.len(),
            plan.as_mut_ptr(), plan.len(),
        )
    };
    let id = (code >> 32) as Id;
    match code as u8 {
        0 => Ok(plan),
        b'M' => {
            let missing: Vec<_> = cases.iter().zip(seen)
                .filter(|(_, covered)| *covered == 0)
                .map(|((_, name), _)| name.as_str())
                .collect();
            let missing = crate::names::list(&missing);
            err(p, "missing_case", format!("match on {owner} must also handle {missing}"))
        }
        b'E' => err(tree.word(id, 1) as Pos, "unreachable", "else never runs because every case has an arm"),
        b'U' | b'D' => {
            let pos = tree.word(id, 1) as Pos;
            let name = tree.text(tree.word(id, 2));
            if code as u8 == b'U' {
                return Err(names.case(pos, owner, name).expect_err("unknown variant in Vela plan"));
            }
            err(pos, "duplicate_case", format!("duplicate case '{name}'"))
        }
        _ => unreachable!("invalid Vela match plan"),
    }
}
