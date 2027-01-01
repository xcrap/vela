use gpui::{px, relative, size, AvailableSpace, BenchAppContext, Display, FlexDirection, Style};
unsafe extern "C" { fn clock_gettime_nsec_np(clock: u32) -> u64; }
fn now() -> u64 { unsafe { clock_gettime_nsec_np(16) } }

fn block(fraction: f32, height: f32) -> Style {
    Style {
        display: Display::Flex,
        size: size(relative(fraction).into(), px(height).into()),
        ..Default::default()
    }
}

// Criterion provides a real headless window. Run in --test mode once.
// Measure only the public engine call with the same clock as the other adapters.
#[gpui::bench(inputs = [30usize, 300, 3000], input_name = "rows", group = "Resize")]
fn resize(rows: &usize, cx: &mut BenchAppContext) {
    let n = *rows;
    let mut window = cx.add_empty_window();
    window.update(|window, cx| {
        let height = (40 + 44*n) as f32;
        let mut lines = vec![window.request_layout(block(1.,40.), [], cx)];
        let mut cells = Vec::new();
        for _ in 0..n {
            let row = [();5].map(|_| window.request_layout(block(0.2,44.), [], cx));
            lines.push(window.request_layout(block(1.,44.), row, cx));
            cells.extend(row);
        }
        let root = window.request_layout(Style {
            flex_direction: FlexDirection::Column,
            ..block(1.,height)
        }, lines.iter().copied(), cx);
        for step in 0..24 {
            let w = 1100 + step*75%400;
            let width = w as f32;
            let space = size(AvailableSpace::Definite(px(width)), AvailableSpace::Definite(px(height)));
            let start = now();
            window.compute_layout(root, space, cx);
            let spent = now() - start;
            let mut check = |id, x, y, w, h| {
                let b = window.layout_bounds(id);
                assert_eq!((b.origin.x,b.origin.y,b.size.width,b.size.height), (px(x),px(y),px(w),px(h)));
            };
            check(root, 0., 0., width, height);
            check(lines[0], 0., 0., width, 40.);
            for i in 0..n {
                let y = (40 + 44*i) as f32;
                check(lines[i+1], 0., y, width, 44.);
                for j in 0..5 {
                    check(cells[5*i+j], j as f32*(width/5.), y, width/5., 44.);
                }
            }
            eprintln!("SAMPLE {n} {step} {w} {spent}");
        }
    });
    cx.bench_iter(|_| {});
}
gpui::bench_group! { name = benches; config = criterion::Criterion::default().without_plots(); targets = resize }
gpui::bench_main!(benches);
