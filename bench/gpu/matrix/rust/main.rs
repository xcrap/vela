//! The same loops as examples/gpu/matrix/linear.vel, on one thread or spread
//! over several. See ../../PROTOCOL.md for the arguments and the output.
//!
//! `productByRows` and `productWordsByRows` are extra references for `product` and
//! `productWords`. They add the same terms to each element in the same order, so
//! the bits are identical, but they walk both inputs along their rows, which a
//! CPU can vectorize and cache.
use std::hint::black_box;
use std::time::Instant;

fn draw(state: &mut u64) -> u64 {
    *state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
    *state
}

fn numbers(mut seed: u64, n: usize) -> Vec<f32> {
    (0..n).map(|_| (((draw(&mut seed) >> 40 & 65535) as f64 - 32768.0) / 4096.0) as f32).collect()
}

fn words(mut seed: u64, n: usize) -> Vec<u32> {
    (0..n).map(|_| (draw(&mut seed) >> 32) as u32).collect()
}

/// Gives each thread a run of whole rows of `width` elements.
fn split<T: Send>(out: &mut [T], width: usize, threads: usize, work: impl Fn(usize, &mut [T]) + Sync) {
    let rows = if width == 0 { 0 } else { out.len() / width };
    if threads < 2 || rows < 2 {
        return work(0, out);
    }
    let share = rows.div_ceil(threads);
    std::thread::scope(|scope| {
        for (i, part) in out.chunks_mut(share * width).enumerate() {
            let work = &work;
            scope.spawn(move || work(i * share, part));
        }
    });
}

fn scale_add(k: f32, x: &[f32], y: &mut [f32], threads: usize) {
    split(y, 1, threads, |first, part| {
        for (y, x) in part.iter_mut().zip(&x[first..]) {
            *y = k * *x + *y;
        }
    });
}

fn multiply(x: &[f32], y: &[f32], out: &mut [f32], threads: usize) {
    split(out, 1, threads, |first, part| {
        for ((out, x), y) in part.iter_mut().zip(&x[first..]).zip(&y[first..]) {
            *out = *x * *y;
        }
    });
}

fn times_vector(a: &[f32], x: &[f32], out: &mut [f32], threads: usize) {
    let cols = x.len();
    split(out, 1, threads, |first, part| {
        for (i, out) in part.iter_mut().enumerate() {
            let row = &a[(first + i) * cols..][..cols];
            let mut sum = 0.0f32;
            for (a, x) in row.iter().zip(x) {
                sum += *a * *x;
            }
            *out = sum;
        }
    });
}

fn product(a: &[f32], b: &[f32], inner: usize, cols: usize, out: &mut [f32], threads: usize) {
    split(out, cols, threads, |first, part| {
        for (i, line) in part.chunks_exact_mut(cols.max(1)).enumerate() {
            let row = &a[(first + i) * inner..][..inner];
            for (col, out) in line.iter_mut().enumerate() {
                let mut sum = 0.0f32;
                for (k, a) in row.iter().enumerate() {
                    sum += *a * b[k * cols + col];
                }
                *out = sum;
            }
        }
    });
}

fn product_by_rows(a: &[f32], b: &[f32], inner: usize, cols: usize, out: &mut [f32], threads: usize) {
    split(out, cols, threads, |first, part| {
        for (i, line) in part.chunks_exact_mut(cols.max(1)).enumerate() {
            let row = &a[(first + i) * inner..][..inner];
            line.fill(0.0);
            for (k, a) in row.iter().enumerate() {
                for (out, b) in line.iter_mut().zip(&b[k * cols..][..cols]) {
                    *out += *a * *b;
                }
            }
        }
    });
}

fn transpose(a: &[f32], rows: usize, cols: usize, out: &mut [f32], threads: usize) {
    split(out, rows, threads, |first, part| {
        for (i, line) in part.chunks_exact_mut(rows.max(1)).enumerate() {
            for (col, out) in line.iter_mut().enumerate() {
                *out = a[col * cols + first + i];
            }
        }
    });
}

