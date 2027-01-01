// The particle workloads in Rust, standard library only. See ../../PROTOCOL.md.
//
//     main WORK[:STEPS] SIZE REPS [THREADS] [blocked]
//
// Every element sees the same operations in the same order as in Vela, so the
// results agree bit for bit. Within that limit this code is written for speed.
// The pair loop handles several bodies at once, because the sum of one body
// must stay in order while different bodies are independent. With more than one
// thread a fixed team claims small chunks, which suits cores of unequal speed.
//
// All particles complete a step before the next one starts, as in the example.
// `blocked` instead runs all steps of drift or tumble on one small block of
// particles after another. That is only possible because they are independent.
use std::cell::UnsafeCell;
use std::convert::TryInto;
use std::hint::{black_box, spin_loop};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering::*};
use std::time::Instant;

const CHUNK: usize = 4096;
const LANES: usize = 32;

fn noise(i: usize, lane: u64) -> u32 {
    let a = (i as u64 * 8 + lane + 1).wrapping_mul(0x9e3779b97f4a7c15);
    let b = (a ^ (a >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    let c = (b ^ (b >> 27)).wrapping_mul(0x94d049bb133111eb);
    ((c ^ (c >> 31)) >> 40) as u32
}

#[derive(Clone)]
struct Floats { x: Vec<f32>, y: Vec<f32>, z: Vec<f32>, vx: Vec<f32>, vy: Vec<f32>, vz: Vec<f32> }

impl Floats {
    fn lanes(&self) -> [&Vec<f32>; 6] { [&self.x, &self.y, &self.z, &self.vx, &self.vy, &self.vz] }
    fn copy_from(&mut self, o: &Floats) {
        let to = [&mut self.x, &mut self.y, &mut self.z, &mut self.vx, &mut self.vy, &mut self.vz];
        for (a, b) in IntoIterator::into_iter(to).zip(o.lanes()) { a.copy_from_slice(b) }
    }
}

fn scatter(n: usize) -> Floats {
    let place = |lane| (0..n).map(|i| noise(i, lane) as f32 * (16.0 / 16777216.0)).collect();
    let speed = |lane| (0..n).map(|i| (noise(i, lane) as f32 - 8388608.0) * (4.0 / 8388608.0)).collect();
    Floats { x: place(0), y: place(1), z: place(2), vx: speed(3), vy: speed(4), vz: speed(5) }
}

fn cloud(n: usize) -> (Floats, Vec<f32>) {
    let (half, wide, flat) = (8388608.0f32, 1.0f32 / 8388608.0, 0.125f32 / 8388608.0);
    let at = |lane, scale: f32| -> Vec<f32> { (0..n).map(|i| (noise(i, lane) as f32 - half) * scale).collect() };
    let (x, y, z) = (at(0, wide), at(1, wide), at(2, flat));
    let vx = y.iter().map(|y| -(y * 0.75)).collect();
    let vy = x.iter().map(|x| x * 0.75).collect();
    let mass = (0..n).map(|i| (noise(i, 3) as f32 * wide + 0.5) / (n as f32 * 1.5)).collect();
    (Floats { x, y, z, vx, vy, vz: vec![0.0; n] }, mass)
}

fn spread(n: usize) -> [Vec<u32>; 4] {
    let speed = |lane| (0..n).map(|i| (noise(i, lane) >> 4) + 524288).collect();
    [(0..n).map(|i| noise(i, 0)).collect(), (0..n).map(|i| noise(i, 1)).collect(), speed(2), speed(3)]
}

#[inline(always)]
fn bounce(p: f32, v: f32, side: f32) -> (f32, f32) {
    if p < 0.0 { (-p, v * -0.5) } else if p > side { (side - (p - side), v * -0.5) } else { (p, v) }
}

fn drift(x: &mut [f32], y: &mut [f32], z: &mut [f32], vx: &mut [f32], vy: &mut [f32], vz: &mut [f32]) {
    let (wind, cross, drag, gravity, side, dt) = (3.0f32, 1.25f32, 0.1f32, 9.8125f32, 16.0f32, 0.015625f32);
    let n = x.len();
    let (y, z, vx, vy, vz) = (&mut y[..n], &mut z[..n], &mut vx[..n], &mut vy[..n], &mut vz[..n]);
    for i in 0..n {
        let (rx, ry, rz) = (wind - vx[i], -vy[i], cross - vz[i]);
        let pull = drag * (rx * rx + ry * ry + rz * rz).sqrt();
        let u = vx[i] + rx * pull * dt;
        let v = vy[i] + (ry * pull - gravity) * dt;
        let w = vz[i] + rz * pull * dt;
        (x[i], vx[i]) = bounce(x[i] + u * dt, u, side);
        (y[i], vy[i]) = bounce(y[i] + v * dt, v, side);
        (z[i], vz[i]) = bounce(z[i] + w * dt, w, side);
    }
}

// The accelerations of L consecutive bodies.
#[inline(always)]
fn attract<const L: usize>(x: &[f32], y: &[f32], z: &[f32], mass: &[f32], at: usize,
                           ax: &mut [f32], ay: &mut [f32], az: &mut [f32]) {
    let n = x.len();
    let (y, z, mass) = (&y[..n], &z[..n], &mass[..n]);
    let pick = |s: &[f32]| -> [f32; L] { s[at..at + L].try_into().unwrap() };
    let (xi, yi, zi) = (pick(x), pick(y), pick(z));
    let (mut sx, mut sy, mut sz) = ([0.0f32; L], [0.0f32; L], [0.0f32; L]);
    for j in 0..n {
        for l in 0..L {
            let (dx, dy, dz) = (x[j] - xi[l], y[j] - yi[l], z[j] - zi[l]);
            let square = dx * dx + dy * dy + dz * dz + 0.0009765625;
            let pull = mass[j] / (square * square.sqrt());
            sx[l] += dx * pull;
            sy[l] += dy * pull;
            sz[l] += dz * pull;
        }
    }
    ax.copy_from_slice(&sx);
    ay.copy_from_slice(&sy);
    az.copy_from_slice(&sz);
}

fn advance(p: &mut [f32], v: &mut [f32], a: &[f32]) {
    for ((p, v), a) in p.iter_mut().zip(v).zip(a) {
        *v += a * 0.0078125;
        *p += *v * 0.0078125;
    }
}

#[inline(always)]
fn turn(p: u32, v: u32) -> (u32, u32) {
    let (rest, side) = (1u32 << 20, 1u32 << 24);
    let moved = p.wrapping_add(v).wrapping_sub(rest);
    if moved < side { return (moved, v) }
    let back = if moved >= 1 << 31 { !moved } else { (2 * side - 1).wrapping_sub(moved) };
    (back, (2 * rest).wrapping_sub(v))
}

fn tumble(x: &mut [u32], y: &mut [u32], vx: &mut [u32], vy: &mut [u32]) {
    let (wind, rest, gravity) = (1114112u32, 1u32 << 20, 512u32);
    let n = x.len();
    let (y, vx, vy) = (&mut y[..n], &mut vx[..n], &mut vy[..n]);
    for i in 0..n {
        let u = vx[i].wrapping_mul(63).wrapping_add(wind) >> 6;
        let v = (vy[i].wrapping_mul(63).wrapping_add(rest) >> 6).wrapping_sub(gravity);
        (x[i], vx[i]) = turn(x[i], u);
        (y[i], vy[i]) = turn(y[i], v);
    }
}

// An array that several threads use. Callers take disjoint ranges to write, and
// only read while no thread writes.
struct Shared<T>(*mut T, usize);
unsafe impl<T: Sync> Sync for Shared<T> {}
impl<T> Shared<T> {
    fn new(v: &mut [T]) -> Self { Shared(v.as_mut_ptr(), v.len()) }
    #[allow(clippy::mut_from_ref)]
    unsafe fn part(&self, a: usize, b: usize) -> &mut [T] {
        assert!(a <= b && b <= self.1);
        unsafe { std::slice::from_raw_parts_mut(self.0.add(a), b - a) }
    }
    unsafe fn all(&self) -> &[T] { unsafe { std::slice::from_raw_parts(self.0, self.1) } }
}

// A team that stays alive between steps. A step ends when its chunks are done,
// so a helper that the system has not scheduled yet delays nobody. `open` holds
// the number of the step in its high half and the unclaimed chunks in the low
// half. A helper that has claimed a chunk keeps the step from ending, which
// makes the job valid until it reports the chunk as done.
struct Team {
    size: usize,
    job: UnsafeCell<Option<&'static (dyn Fn(usize) + Sync)>>,
    open: AtomicU64,
    done: AtomicUsize,
    over: AtomicBool,
}
unsafe impl Sync for Team {}

// Spins for a short time and then gives way, because other work runs here too.
fn wait(ready: impl Fn() -> bool) {
    let mut spins = 0;
    while !ready() {
        spins += 1;
        if spins < 20000 { spin_loop() } else { std::thread::yield_now() }
    }
}

impl Team {
    fn new(size: usize) -> Self {
        Team { size, job: UnsafeCell::new(None), open: AtomicU64::new(0), done: AtomicUsize::new(0), over: AtomicBool::new(false) }
    }
    // Claims and runs chunks until none is left.
    fn help(&self) {
        let mut seen = self.open.load(Acquire);
        while seen as u32 != 0 {
            match self.open.compare_exchange_weak(seen, seen - 1, AcqRel, Acquire) {
                Ok(_) => {
                    let job = unsafe { *self.job.get() }.unwrap();
                    job(seen as u32 as usize - 1);
                    self.done.fetch_add(1, Release);
                    seen = self.open.load(Acquire);
                }
                Err(now) => seen = now,
            }
        }
    }
    // Runs the job once for each chunk and returns after the last one.
    fn run(&self, chunks: usize, job: &(dyn Fn(usize) + Sync)) {
        if self.size == 1 || chunks <= 1 { return (0..chunks).for_each(job) }
        unsafe { *self.job.get() = Some(std::mem::transmute::<&(dyn Fn(usize) + Sync), &'static (dyn Fn(usize) + Sync)>(job)) }
        self.done.store(0, Relaxed);
        let step = (self.open.load(Relaxed) >> 32) + 1;
        self.open.store(step << 32 | chunks as u64, Release);
        self.help();
        wait(|| self.done.load(Acquire) == chunks);
    }
    fn work(&self) {
        while !self.over.load(Acquire) {
            wait(|| self.open.load(Relaxed) as u32 != 0 || self.over.load(Relaxed));
            self.help();
        }
    }
    fn stop(&self) { self.over.store(true, Release) }
}

fn sum(h: u64, w: u32) -> u64 { (h ^ w as u64).wrapping_mul(1099511628211) }

fn floats(f: &Floats) -> u64 {
    f.lanes().iter().flat_map(|l| l.iter()).fold(14695981039346656037, |h, x| sum(h, x.to_bits()))
}

fn repeat(reps: usize, mut restore: impl FnMut(), mut run: impl FnMut(), mut keep: impl FnMut()) {
    for _ in 0..reps {
        restore();
        println!("begin");
        let start = Instant::now();
        run();
        let ns = start.elapsed().as_nanos();
        keep();
        println!("sample {ns}");
    }
}

fn measure(work: &str, n: usize, steps: usize, reps: usize, team: &Team, blocked: bool) -> u64 {
    // All steps of one block when `blocked`, otherwise one step over all blocks.
    let (rounds, inner) = if blocked { (1, steps) } else { (steps, 1) };
    match work {
        "drift" => {
            let first = scatter(n);
            let now = UnsafeCell::new(first.clone());
            repeat(reps, || unsafe { (*now.get()).copy_from(&first) }, || {
                let f = unsafe { &mut *now.get() };
                let [x, y, z, vx, vy, vz] = [&mut f.x, &mut f.y, &mut f.z, &mut f.vx, &mut f.vy, &mut f.vz].map(|v| Shared::new(v));
                for _ in 0..rounds {
                    team.run(n.div_ceil(CHUNK), &|c| unsafe {
                        let (a, b) = (c * CHUNK, n.min((c + 1) * CHUNK));
                        for _ in 0..inner {
                            drift(x.part(a, b), y.part(a, b), z.part(a, b), vx.part(a, b), vy.part(a, b), vz.part(a, b))
                        }
                    })
                }
            }, || { black_box(unsafe { &*now.get() }); });
            floats(&now.into_inner())
        }
        "bodies" => {
            let (first, mass) = cloud(n);
            let now = UnsafeCell::new(first.clone());
            let mut pulls = [vec![0.0f32; n], vec![0.0f32; n], vec![0.0f32; n]];
            repeat(reps, || unsafe { (*now.get()).copy_from(&first) }, || {
                let f = unsafe { &mut *now.get() };
                let [x, y, z, vx, vy, vz] = [&mut f.x, &mut f.y, &mut f.z, &mut f.vx, &mut f.vy, &mut f.vz].map(|v| Shared::new(v));
                let [ax, ay, az] = pulls.each_mut().map(|v| Shared::new(v));
                for _ in 0..steps {
                    team.run(n.div_ceil(LANES), &|c| unsafe {
                        let (px, py, pz) = (x.all(), y.all(), z.all());
                        let (a, b) = (c * LANES, n.min((c + 1) * LANES));
                        if b - a == LANES {
                            return attract::<LANES>(px, py, pz, &mass, a, ax.part(a, b), ay.part(a, b), az.part(a, b))
                        }
                        for i in a..b {
                            attract::<1>(px, py, pz, &mass, i, ax.part(i, i + 1), ay.part(i, i + 1), az.part(i, i + 1))
                        }
                    });
                    team.run(n.div_ceil(CHUNK), &|c| unsafe {
                        let (a, b) = (c * CHUNK, n.min((c + 1) * CHUNK));
                        advance(x.part(a, b), vx.part(a, b), ax.part(a, b));
                        advance(y.part(a, b), vy.part(a, b), ay.part(a, b));
                        advance(z.part(a, b), vz.part(a, b), az.part(a, b));
                    })
                }
            }, || { black_box(unsafe { &*now.get() }); });
            floats(&now.into_inner())
        }
        "tumble" => {
            let first = spread(n);
            let now = UnsafeCell::new(first.clone());
            repeat(reps, || unsafe {
                for (a, b) in (*now.get()).iter_mut().zip(&first) { a.copy_from_slice(b) }
            }, || {
                let [x, y, vx, vy] = unsafe { (*now.get()).each_mut() }.map(|v| Shared::new(v));
                for _ in 0..rounds {
                    team.run(n.div_ceil(CHUNK), &|c| unsafe {
                        let (a, b) = (c * CHUNK, n.min((c + 1) * CHUNK));
                        for _ in 0..inner { tumble(x.part(a, b), y.part(a, b), vx.part(a, b), vy.part(a, b)) }
                    })
                }
            }, || { black_box(unsafe { &*now.get() }); });
            now.into_inner().iter().flatten().fold(14695981039346656037, |h, w| sum(h, *w))
        }
        _ => panic!("unknown workload {}", work),
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    assert!((4..=6).contains(&args.len()), "expected WORK[:STEPS] SIZE REPS [THREADS] [blocked]");
    let (work, steps) = args[1].split_once(':').unwrap_or((&args[1], "1"));
    let number = |s: &str| s.parse::<usize>().unwrap_or_else(|_| panic!("expected a whole number, got {}", s));
    let (n, steps, reps) = (number(&args[2]), number(steps), number(&args[3]));
    let threads = args.get(4).map_or(1, |s| number(s)).max(1);
    let blocked = args.get(5).is_some_and(|s| s == "blocked");
    assert!(args.len() < 6 || blocked, "unknown option");
    let team = Team::new(threads);
    let total = std::thread::scope(|s| {
        for _ in 1..threads { s.spawn(|| team.work()); }
        let total = measure(work, n, steps, reps, &team, blocked);
        team.stop();
        total
    });
    println!("checksum {total}");
}
