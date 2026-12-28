mod rates;

// Compiled as a separate static library with no cross-language LTO.
#[no_mangle]
pub extern "C" fn rust_fib(n: u64, seed: u64) -> u64 {
    let mut a = seed;
    let mut b = 1;
    for _ in 0..n {
        let next = a.wrapping_add(b);
        a = b;
        b = next;
    }
    a
}

#[no_mangle]
pub extern "C" fn rust_lcg(n: u64, seed: u64) -> u64 {
    let mut state = seed;
    for _ in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
    }
    state
}

#[no_mangle]
pub extern "C" fn rust_remainder(n: u64, seed: u64) -> u64 {
    let mut state = seed;
    for i in 0..n {
        state = state.wrapping_mul(1009).wrapping_add(i) % ((i & 4095) + 257);
    }
    state
}

#[no_mangle]
pub extern "C" fn rust_hailstone(n: u64, seed: u64) -> u64 {
    let mut x = (seed & 65535) + 1;
    let mut hits = 0u64;
    for i in 0..n {
        if x == 1 {
            x = (i & 65535) + 2;
            hits = hits.wrapping_add(1);
        } else if (x & 1) == 0 {
            x >>= 1;
        } else {
            x = x.wrapping_mul(3).wrapping_add(1);
        }
    }
    x.wrapping_add(hits)
}

#[no_mangle]
pub extern "C" fn rust_strings(n: u64, seed: u64) -> u64 {
    let mut score = 0u64;
    for i in 0..n {
        let label = format!("Açores / {}", seed.wrapping_add(i));
        score = score.wrapping_add(label.len() as u64);
        if label.contains("17") {
            score = score.wrapping_add(1);
        }
    }
    score
}

struct Motion {
    position: u64,
    velocity: u64,
}

#[no_mangle]
pub extern "C" fn rust_structs(n: u64, seed: u64) -> u64 {
    let mut state = Motion {
        position: seed,
        velocity: seed & 65535,
    };
    for _ in 0..n {
        state.velocity = state
            .velocity
            .wrapping_add(17)
            .wrapping_add(state.position >> 9)
            & 65535;
        state.position = state.position.wrapping_add(state.velocity);
    }
    state.position ^ state.velocity
}

#[no_mangle]
pub extern "C" fn rust_heap(n: u64, seed: u64) -> u64 {
    let size = 256usize << (seed & 7);
    let mut bins = vec![0u8; size];
    let mut state = seed;
    for _ in 0..n {
        state = state.wrapping_mul(1103515245).wrapping_add(12345);
        let index = ((state >> 16) as usize) & (size - 1);
        bins[index] = bins[index].wrapping_add(1);
    }
    let mut score = 0u64;
    for &value in &bins {
        score = score.wrapping_mul(257).wrapping_add(u64::from(value));
    }
    score
}

#[no_mangle]
pub extern "C" fn rust_modules(n: u64, seed: u64) -> u64 {
    let mut total = 0u64;
    for i in 0..n {
        let amount = seed.wrapping_add(i.wrapping_mul(7919)) & 32767;
        total = total.wrapping_add(rates::fee(amount));
    }
    total
}

#[no_mangle]
pub extern "C" fn rust_signed(n: u64, seed: u64) -> u64 {
    let mut state = seed;
    let mut position = 0i64;
    let mut travel = 0u64;
    for _ in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        let target = ((state >> 16) & 65535) as i64 - 32768;
        let delta = (target - position) / 8;
        position += delta;
        travel = travel.wrapping_add(delta.unsigned_abs());
    }
    travel
}

#[no_mangle]
pub extern "C" fn rust_smooth(n: u64, seed: u64) -> u64 {
    let mut state = seed;
    let mut level = 0.0;
    let mut score = 0u64;
    for _ in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        let sample = ((state >> 16) & 65535) as f64;
        level += (sample - level) * 0.125;
        score = score.wrapping_add((level * 65536.0) as u64);
    }
    score
}

#[no_mangle]
pub extern "C" fn rust_window(n: u64, seed: u64) -> u64 {
    let size = 16usize << (seed & 7);
    let mut ring = vec![0u64; size];
    let mut state = seed;
    let mut total = 0u64;
    let mut score = 0u64;
    for i in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        let slot = (i as usize) & (size - 1);
        total = total.wrapping_sub(ring[slot]).wrapping_add(state);
        ring[slot] = state;
        score = score.wrapping_add(total);
    }
    score
}

#[no_mangle]
pub extern "C" fn rust_counts(n: u64, seed: u64) -> u64 {
    let mut counts = std::collections::HashMap::<String, u64>::new();
    let mut state = seed;
    let mut score = 0u64;
    for _ in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        let id = (state >> 16) & 511;
        let key = format!("Açores / {id}");
        let count = counts.entry(key).or_default();
        *count = count.wrapping_add(1);
        score = score.wrapping_mul(31).wrapping_add(*count);
    }
    score.wrapping_add(counts.len() as u64)
}

struct Packet {
    sensor: u8,
    total: u64,
}

fn packet_bytes(n: usize, mut state: u64) -> Vec<u8> {
    let mut data = vec![0; n];
    for item in &mut data {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        *item = (state >> 16) as u8;
    }
    data
}

fn decode_packet(data: &[u8]) -> Result<Packet, &'static str> {
    let packet: &[u8; 32] = data.try_into().map_err(|_| "short packet")?;
    if packet[0] == 255 {
        return Err("reserved sensor");
    }
    Ok(Packet {
        sensor: packet[0],
        total: packet[1..].iter().map(|&x| u64::from(x)).sum(),
    })
}

#[no_mangle]
pub extern "C" fn rust_packets(n: u64, seed: u64) -> u64 {
    let data = packet_bytes(n as usize, seed);
    let mut score = 0u64;
    for chunk in data.chunks(32) {
        let token = match decode_packet(chunk) {
            Ok(p) => 2 + (u64::from(p.sensor) << 13) + p.total,
            Err(_) => 1,
        };
        score = score.wrapping_mul(31).wrapping_add(token);
    }
    score
}
