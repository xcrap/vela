#![allow(unsafe_code)] // Darwin thread CPU clock at the benchmark boundary.
use rune_layout::prelude::*;
unsafe extern "C" { fn clock_gettime_nsec_np(clock: u32) -> u64; }
fn now() -> u64 { unsafe { clock_gettime_nsec_np(16) } }

fn block(store: &mut LayoutStore, index: &mut u32, width: f32, height: f32, kids: &[SlotId], column: bool) -> SlotId {
    let mut style = LayoutStyle::rune_base(if column {FlexDirection::Column} else {FlexDirection::Row});
    style.set_size(Size::new(percent(width), length(height)));
    let mark = store.begin_children();
    for &kid in kids { store.push_child(kid); }
    *index += 1;
    store.sync_node(*index as u64, *index - 1, style, None, false, mark, false).0
}

fn main() {
    for n in [30usize,300,3000] {
        let height = (40 + 44*n) as f32;
        let mut st = LayoutStore::new();
        st.begin_commit();
        let mut index = 0;
        let mut lines = vec![block(&mut st, &mut index, 1., 40., &[], false)];
        let mut cells = Vec::new();
        for _ in 0..n {
            let row = [();5].map(|_| block(&mut st, &mut index, 0.2, 44., &[], false));
            lines.push(block(&mut st, &mut index, 1., 44., &row, false));
            cells.extend(row);
        }
        let root = block(&mut st, &mut index, 1., height, &lines, true);
        st.finish_flatten();
        for step in 0..24 {
            let w = 1100 + step*75%400;
            let width = w as f32;
            let space = Size::new(AvailableSpace::Definite(width), AvailableSpace::Definite(height));
            let start = now();
            st.compute_layout(root, space, |inp, _, style| {
                rune_layout::compute_leaf_layout(inp, style, |_, _| Size::ZERO)
            });
            let spent = now() - start;
            let check = |id, x, y, w, h| {
                let b = st.box_layout(id);
                assert_eq!((b.x,b.y,b.w,b.h), (x,y,w,h));
            };
            check(root, 0., 0., width, height);
            check(lines[0], 0., 0., width, 40.);
            for i in 0..n {
                let y = (40 + 44*i) as f32;
                check(lines[i+1], 0., y, width, 44.);
                for j in 0..5 {
                    // Rune's child coordinates are parent relative.
                    check(cells[5*i+j], j as f32*(width/5.), 0., width/5., 44.);
                }
            }
            eprintln!("SAMPLE {n} {step} {w} {spent}");
        }
    }
}
