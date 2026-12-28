use crate::{fold, lcg, SEED};

fn sift_down(a: &mut [i64], mut root: usize) {
    while 2 * root + 1 < a.len() {
        let mut child = 2 * root + 1;
        if child + 1 < a.len() && a[child] < a[child + 1] {
            child += 1;
        }
        if a[root] >= a[child] {
            break;
        }
        a.swap(root, child);
        root = child;
    }
}

pub fn heapsort(n: usize) -> u64 {
    let mut rng = 2;
    let mut a: Vec<_> = (0..n)
        .map(|_| (lcg(&mut rng) >> 33) as i64 - (1 << 30))
        .collect();
    for i in (0..n / 2).rev() {
        sift_down(&mut a, i);
    }
    for end in (1..n).rev() {
        a.swap(0, end);
        sift_down(&mut a[..end], 0);
    }
    a.into_iter().enumerate().fold(0, |h, (i, x)| {
        h.wrapping_add((x as u64).wrapping_mul(i as u64 + 1))
    })
}

#[derive(Clone, Copy)]
struct Body {
    x: f64,
    y: f64,
    z: f64,
    vx: f64,
    vy: f64,
    vz: f64,
    mass: f64,
}

const DT: f64 = 0.01;
const DAYS: f64 = 365.24;
const SOLAR: f64 = 4.0 * std::f64::consts::PI * std::f64::consts::PI;

fn bodies() -> [Body; 5] {
    let mut b = [Body {
        x: 0.0,
        y: 0.0,
        z: 0.0,
        vx: 0.0,
        vy: 0.0,
        vz: 0.0,
        mass: SOLAR,
    }; 5];
    b[1] = Body {
        x: 4.841431442464721,
        y: -1.1603200440274284,
        z: -0.10362204447112311,
        vx: 0.001660076642744037 * DAYS,
        vy: 0.007699011184197404 * DAYS,
        vz: -6.90460016972063e-5 * DAYS,
        mass: 0.0009547919384243266 * SOLAR,
    };
    b[2] = Body {
        x: 8.34336671824458,
        y: 4.124798564124305,
        z: -0.4035234171143214,
        vx: -0.002767425107268624 * DAYS,
        vy: 0.004998528012349172 * DAYS,
        vz: 2.3041729757376393e-5 * DAYS,
        mass: 0.0002858859806661308 * SOLAR,
    };
    b[3] = Body {
        x: 12.894369562139131,
        y: -15.111151401698631,
        z: -0.22330757889265573,
        vx: 0.002964601375647616 * DAYS,
        vy: 0.0023784717395948095 * DAYS,
        vz: -2.9658956854023756e-5 * DAYS,
        mass: 4.366244043351563e-5 * SOLAR,
    };
    b[4] = Body {
        x: 15.379697114850917,
        y: -25.919314609987964,
        z: 0.17925877295037118,
        vx: 0.0026806777249038932 * DAYS,
        vy: 0.001628241700382423 * DAYS,
        vz: -9.515922545197159e-5 * DAYS,
        mass: 5.1513890204661145e-5 * SOLAR,
    };
    let (mut px, mut py, mut pz) = (0., 0., 0.);
    for body in b {
        px += body.vx * body.mass;
        py += body.vy * body.mass;
        pz += body.vz * body.mass;
    }
    b[0].vx = -px / SOLAR;
    b[0].vy = -py / SOLAR;
    b[0].vz = -pz / SOLAR;
    b
}

fn energy(b: &[Body; 5]) -> f64 {
    let mut e = 0.;
    for (i, p) in b.iter().enumerate() {
        e += 0.5 * p.mass * (p.vx * p.vx + p.vy * p.vy + p.vz * p.vz);
        for q in &b[i + 1..] {
            let (dx, dy, dz) = (p.x - q.x, p.y - q.y, p.z - q.z);
            e -= p.mass * q.mass / (dx * dx + dy * dy + dz * dz).sqrt();
        }
    }
    e
}

fn advance(b: &mut [Body; 5]) {
    for i in 0..5 {
        let (p, later) = b[i..].split_first_mut().unwrap();
        for q in later {
            let (dx, dy, dz) = (p.x - q.x, p.y - q.y, p.z - q.z);
            let d2 = dx * dx + dy * dy + dz * dz;
            let mag = DT / (d2 * d2.sqrt());
            p.vx -= dx * q.mass * mag;
            p.vy -= dy * q.mass * mag;
            p.vz -= dz * q.mass * mag;
            q.vx += dx * p.mass * mag;
            q.vy += dy * p.mass * mag;
            q.vz += dz * p.mass * mag;
        }
    }
    for p in b {
        p.x += DT * p.vx;
        p.y += DT * p.vy;
        p.z += DT * p.vz;
    }
}

pub fn nbody(steps: usize) -> u64 {
    let mut b = bodies();
    let start = energy(&b);
    for _ in 0..steps {
        advance(&mut b);
    }
    fold(start.to_bits(), energy(&b).to_bits())
}

const W: i64 = 1 << 20;
fn bounce(x: &mut i64, v: &mut i64) {
    *x += *v;
    if *x < 0 {
        *x = -*x;
        *v = -*v;
    }
    if *x >= W {
        *x = 2 * (W - 1) - *x;
        *v = -*v;
    }
}

pub fn particles(n: usize, steps: usize) -> u64 {
    let mut rng = 1;
    let mut next = || (lcg(&mut rng) >> 33) as i64;
    let mut ps: Vec<_> = (0..n)
        .map(|_| {
            [
                next() % W,
                next() % W,
                next() % 2001 - 1000,
                next() % 2001 - 1000,
            ]
        })
        .collect();
    for _ in 0..steps {
        for [x, y, vx, vy] in &mut ps {
            *vy += 1;
            bounce(x, vx);
            bounce(y, vy);
        }
    }
    ps.iter()
        .flatten()
        .fold(0, |h, &x| h.wrapping_mul(1_000_003).wrapping_add(x as u64))
}

fn slot(keys: &[u64], key: u64) -> usize {
    let mask = keys.len() - 1;
    let mut i = (key.wrapping_mul(11400714819323198485) >> 44) as usize & mask;
    while keys[i] != 0 && keys[i] != key {
        i = (i + 1) & mask;
    }
    i
}

pub fn hashmap(n: usize) -> u64 {
    let mut rng = 3;
    let inputs: Vec<_> = (0..n).map(|_| lcg(&mut rng) | 1).collect();
    let mut keys = vec![0; 1 << 20];
    let mut values = vec![0; 1 << 20];
    for (i, &key) in inputs.iter().enumerate() {
        let pos = slot(&keys, key);
        keys[pos] = key;
        values[pos] = i as u64;
    }
    let mut h = SEED;
    for j in 0..2 * n {
        let key = inputs[(j * 7) % n] ^ if j % 2 == 1 { 2 } else { 0 };
        let pos = slot(&keys, key);
        h = fold(h, if keys[pos] == 0 { 0 } else { values[pos] + 1 });
    }
    h
}
