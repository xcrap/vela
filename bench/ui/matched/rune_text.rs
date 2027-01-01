#![allow(unsafe_code)] // Darwin CPU clock at the benchmark boundary.
use rune_core::tok::{Family, TextStyle};
use rune_text::TextSystem;
unsafe extern "C" { fn clock_gettime_nsec_np(clock: u32) -> u64; }
fn now() -> u64 { unsafe { clock_gettime_nsec_np(16) } }

fn main() {
    let mut system = TextSystem::default();
    let names = system.add_font_bytes(std::fs::read("IBMPlexSans-Regular.ttf").unwrap());
    assert!(names.iter().any(|n| n == "IBM Plex Sans"));
    let style = TextStyle::new(16.,400.).family(Family::Named("IBM Plex Sans"));
    for warm in [false,true] {
        let kind = if warm {"warm"} else {"cold"};
        for step in 0..24 {
            let input: Vec<_> = (0..64).map(|k| {
                let id = if warm {1234567890} else {1000000000 + (step*64+k)*7919};
                id.to_string()
            }).collect();
            let start = now();
            let mut output = Vec::with_capacity(input.len());
            for label in &input {
                output.push(system.layout_rich(label, &[], style, 1., None));
            }
            let spent = now()-start;
            for (s,line) in input.iter().zip(output) {
                assert_eq!(line.lines().len(), 1);
                let mut count = 0;
                for g in line.lines().next().unwrap().glyph_runs().flat_map(|run| run.positioned_glyphs()) {
                    let digit = s.as_bytes()[count]-b'0';
                    assert_eq!(g.id, if digit == 0 {59} else {61+digit as u32});
                    assert!((g.x-count as f32*9.6).abs()<0.1, "glyph {count} at {}",g.x);
                    count += 1;
                }
                assert_eq!(count,10);
            }
            eprintln!("TEXT {kind} {step} 64 {spent}");
        }
    }
}
