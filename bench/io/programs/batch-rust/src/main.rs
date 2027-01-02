// The same per-file work as batch.vel. rayon schedules it and collect
// keeps the input order. hash|copy LIST WORKERS [WINDOW]. With a window, the
// results come back that many files at a time. For copies this needs less memory
// and CPU time, but workers wait at the end of each window. One worker runs a
// plain loop without a thread pool.
use rayon::prelude::*;

fn hash(path: &str) -> Result<u64, std::io::Error> {
    let data = std::fs::read(path)?;
    Ok(data.iter().fold(14_695_981_039_346_656_037u64, |h, &c| {
        (h ^ c as u64).wrapping_mul(1_099_511_628_211)
    }))
}

fn copy(path: &str) -> Result<Vec<u8>, std::io::Error> {
    std::fs::read(path)
}

fn all<T: Send>(paths: &[&str], workers: usize, window: usize, f: impl Fn(&str) -> T + Sync, mut each: impl FnMut(T)) {
    if workers == 1 {
        return paths.iter().for_each(|p| each(f(p)));
    }
    let pool = rayon::ThreadPoolBuilder::new().num_threads(workers).build().unwrap();
    for part in paths.chunks(window) {
        pool.install(|| part.par_iter().map(|p| f(p)).collect::<Vec<T>>()).into_iter().for_each(&mut each);
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let list = std::fs::read_to_string(&args[2]).unwrap();
    let paths: Vec<&str> = list.lines().collect();
    let workers = args[3].parse().unwrap();
    let window = args.get(4).map_or(paths.len().max(1), |n| n.parse().unwrap());
    let (mut total, mut failed) = (0u64, 0u64);
    let mut add = |value: Option<u64>| {
        failed += value.is_none() as u64;
        total = total.wrapping_mul(31).wrapping_add(value.unwrap_or(1));
    };
    if args[1] == "hash" {
        all(&paths, workers, window, hash, |r| add(r.ok()));
    } else {
        all(&paths, workers, window, copy, |r| {
            add(r.ok().map(|b| {
                let n = b.len();
                if n == 0 { return 0 }
                n as u64 + b[0] as u64 + b[n / 2] as u64 * 256 + b[n - 1] as u64 * 65536
            }))
        });
    }
    println!("{total} {failed}");
}
