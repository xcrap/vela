include!("common.inc");
use gpui::{
    AvailableSpace, BenchAppContext, BorderStyle, Bounds, ContentMask, Corners, DevicePixels,
    Display, Edges, FlexDirection, Hsla, Point, Quad, Scene, SharedString, Style, TextRun,
    WindowTextSystem, font, px, relative, size,
};
use std::borrow::Cow;

fn block(fraction: f32, height: f32) -> Style {
    Style {
        display: Display::Flex,
        size: size(relative(fraction).into(), px(height).into()),
        ..Default::default()
    }
}

fn solid([x, y, w, h]: Rect, color: Hsla) -> Quad {
    let bounds = Bounds {
        origin: Point {
            x: (x as f32).into(),
            y: (y as f32).into(),
        },
        size: size((w as f32).into(), (h as f32).into()),
    };
    Quad {
        order: 0,
        border_style: BorderStyle::Solid,
        bounds,
        content_mask: ContentMask { bounds },
        background: color.into(),
        border_color: color,
        corner_radii: Corners::default(),
        border_widths: Edges::default(),
    }
}

#[gpui::bench(inputs = [0usize], input_name = "trial", group = "Frames")]
fn sample(_trial: &usize, cx: &mut BenchAppContext) {
    let mut window = cx.add_empty_window();
    let mut renderer = gpui_platform::current_headless_renderer().unwrap().unwrap();
    window.update(|window, cx| {
        let mut lines = Vec::new();
        let mut cells = Vec::new();
        for _ in 0..ROWS {
            let row =
                [(); COLS].map(|_| window.request_layout(block(1. / COLS as f32, 16.), [], cx));
            lines.push(window.request_layout(block(1., 16.), row, cx));
            cells.extend(row);
        }
        let root = window.request_layout(
            Style {
                flex_direction: FlexDirection::Column,
                ..block(1., HEIGHT as f32)
            },
            lines.iter().copied(),
            cx,
        );
        let mut scene = Scene::default();
        frames(
            |width, out| {
                let space = size(
                    AvailableSpace::Definite(px(width as f32)),
                    AvailableSpace::Definite(px(HEIGHT as f32)),
                );
                window.compute_layout(root, space, cx);
                for &key in &cells {
                    let b = window.layout_bounds(key);
                    out.push(
                        [b.origin.x, b.origin.y, b.size.width, b.size.height]
                            .map(|v| f32::from(v) as u32),
                    );
                }
            },
            |rects, selected, invert| {
                scene.clear();
                scene.insert_primitive(solid([0, 0, WIDTH as u32, HEIGHT as u32], gpui::black()));
                for (i, &rect) in rects.iter().enumerate() {
                    let on = (i + i / COLS) % 2 == 1;
                    let color = if selected[i] {
                        gpui::rgb(0x00ff00).into()
                    } else if on != invert {
                        gpui::white()
                    } else {
                        gpui::black()
                    };
                    scene.insert_primitive(solid(rect, color));
                }
                scene.finish();
                renderer
                    .render_scene_to_image(
                        &scene,
                        size(DevicePixels(WIDTH as i32), DevicePixels(HEIGHT as i32)),
                    )
                    .unwrap()
            },
            |image| image.pixels().as_flattened(),
        );
    });
    let system = cx.read(|app| app.text_system().clone());
    system
        .add_fonts(vec![Cow::Owned(std::fs::read("Arial.ttf").unwrap())])
        .unwrap();
    let window = WindowTextSystem::new(system);
    let mut runs = [TextRun {
        len: 0,
        font: font("Arial"),
        ..Default::default()
    }];
    text_cases::<SharedString, _>(
        |input| {
            let mut out = Vec::with_capacity(input.len());
            for label in input {
                runs[0].len = label.len();
                out.push(window.layout_line(label, px(20.), &runs, None));
            }
            out
        },
        |line| {
            for g in line.runs.iter().flat_map(|run| run.glyphs.iter()) {
                eprintln!(
                    "GL {} {} {}",
                    g.id.0,
                    f32::from(g.position.x),
                    f32::from(g.position.y)
                );
            }
        },
    );
    cx.bench_iter(|_| {});
}
gpui::bench_group! { name = benches; config = criterion::Criterion::default().without_plots(); targets = sample }
gpui::bench_main!(benches);
