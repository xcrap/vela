// The Rust worker for bench/gpu/run.py, with the loops of
// examples/gpu/image/pixels.vel. SIZE is the width and the height of the image.
// Row slices let the compiler drop bounds checks. With THREADS above 1 every
// repetition splits the rows between that many scoped threads.
use std::hint::black_box;
use std::time::Instant;

fn channel(x: u32, alpha: u32) -> u32 {
    ((x & 255) * alpha + 127) / 255
}

fn premultiply(pixels: &[u32], out: &mut [u32]) {
    for (o, &p) in out.iter_mut().zip(pixels) {
        let a = p >> 24;
        *o = channel(p, a) | channel(p >> 8, a) << 8 | channel(p >> 16, a) << 16 | a << 24;
    }
}

fn luma(p: u32) -> u32 {
    ((p & 255) * 77 + (p >> 8 & 255) * 150 + (p >> 16 & 255) * 29 + 128) >> 8
}

fn grayscale(pixels: &[u32], out: &mut [u32]) {
    for (o, &p) in out.iter_mut().zip(pixels) {
        let y = luma(p);
        *o = y | y << 8 | y << 16 | p & 0xff000000;
    }
}

fn adjusted(x: u32, brightness: i64, contrast: i64) -> u32 {
    let level = (x & 255) as i64;
    ((level - 128) * contrast / 256 + 128 + brightness).clamp(0, 255) as u32
}

fn adjust(pixels: &[u32], out: &mut [u32], brightness: i64, contrast: i64) {
    for (o, &p) in out.iter_mut().zip(pixels) {
        let r = adjusted(p, brightness, contrast);
        let g = adjusted(p >> 8, brightness, contrast);
        let b = adjusted(p >> 16, brightness, contrast);
        *o = r | g << 8 | b << 16 | p & 0xff000000;
    }
}

fn covered(top: u32, bottom: u32, rest: u32) -> u32 {
    ((top & 255) + channel(bottom, rest)).min(255)
}

fn over(top: &[u32], bottom: &[u32], out: &mut [u32]) {
    for ((o, &t), &u) in out.iter_mut().zip(top).zip(bottom) {
        let rest = 255 - (t >> 24);
        let (r, g) = (covered(t, u, rest), covered(t >> 8, u >> 8, rest));
        let (b, a) = (covered(t >> 16, u >> 16, rest), covered(t >> 24, u >> 24, rest));
        *o = r | g << 8 | b << 16 | a << 24;
    }
}

fn clamped(at: usize, radius: usize, size: usize) -> usize {
    at.saturating_sub(radius).min(size - 1)
}

fn weighted(taps: impl Iterator<Item = (u32, u32)>) -> u32 {
    let (mut r, mut g, mut b, mut a) = (32768, 32768, 32768, 32768);
    for (p, w) in taps {
        r += (p & 255) * w;
        g += (p >> 8 & 255) * w;
        b += (p >> 16 & 255) * w;
        a += (p >> 24) * w;
    }
    r >> 16 | g >> 16 << 8 | b >> 16 << 16 | a >> 16 << 24
}

// Functions with neighbors fill the rows from `first` on.
fn blur_rows(pixels: &[u32], out: &mut [u32], width: usize, first: usize, weights: &[u32]) {
    let radius = weights.len() / 2;
    for (y, line) in out.chunks_exact_mut(width).enumerate() {
        let row = &pixels[(first + y) * width..][..width];
        for (x, o) in line.iter_mut().enumerate() {
            *o = weighted(weights.iter().enumerate().map(|(k, &w)| (row[clamped(x + k, radius, width)], w)));
        }
    }
}

fn blur_columns(pixels: &[u32], out: &mut [u32], width: usize, first: usize, weights: &[u32]) {
    let (radius, height) = (weights.len() / 2, pixels.len() / width);
    for (y, line) in out.chunks_exact_mut(width).enumerate() {
        for (x, o) in line.iter_mut().enumerate() {
            *o = weighted(weights.iter().enumerate()
                .map(|(k, &w)| (pixels[clamped(first + y + k, radius, height) * width + x], w)));
        }
    }
}

fn sobel(plane: &[u8], out: &mut [u8], width: usize, first: usize) {
    let height = plane.len() / width;
    let row = |y: usize| &plane[clamped(y, 1, height) * width..][..width];
    for (y, line) in out.chunks_exact_mut(width).enumerate() {
        let (above, here, below) = (row(first + y), row(first + y + 1), row(first + y + 2));
        for (x, o) in line.iter_mut().enumerate() {
            let (left, right) = (clamped(x, 1, width), clamped(x + 2, 1, width));
            let at = |line: &[u8], x: usize| line[x] as i64;
            let (nw, ne, sw, se) = (at(above, left), at(above, right), at(below, left), at(below, right));
            let across = ne - nw + (at(here, right) - at(here, left)) * 2 + se - sw;
            let down = sw - nw + (at(below, x) - at(above, x)) * 2 + se - ne;
            *o = (across.abs() + down.abs()).min(255) as u8;
        }
    }
}

