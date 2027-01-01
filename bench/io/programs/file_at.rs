// std::fs::metadata, and FileExt::read_at into one buffer that is kept.
use std::fs::{self, File};
use std::os::unix::fs::FileExt;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let repeat: u64 = args[3].parse().unwrap();
    let list = fs::read_to_string(&args[2]).unwrap();
    let paths: Vec<&str> = list.lines().collect();
    let mut sum = 0u64;
    if args[1] == "size" {
        for _ in 0..repeat {
            for p in &paths {
                sum += fs::metadata(p).unwrap().len();
            }
        }
    } else {
        let mut buffer = vec![0u8; args[1].parse().unwrap()];
        let file = File::open(paths[0]).unwrap();
        let size = file.metadata().unwrap().len();
        let mut seed = 1u64;
        for _ in 0..repeat {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            let at = (seed >> 20) % (size - buffer.len() as u64);
            let mut count = 0;
            while count < buffer.len() {
                let n = file.read_at(&mut buffer[count..], at + count as u64).unwrap();
                if n == 0 {
                    break;
                }
                count += n;
            }
            sum += count as u64 + buffer[0] as u64 + buffer[count - 1] as u64 * 256;
        }
    }
    println!("{sum}");
}
