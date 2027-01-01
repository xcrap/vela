// The same per-file work as batch.vel. rayon schedules it and collect
// keeps the input order. Zero workers uses rayon's default. One worker
// runs a plain loop without a thread pool.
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

fn all<T: Send>(paths: &[&str], workers: usize, f: impl Fn(&str) -> T + Sync) -> Vec<T> {
    if workers == 1 {
        return paths.iter().map(|p| f(p)).collect();
    }
    let pool = rayon::ThreadPoolBuilder::new().num_threads(workers).build().unwrap();
    pool.install(|| paths.par_iter().map(|p| f(p)).collect())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let list = std::fs::read_to_string(&args[2]).unwrap();
    let paths: Vec<&str> = list.lines().collect();
    let workers = args[3].parse().unwrap();
    let (mut total, mut failed) = (0u64, 0u64);
    let mut add = |value: Option<u64>| {
        failed += value.is_none() as u64;
        total = total.wrapping_mul(31).wrapping_add(value.unwrap_or(1));
    };
    if args[1] == "hash" {
        for r in all(&paths, workers, hash) {
            add(r.ok());
        }
    } else {
        for r in all(&paths, workers, copy) {
            add(r.ok().map(|b| {
                let n = b.len();
                if n == 0 { return 0 }
                n as u64 + b[0] as u64 + b[n / 2] as u64 * 256 + b[n - 1] as u64 * 65536
            }));
        }
    }
    println!("{total} {failed}");
}