fn convolve(pixels: &[u32], out: &mut [u32], width: usize, first: usize, weights: &[i64; 25], divisor: i64, offset: i64) {
    let height = pixels.len() / width;
    for (y, line) in out.chunks_exact_mut(width).enumerate() {
        for (x, o) in line.iter_mut().enumerate() {
            let mut sum = [0i64; 3];
            for j in 0..5 {
                let row = &pixels[clamped(first + y + j, 2, height) * width..][..width];
                for i in 0..5 {
                    let (p, w) = (row[clamped(x + i, 2, width)], weights[j * 5 + i]);
                    sum[0] += (p & 255) as i64 * w;
                    sum[1] += (p >> 8 & 255) as i64 * w;
                    sum[2] += (p >> 16 & 255) as i64 * w;
                }
            }
            let [r, g, b] = sum.map(|s| (s / divisor + offset).clamp(0, 255) as u32);
            *o = r | g << 8 | b << 16 | pixels[(first + y) * width + x] & 0xff000000;
        }
    }
}

fn mandelbrot(out: &mut [u32], width: usize, height: usize, first: usize, center: (f32, f32), scale: f32, limit: u32) {
    let left = center.0 - (width as f64 * 0.5) as f32 * scale;
    let top = center.1 - (height as f64 * 0.5) as f32 * scale;
    for (y, line) in out.chunks_exact_mut(width).enumerate() {
        for (x, o) in line.iter_mut().enumerate() {
            let (cx, cy) = (left + x as f32 * scale, top + (first + y) as f32 * scale);
            let (mut zx, mut zy, mut steps) = (0f32, 0f32, limit);
            for n in 0..limit {
                let (xx, yy) = (zx * zx, zy * zy);
                if xx + yy > 4.0 {
                    steps = n;
                    break;
                }
                zy = 2.0 * zx * zy + cy;
                zx = xx - yy + cx;
            }
            *o = 0xff000000;
            if steps != limit {
                *o |= steps * 9 & 255 | (steps * 5 + 40 & 255) << 8 | (steps * 3 + 90 & 255) << 16;
            }
        }
    }
}

type Bins = [u32; 768];

fn count(pixels: &[u32]) -> Bins {
    let mut bins = [0; 768];
    for &p in pixels {
        bins[(p & 255) as usize] += 1;
        bins[(p >> 8 & 255) as usize + 256] += 1;
        bins[(p >> 16 & 255) as usize + 512] += 1;
    }
    bins
}

fn merge(all: &[Bins]) -> Bins {
    let mut bins = [0; 768];
    for part in all {
        bins.iter_mut().zip(part).for_each(|(b, p)| *b += p);
    }
    bins
}

// Four tables in turn, so that equal neighbors do not wait for one counter.
fn count_split(pixels: &[u32]) -> Bins {
    let groups = pixels.chunks_exact(4);
    let mut tables = [count(groups.remainder()), [0; 768], [0; 768], [0; 768]];
    for group in groups {
        for (bins, &p) in tables.iter_mut().zip(group) {
            bins[(p & 255) as usize] += 1;
            bins[(p >> 8 & 255) as usize + 256] += 1;
            bins[(p >> 16 & 255) as usize + 512] += 1;
        }
    }
    merge(&tables)
}

// One histogram per thread, added up at the end.
fn histogram(pixels: &[u32], threads: usize, count: fn(&[u32]) -> Bins) -> Bins {
    if threads == 1 {
        return count(pixels);
    }
    std::thread::scope(|scope| {
        let parts: Vec<_> = pixels.chunks(pixels.len().div_ceil(threads))
            .map(|part| scope.spawn(move || count(part))).collect();
        merge(&parts.into_iter().map(|part| part.join().unwrap()).collect::<Vec<_>>())
    })
}

fn levels(bins: &[u32]) -> (u32, u32) {
    let skip = bins.iter().map(|&n| n as u64).sum::<u64>() / 200;
    let (mut low, mut seen) = (0, bins[0] as u64);
    while low < 255 && seen <= skip {
        low += 1;
        seen += bins[low] as u64;
    }
    let (mut high, mut seen) = (255, bins[255] as u64);
    while high > low && seen <= skip {
        high -= 1;
        seen += bins[high] as u64;
    }
    (low as u32, high as u32)
}

