use gpui::{px, font, BenchAppContext, SharedString, TextRun, WindowTextSystem};
use std::borrow::Cow;
unsafe extern "C" { fn clock_gettime_nsec_np(clock: u32) -> u64; }
fn now() -> u64 { unsafe { clock_gettime_nsec_np(16) } }

#[gpui::bench(inputs = [false,true], input_name = "warm", group = "OrderText")]
fn labels(warm: &bool, cx: &mut BenchAppContext) {
    let system = cx.read(|app| app.text_system().clone());
    system.add_fonts(vec![Cow::Owned(std::fs::read("IBMPlexSans-Regular.ttf").unwrap())]).unwrap();
    let window = WindowTextSystem::new(system);
    let runs = [TextRun { len:10, font:font("IBM Plex Sans"), ..Default::default() }];
    let kind = if *warm {"warm"} else {"cold"};
    for step in 0..24 {
        let input: Vec<_> = (0..64).map(|k| {
            let id = if *warm {1234567890} else {1000000000 + (step*64+k)*7919};
            SharedString::from(id.to_string())
        }).collect();
        let start = now();
        let mut output = Vec::with_capacity(input.len());
        for label in &input {
            output.push(window.layout_line(label, px(16.), &runs, None));
        }
        let spent = now()-start;
        for (s,line) in input.iter().zip(output) {
            let mut count = 0;
            for g in line.runs.iter().flat_map(|run| run.glyphs.iter()) {
                let digit = s.as_bytes()[count]-b'0';
                assert_eq!(g.id.0, if digit == 0 {59} else {61+digit as u32});
                let x = f32::from(g.position.x);
                assert!((x-count as f32*9.6).abs()<0.1, "glyph {count} at {x}");
                count += 1;
            }
            assert_eq!(count,10);
        }
        eprintln!("TEXT {kind} {step} 64 {spent}");
    }
    cx.bench_iter(|_| {});
}
gpui::bench_group! { name = benches; config = criterion::Criterion::default().without_plots(); targets = labels }
gpui::bench_main!(benches);
