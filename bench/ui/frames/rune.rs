#![allow(unsafe_code)]
include!("common.inc");
use rune_core::tok::{Family, TextStyle};
use rune_layout::prelude::*;
use rune_render_core::{Instance, KIND_RECT, NO_CLIP, OFFSCREEN_FORMAT, Offscreen, Renderer};
use rune_text::{Atlas, TextSystem};

fn block(
    store: &mut LayoutStore,
    id: &mut u32,
    fraction: f32,
    height: f32,
    kids: &[SlotId],
    column: bool,
) -> SlotId {
    let mut style = LayoutStyle::rune_base(if column {
        FlexDirection::Column
    } else {
        FlexDirection::Row
    });
    style.set_size(Size::new(percent(fraction), length(height)));
    let mark = store.begin_children();
    for &kid in kids {
        store.push_child(kid);
    }
    *id += 1;
    store
        .sync_node(*id as u64, *id - 1, style, None, false, mark, false)
        .0
}

fn main() {
    let mut st = LayoutStore::new();
    st.begin_commit();
    let mut id = 0;
    let mut lines = Vec::new();
    let mut cells = Vec::new();
    for _ in 0..ROWS {
        let row = [(); COLS].map(|_| block(&mut st, &mut id, 1. / COLS as f32, 16., &[], false));
        lines.push(block(&mut st, &mut id, 1., 16., &row, false));
        cells.extend(row);
    }
    let root = block(&mut st, &mut id, 1., HEIGHT as f32, &lines, true);
    st.finish_flatten();
    let mut desc = rune_gpu::InstanceDescriptor::new_without_display_handle();
    desc.backends = rune_gpu::Backends::METAL;
    let instance = rune_gpu::Instance::new(desc);
    let pick = rune_gpu::pick::pick(&instance, None, false).unwrap();
    let limits = rune_gpu::Limits::downlevel_defaults()
        .using_resolution(pick.adapter.limits())
        .using_alignment(pick.adapter.limits());
    let (device, queue) =
        rune_core::task::block_on(pick.adapter.request_device(&rune_gpu::DeviceDescriptor {
            required_features: rune_gpu::backend::free_features(&pick.adapter),
            required_limits: limits,
            ..Default::default()
        }))
        .unwrap();
    let mut renderer = Renderer::new(&device, OFFSCREEN_FORMAT);
    let mut atlas = Atlas::new();
    let target = Offscreen::new(&device, WIDTH as u32, HEIGHT as u32);
    let mut items = Vec::with_capacity(COUNT + 1);
    frames(
        |width, out| {
            let space = Size::new(
                AvailableSpace::Definite(width as f32),
                AvailableSpace::Definite(HEIGHT as f32),
            );
            st.compute_layout(root, space, |inp, _, style| {
                rune_layout::compute_leaf_layout(inp, style, |_, _| Size::ZERO)
            });
            for (i, &key) in cells.iter().enumerate() {
                let p = st.box_layout(lines[i / COLS]);
                let b = st.box_layout(key);
                out.push([
                    (p.x + b.x) as u32,
                    (p.y + b.y) as u32,
                    b.w as u32,
                    b.h as u32,
                ]);
            }
        },
        |rects, selected, invert| {
            items.clear();
            let mut add = |bounds: Rect, fill: [f32; 4]| {
                items.push(Instance {
                    rect: bounds.map(|x| x as f32),
                    radii: [0.; 4],
                    fill,
                    border: [0.; 4],
                    params: [0., KIND_RECT, 0., 1.],
                    uv: [0.; 4],
                    clip: NO_CLIP,
                    fade: [0; 4],
                })
            };
            add([0, 0, WIDTH as u32, HEIGHT as u32], [0., 0., 0., 1.]);
            for (i, &rect) in rects.iter().enumerate() {
                let on = (i + i / COLS) % 2 == 1;
                add(
                    rect,
                    if selected[i] {
                        [0., 1., 0., 1.]
                    } else if on != invert {
                        [1.; 4]
                    } else {
                        [0., 0., 0., 1.]
                    },
                );
            }
            renderer.prepare(
                &device,
                &queue,
                &mut atlas,
                &items,
                (WIDTH as u32, HEIGHT as u32),
            );
            let mut enc = device.create_command_encoder(&Default::default());
            renderer.draw_target_range_with(
                &mut enc,
                &target.view,
                OFFSCREEN_FORMAT,
                rune_gpu::LoadOp::Clear(rune_gpu::Color::BLACK),
                0..items.len() as u32,
                &mut |_, _| {},
            );
            target.copy(&mut enc);
            renderer.submit(&queue, enc);
            target.read(&device)
        },
        |image| image,
    );
    let mut system = TextSystem::default();
    let names = system.add_font_bytes(std::fs::read("Arial.ttf").unwrap());
    assert!(names.iter().any(|name| name == "Arial"));
    let style = TextStyle::new(20., 400.).family(Family::Named("Arial"));
    text_cases::<String, _>(
        |input| {
            let mut out = Vec::with_capacity(input.len());
            for label in input {
                out.push(system.layout_rich(label, &[], style, 1., None));
            }
            out
        },
        |line| {
            assert_eq!(line.lines().len(), 1);
            for g in line
                .lines()
                .next()
                .unwrap()
                .glyph_runs()
                .flat_map(|run| run.positioned_glyphs())
            {
                eprintln!("GL {} {} {}", g.id, g.x, g.y);
            }
        },
    );
}