fn product_words(a: &[u32], b: &[u32], inner: usize, cols: usize, out: &mut [u32], threads: usize) {
    split(out, cols, threads, |first, part| {
        for (i, line) in part.chunks_exact_mut(cols.max(1)).enumerate() {
            let row = &a[(first + i) * inner..][..inner];
            for (col, out) in line.iter_mut().enumerate() {
                let mut sum = 0u32;
                for (k, a) in row.iter().enumerate() {
                    sum = sum.wrapping_add(a.wrapping_mul(b[k * cols + col]));
                }
                *out = sum;
            }
        }
    });
}

fn product_words_by_rows(a: &[u32], b: &[u32], inner: usize, cols: usize, out: &mut [u32], threads: usize) {
    split(out, cols, threads, |first, part| {
        for (i, line) in part.chunks_exact_mut(cols.max(1)).enumerate() {
            let row = &a[(first + i) * inner..][..inner];
            line.fill(0);
            for (k, a) in row.iter().enumerate() {
                for (out, b) in line.iter_mut().zip(&b[k * cols..][..cols]) {
                    *out = out.wrapping_add(a.wrapping_mul(*b));
                }
            }
        }
    });
}

fn measure<T>(reps: usize, out: &mut [T], mut prepare: impl FnMut(&mut [T]), mut work: impl FnMut(&mut [T])) {
    for _ in 0..reps {
        prepare(out);
        println!("begin");
        let start = Instant::now();
        work(out);
        let spent = start.elapsed().as_nanos();
        black_box(&mut *out);
        println!("sample {spent}");
    }
}

fn checksum(values: impl Iterator<Item = u32>) -> u64 {
    values.fold(14695981039346656037, |hash, w| (hash ^ w as u64).wrapping_mul(1099511628211))
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let number = |i: usize| args.get(i).and_then(|s: &String| s.parse::<usize>().ok());
    let (Some(name), Some(n), Some(reps), Some(threads), 4) =
        (args.first(), number(1), number(2), number(3), args.len())
    else {
        eprintln!("usage: matrix WORKLOAD SIZE REPS THREADS");
        std::process::exit(2);
    };
    let hash = match name.as_str() {
        "scaleAdd" => {
            let (x, y) = (numbers(1, n), numbers(2, n));
            let mut out = y.clone();
            measure(reps, &mut out, |out| out.copy_from_slice(&y), |out| scale_add(1.7, &x, out, threads));
            checksum(out.iter().map(|x| x.to_bits()))
        }
        "multiply" => {
            let (x, y) = (numbers(1, n), numbers(2, n));
            let mut out = vec![0.0; n];
            measure(reps, &mut out, |_| (), |out| multiply(&x, &y, out, threads));
            checksum(out.iter().map(|x| x.to_bits()))
        }
        "timesVector" => {
            let (a, x) = (numbers(3, n * n), numbers(5, n));
            let mut out = vec![0.0; n];
            measure(reps, &mut out, |_| (), |out| times_vector(&a, &x, out, threads));
            checksum(out.iter().map(|x| x.to_bits()))
        }
        "product" | "productByRows" => {
            let (a, b) = (numbers(3, n * n), numbers(4, n * n));
            let mut out = vec![0.0; n * n];
            let work = if name == "product" { product } else { product_by_rows };
            measure(reps, &mut out, |_| (), |out| work(&a, &b, n, n, out, threads));
            checksum(out.iter().map(|x| x.to_bits()))
        }
        "transpose" => {
            let a = numbers(3, n * n);
            let mut out = vec![0.0; n * n];
            measure(reps, &mut out, |_| (), |out| transpose(&a, n, n, out, threads));
            checksum(out.iter().map(|x| x.to_bits()))
        }
        "productWords" | "productWordsByRows" => {
            let (a, b) = (words(6, n * n), words(7, n * n));
            let mut out = vec![0; n * n];
            let work = if name == "productWords" { product_words } else { product_words_by_rows };
            measure(reps, &mut out, |_| (), |out| work(&a, &b, n, n, out, threads));
            checksum(out.iter().copied())
        }
        _ => {
            eprintln!("unknown workload {name}");
            std::process::exit(2);
        }
    };
    println!("checksum {hash}");
}
