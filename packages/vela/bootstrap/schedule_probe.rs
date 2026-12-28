// Feed the same register reuse graphs through both Schedule implementations.
use std::fmt::Write;
#[path = "../src/arm/repeat_schedule.rs"]
mod schedule;

#[derive(Clone, Copy)]
enum Action {
    Read(()),
    Root,
    Zip,
    Sum,
    BroadcastDivide,
    Other,
}
use Action::*;

fn probe(ops: &[(Action, usize, usize, usize)]) {
    let mut plan = schedule::Schedule::default();
    let mut body = String::new();
    for (i, &(op, dst, a, b)) in ops.iter().enumerate() {
        // Keep the entire check with its instruction. Use variable-length
        // text so a fixed-width slice or an offset error changes the output.
        if matches!(op, BroadcastDivide) {
            write!(body, "guard{i}:").unwrap();
        }
        write!(body, "{i},").unwrap();
        plan.record(body.len(), op, dst, a, b);
    }
    let ordered = plan.order(&body);
    assert_eq!(ordered.is_some(), (1..=512).contains(&ops.len()));
    body.push('!');
    assert!(plan.order(&body).is_none());
    println!("{}", ordered.as_deref().unwrap_or("-"));
}

fn main() {
    probe(&[]);
    probe(&[(Read(()), 0, 0, 0)]);
    probe(&[(Other, 31, 31, 31)]);
    // Independent nodes with equal ranks stay in program order.
    probe(&[(Read(()), 1, 0, 0), (Read(()), 0, 0, 0)]);
    probe(&[
        (Read(()), 0, 0, 0),
        (Read(()), 1, 0, 0),
        (Root, 2, 1, 1),
        (BroadcastDivide, 1, 2, 1),
        (Other, 0, 1, 0),
        (Sum, 2, 2, 2),
    ]);

    let mut state = 0x859d043b7u64;
    let mut pick = |limit: usize| {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        state as usize % limit
    };
    for lanes in [1, 2, 4, 9, 16, 32] {
        for size in (1..=96).chain([127, 256, 511, 512, 513]) {
            let mut ops = Vec::new();
            for _ in 0..size {
                let op = [Read(()), Root, Zip, Sum, BroadcastDivide, Other][pick(6)];
                let dst = pick(lanes);
                let a = if pick(4) == 0 { dst } else { pick(lanes) };
                let b = if pick(4) == 0 { a } else { pick(lanes) };
                ops.push((op, dst, a, b));
            }
            probe(&ops);
        }
    }
}