fn stretch_curve(bins: &Bins) -> Bins {
    let mut curve = [0; 768];
    for (new, bins) in curve.chunks_exact_mut(256).zip(bins.chunks_exact(256)) {
        let (low, high) = levels(bins);
        let span = high - low;
        for (v, level) in (0u32..).zip(new) {
            *level = if span == 0 { v } else { ((v.clamp(low, high) - low) * 255 + span / 2) / span };
        }
    }
    curve
}

fn recolor(pixels: &[u32], curve: &Bins, out: &mut [u32]) {
    for (o, &p) in out.iter_mut().zip(pixels) {
        let r = curve[(p & 255) as usize];
        let g = curve[(p >> 8 & 255) as usize + 256];
        let b = curve[(p >> 16 & 255) as usize + 512];
        *o = r | g << 8 | b << 16 | p & 0xff000000;
    }
}

// An image of `colors` different pixels in random order.
fn palette(count: usize, colors: u64) -> Vec<u32> {
    let mut state = 777u64;
    (0..count).map(|_| {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((state >> 33) % colors + 1).wrapping_mul(2654435761) as u32
    }).collect()
}

fn mixed(x: u32, y: u32, seed: u32) -> u32 {
    let mut h = x.wrapping_mul(73856093) ^ y.wrapping_mul(19349663) ^ seed;
    h = (h ^ h >> 15).wrapping_mul(2246822519);
    h = (h ^ h >> 13).wrapping_mul(3266489917);
    h ^ h >> 16
}

fn card(side: usize, seed: u32) -> Vec<u32> {
    let mut out = Vec::with_capacity(side * side);
    for y in 0..side {
        for x in 0..side {
            let noise = mixed(x as u32, y as u32, seed);
            let (mut r, g) = ((x * 240 / side) as u32, (y * 240 / side) as u32);
            let mut b = (x + y & 127) as u32 + 64;
            let (dx, dy) = ((x & 63) as i64 - 32, (y & 63) as i64 - 32);
            if dx * dx + dy * dy < 500 {
                r = 240 - r;
                b = 20;
            }
            let a = if ((x >> 6) + (y >> 6)) % 3 == 0 { noise >> 24 } else { 255 };
            let (r, g, b) = (r + (noise & 15), g + (noise >> 4 & 15), b + (noise >> 8 & 15));
            out.push(r | g << 8 | b << 16 | a << 24);
        }
    }
    out
}

fn checksum<T: Copy + Into<u64>>(data: &[T]) -> u64 {
    data.iter().fold(14695981039346656037, |h, &v| (h ^ v.into()).wrapping_mul(1099511628211))
}

// Runs work(first row, rows) over all rows, on this thread or on scoped ones.
fn rows<T: Send>(out: &mut [T], width: usize, threads: usize, work: impl Fn(usize, &mut [T]) + Sync) {
    if threads == 1 {
        return work(0, out);
    }
    let each = (out.len() / width).div_ceil(threads);
    std::thread::scope(|scope| {
        for (n, part) in out.chunks_mut(each * width).enumerate() {
            let work = &work;
            scope.spawn(move || work(n * each, part));
        }
    });
}

fn measure(reps: usize, mut run: impl FnMut()) {
    for _ in 0..reps {
        println!("begin");
        let start = Instant::now();
        run();
        println!("sample {}", start.elapsed().as_nanos());
    }
}

