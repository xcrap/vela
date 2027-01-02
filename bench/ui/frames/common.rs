// The same script drives the GPUI and Rune adapters. All coordinates are
// integral points at scale 1. Clock IDs are Darwin uptime and thread CPU.
unsafe extern "C" {
    fn clock_gettime_nsec_np(clock: u32) -> u64;
}
fn cpu() -> u64 {
    unsafe { clock_gettime_nsec_np(16) }
}
fn wall() -> u64 {
    unsafe { clock_gettime_nsec_np(8) }
}

const COLS: usize = 32;
const ROWS: usize = 24;
const COUNT: usize = ROWS * COLS;
const WIDTH: usize = 640;
const HEIGHT: usize = 384;
type Rect = [u32; 4];

fn frames<T>(
    mut layout: impl FnMut(u32, &mut Vec<Rect>),
    mut paint: impl FnMut(&[Rect], &[bool], bool) -> T,
    bytes: impl Fn(&T) -> &[u8],
) {
    use std::io::Write;
    let mut file = std::io::BufWriter::new(std::fs::File::create("frames.bin").unwrap());
    for kind in ["gpu", "seats", "editor"] {
        let interactive = kind != "gpu";
        let mut anchor: usize = 0;
        let mut cells = Vec::with_capacity(COUNT);
        let mut occupied = [false; COUNT];
        let mut width = 640;
        layout(width, &mut cells);
        for step in 0..24 {
            let x = (step * 107 + 37) % width;
            let y = (step * 53 + 7) % 384;
            let start = wall();
            let begin = cpu();
            if interactive {
                let hit = cells
                    .iter()
                    .position(|&[a, b, w, h]| x >= a && x < a + w && y >= b && y < b + h)
                    .unwrap();
                if kind == "editor" {
                    // Invert the inclusive rectangle dragged from the previous point.
                    let (a, b) = (anchor % COLS, anchor / COLS);
                    let (c, d) = (hit % COLS, hit / COLS);
                    for row in b.min(d)..=b.max(d) {
                        for col in a.min(c)..=a.max(c) {
                            let i = row * COLS + col;
                            occupied[i] = !occupied[i];
                        }
                    }
                    anchor = hit;
                } else {
                    occupied[hit] = !occupied[hit];
                }
                width = if width == 640 { 512 } else { 640 };
                cells.clear();
                layout(width, &mut cells);
            }
            let image = paint(&cells, &occupied, !interactive && step % 2 == 1);
            let elapsed = cpu() - begin;
            let total = wall() - start;
            assert_eq!(cells.len(), COUNT);
            let pixels = bytes(&image);
            assert_eq!(pixels.len(), WIDTH * HEIGHT * 4);
            file.write_all(pixels).unwrap();
            eprintln!("FRAME {kind} {step} {elapsed} {total}");
        }
    }
    file.flush().unwrap();
}

fn route(i: usize) -> String {
    let a = [
        "Porto",
        "Pico",
        "São Jorge",
        "Horta",
        "Faial",
        "Lisboa",
        "Évora",
        "Faro",
    ];
    let b = [
        "Κως",
        "Ρόδος",
        "Νάξος",
        "Πάρος",
        "Σάμος",
        "Κρήτη",
        "Χίος",
        "Θήρα",
    ];
    let c = [
        "بيروت",
        "دمشق",
        "عمان",
        "الدوحة",
        "القاهرة",
        "دبي",
        "الرياض",
        "جدة",
        "بغداد",
        "تونس",
        "مسقط",
        "الرباط",
    ];
    format!("{} / {} / {}", a[i % 8], b[i / 8 % 8], c[i / 64])
}

fn text_cases<S: From<String>, T>(
    mut shape: impl FnMut(&[S]) -> Vec<T>,
    mut verify: impl FnMut(&T),
) {
    for (name, stem) in [
        ("latin", "Café Αθήνα Мир "),
        ("marks", "Café ä ñ "),
        ("hebrew", "שלום עולם "),
        ("arabic", "سلام عليكم "),
        ("routes", ""),
    ] {
        for step in 0..24 {
            let input: Vec<_> = (0..32)
                .map(|k| {
                    S::from(if name == "routes" {
                        route(step * 32 + k)
                    } else {
                        format!("{stem}{}", 1000000 + step * 32 + k)
                    })
                })
                .collect();
            let start = wall();
            let begin = cpu();
            let output = shape(&input);
            let elapsed = cpu() - begin;
            let total = wall() - start;
            assert_eq!(output.len(), 32);
            for line in &output {
                verify(line);
                eprintln!("END");
            }
            eprintln!("FRAME {name} {step} {elapsed} {total}");
        }
    }
}
