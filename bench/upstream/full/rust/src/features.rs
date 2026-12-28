use crate::{black_box, collections::Map, fold, mix, GOLDEN, SEED};

pub fn numbers(n: u64) -> Vec<u64> {
    (0..n).map(|i| mix(i + 0x517cc1b7)).collect()
}

pub fn pipeline(xs: &[u64]) -> u64 {
    let threshold = black_box(16384);
    let factor = black_box(GOLDEN);
    let salt = black_box(0xbf58476d1ce4e5b9);
    xs.iter()
        .copied()
        .filter(|&x| x & 0xffff >= threshold)
        .map(|x| x.wrapping_mul(factor) ^ salt)
        .fold(SEED, fold)
}

enum EvalErr {
    DivZero(u32),
    Overflow(u32),
    OutOfRange(u64),
}

fn step(depth: u32, x: u64, trigger: bool, tag: u32) -> Result<u64, EvalErr> {
    if depth == 0 {
        if trigger {
            return Err(match tag % 3 {
                0 => EvalErr::DivZero(tag),
                1 => EvalErr::Overflow(tag + 1),
                _ => EvalErr::OutOfRange(x),
            });
        }
        Ok((x ^ GOLDEN).wrapping_mul(0xbf58476d1ce4e5b9))
    } else {
        let d = depth as u64;
        let pre = x.wrapping_add(d * 0x517cc1b7) ^ (x >> 13);
        let inner = step(depth - 1, pre, trigger, tag)?;
        Ok((inner ^ pre).wrapping_add(d * 0x100000001b3))
    }
}

pub fn fails(n: u64) -> u64 {
    let depth = black_box(8);
    let mut acc = SEED;
    for i in 0..n {
        let x = i.wrapping_mul(GOLDEN).wrapping_add(17);
        let v = match step(depth, x, i % 50 == 0, i as u32) {
            Ok(x) => x,
            Err(EvalErr::DivZero(at)) => at as u64 ^ 0x1111,
            Err(EvalErr::Overflow(code)) => code as u64 ^ 0x2222,
            Err(EvalErr::OutOfRange(val)) => val ^ 0x3333,
        };
        acc = fold(acc, v);
    }
    acc
}

trait Scorer {
    fn score(acc: u64, x: u64) -> u64;
}
struct Mix;
struct Alt;

fn score(acc: u64, x: u64, bias: u64) -> u64 {
    let t = (acc ^ x.wrapping_mul(bias)).wrapping_add(0x517cc1b727220a95);
    (t ^ (t >> 27)).wrapping_mul(0x94d049bb133111eb)
}

impl Scorer for Mix {
    fn score(acc: u64, x: u64) -> u64 {
        score(acc, x, GOLDEN)
    }
}

impl Scorer for Alt {
    fn score(acc: u64, x: u64) -> u64 {
        score(acc, x, 0xbf58476d1ce4e5b9) ^ 0x123456789abcdef0
    }
}

fn run<S: Scorer>(n: u64, mut acc: u64) -> u64 {
    for i in 0..n {
        acc = S::score(acc, i + (acc >> 33));
    }
    acc
}

pub fn dispatch(n: u64) -> u64 {
    let seed = black_box(SEED);
    if black_box(0) == 0 {
        run::<Mix>(n, seed)
    } else {
        run::<Alt>(n, seed)
    }
}

struct Slot {
    nums: Vec<u64>,
    label: String,
    left: Vec<u64>,
    right: Vec<u64>,
}

impl Slot {
    fn new(step: u64) -> Self {
        let h = mix(step + 0x243f6a8885a308d3);
        let n = match h & 3 {
            0 | 1 => 4 + ((h >> 2) % 29),
            2 => 33 + ((h >> 2) % 96),
            _ => 129 + ((h >> 2) % 128),
        };
        let nums = (0..n).map(|k| h ^ (k * 0x9e3779b9)).collect();
        let size = 8 + ((h >> 12) % 57);
        let mut label = String::with_capacity(size as usize);
        for j in 0..size {
            label.push((b'a' + (h.wrapping_add(j) & 15) as u8) as char);
        }
        Self {
            nums,
            label,
            left: vec![h, h ^ step],
            right: vec![h.wrapping_add(1), step],
        }
    }

    fn digest(&self) -> u64 {
        let n = self.nums.len();
        let sl = self.label.len();
        let s = self.label.as_bytes();
        let nv = self.nums[0] ^ self.nums[n / 2] ^ self.nums[n - 1] ^ n as u64;
        let sv = sl as u64 ^ ((s[0] as u64) << 8) ^ ((s[sl - 1] as u64) << 16);
        let pv = self.left[0] ^ self.left[1] ^ self.right[0] ^ self.right[1];
        nv.wrapping_add(sv).wrapping_add(pv)
    }
}

pub fn churn(n: u64) -> u64 {
    let mut ring: Vec<_> = (0..256).map(Slot::new).collect();
    let mut acc = SEED;
    for i in 256..n + 256 {
        let slot = &mut ring[i as usize & 255];
        acc = fold(acc, slot.digest());
        *slot = Slot::new(i);
    }
    ring.iter().fold(acc, |a, s| fold(a, s.digest()))
}

pub fn symbols(n: u64) -> Vec<String> {
    (0..n)
        .map(|i| {
            let mut s = format!("sym_{i}");
            let h = mix(i + 777);
            let extra = h % 8;
            if extra > 0 {
                s.push('_');
                for k in 0..extra {
                    s.push((b'a' + ((h >> (k * 4)) & 15) as u8) as char);
                }
            }
            s
        })
        .collect()
}

pub fn nested(keys: &[String], ops: u64) -> u64 {
    let mut m: Map<&str, Vec<u64>> = Map::default();
    for i in 0..ops {
        let k = mix(i) as usize % keys.len();
        let val = mix(i + 0x9e3779b9);
        let v = m.entry(&keys[k]).or_default();
        v.push(val);
        if i & 7 == 0 {
            v[0] = v[0].wrapping_add(val);
        }
    }
    let mut acc = SEED;
    for (i, key) in keys.iter().enumerate() {
        if let Some(v) = m.get_mut(key.as_str()) {
            v.sort_unstable();
            let n = v.len();
            let sum = v.iter().copied().fold(0, u64::wrapping_add);
            let sig = fold(fold(fold(n as u64, v[0]), v[n / 2]), v[n - 1] ^ sum);
            acc = fold(acc, i as u64 ^ sig);
        }
    }
    acc
}