fn usage() -> ! {
    eprintln!("usage: WORKLOAD SIZE REPS [THREADS]");
    std::process::exit(1)
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let number = |n: usize| args.get(n).and_then(|v| v.parse::<usize>().ok()).filter(|&v| v > 0);
    let (Some(side), Some(reps)) = (number(1), number(2)) else { usage() };
    let threads = if args.len() > 3 { number(3).unwrap_or_else(|| usage()) } else { 1 };
    if side > 4095 || args.len() > 4 {
        usage();
    }
    let image = card(side, 7);
    let mut out = vec![0u32; side * side];
    if let Some(frames) = args[0].strip_prefix("pipeline:") {
        let Some(frames) = frames.parse::<i64>().ok().filter(|&f| f > 0) else { usage() };
        let mut top = vec![0u32; side * side];
        premultiply(&card(side, 11), &mut top);
        let weights = black_box(vec![256u32, 2048, 7168, 14336, 17920, 14336, 7168, 2048, 256]);
        let mut h = 0u64;
        measure(reps, || {
            // Allocated here, as in the Vela program.
            let (mut a, mut between) = (vec![0u32; side * side], vec![0u32; side * side]);
            let (mut blurred, mut ready) = (vec![0u32; side * side], vec![0u32; side * side]);
            h = 14695981039346656037;
            for f in 0..frames {
                rows(&mut a, side, threads, |y, o| adjust(&image[y * side..][..o.len()], o, f % 32 - 16, 320));
                rows(&mut between, side, threads, |y, o| blur_rows(&a, o, side, y, &weights));
                rows(&mut blurred, side, threads, |y, o| blur_columns(&between, o, side, y, &weights));
                rows(&mut ready, side, threads, |y, o| premultiply(&blurred[y * side..][..o.len()], o));
                rows(&mut out, side, threads, |y, o| {
                    let n = o.len();
                    over(&top[y * side..][..n], &ready[y * side..][..n], o)
                });
                // Every 16th pixel stands for writing the frame.
                for &p in out.iter().step_by(16) {
                    h = (h ^ p as u64).wrapping_mul(1099511628211);
                }
            }
            black_box(&mut h);
        });
        return println!("checksum {h}");
    }
    let (kind, colors) = args[0].split_once(':').map_or((args[0].as_str(), None), |(k, n)| (k, Some(n)));
    // The Split workloads use the better order for one thread.
    let (kind, count) = match kind {
        "histogramSplit" => ("histogram", count_split as fn(&[u32]) -> Bins),
        "stretchSplit" => ("stretch", count_split as _),
        _ => (kind, count as _),
    };
    if kind == "histogram" {
        let image = match colors.map(|n| n.parse::<u64>().ok().filter(|&n| n > 0)) {
            None => image,
            Some(Some(n)) => palette(side * side, n),
            Some(None) => usage(),
        };
        let mut bins = [0; 768];
        measure(reps, || bins = black_box(histogram(black_box(&image), threads, count)));
        return println!("checksum {}", checksum(&bins));
    }
    match if colors.is_some() { "" } else { kind } {
        "stretch" => {
            let mut pale = vec![0u32; side * side];
            adjust(&image, &mut pale, 30, 96);
            measure(reps, || {
                let curve = stretch_curve(&histogram(black_box(&pale), threads, count));
                rows(&mut out, side, threads, |y, o| recolor(&pale[y * side..][..o.len()], &curve, o));
                black_box(&mut out);
            })
        }
        "premultiply" => measure(reps, || {
            rows(&mut out, side, threads, |y, o| premultiply(&black_box(&image)[y * side..][..o.len()], o));
            black_box(&mut out);
        }),
        "grayscale" => measure(reps, || {
            rows(&mut out, side, threads, |y, o| grayscale(&black_box(&image)[y * side..][..o.len()], o));
            black_box(&mut out);
        }),
        "adjust" => measure(reps, || {
            let (brightness, contrast) = black_box((12, 320));
            rows(&mut out, side, threads, |y, o| adjust(&image[y * side..][..o.len()], o, brightness, contrast));
            black_box(&mut out);
        }),
        "over" => {
            let (mut top, mut bottom) = (vec![0; side * side], vec![0; side * side]);
            premultiply(&image, &mut top);
            premultiply(&card(side, 11), &mut bottom);
            measure(reps, || {
                rows(&mut out, side, threads, |y, o| {
                    let n = o.len();
                    over(&black_box(&top)[y * side..][..n], &bottom[y * side..][..n], o)
                });
                black_box(&mut out);
            })
        }
        "blur" => {
            let weights = black_box(vec![256u32, 2048, 7168, 14336, 17920, 14336, 7168, 2048, 256]);
            let mut between = vec![0u32; side * side];
            measure(reps, || {
                rows(&mut between, side, threads, |y, o| blur_rows(&image, o, side, y, &weights));
                rows(&mut out, side, threads, |y, o| blur_columns(&between, o, side, y, &weights));
                black_box(&mut out);
            })
        }
        "sobel" => {
            let plane: Vec<u8> = image.iter().map(|&p| luma(p) as u8).collect();
            let mut edges = vec![0u8; side * side];
            measure(reps, || {
                rows(&mut edges, side, threads, |y, o| sobel(black_box(&plane), o, side, y));
                black_box(&mut edges);
            });
            return println!("checksum {}", checksum(&edges));
        }
        "convolve" => {
            let weights = black_box(std::array::from_fn(|k| (k * 7 % 11) as i64 - 4));
            let (divisor, offset) = black_box((25, 16));
            measure(reps, || {
                rows(&mut out, side, threads, |y, o| convolve(&image, o, side, y, &weights, divisor, offset));
                black_box(&mut out);
            })
        }
        "mandelbrot" => {
            let scale = black_box((3.2 / side as f64) as f32);
            measure(reps, || {
                rows(&mut out, side, threads, |y, o| mandelbrot(o, side, side, y, (-0.6, 0.0), scale, 256));
                black_box(&mut out);
            })
        }
        _ => usage(),
    }
    println!("checksum {}", checksum(&out));
}
