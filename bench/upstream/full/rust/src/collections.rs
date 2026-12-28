use crate::{fold, mix};
use foldhash::fast::FixedState;
use indexmap::IndexMap;
use std::collections::HashMap;

pub type Map<K, V> = HashMap<K, V, FixedState>;

fn absorb(h: u64, x: u64) -> u64 {
    mix(fold(h, x))
}

pub fn arena(n: usize) -> u64 {
    let mut nodes = Vec::with_capacity(n);
    let mut last = 0;
    for i in 0..n as u64 {
        last = nodes.len();
        nodes.push([i, mix(i), i + 1, mix(i + 1)]);
    }
    nodes
        .iter()
        .flatten()
        .copied()
        .fold(fold(last as u64, nodes.len() as u64), absorb)
}

pub fn keys(n: usize) -> Vec<String> {
    (0..n).map(|i| format!("k{i}")).collect()
}

pub fn interner(keys: &[String]) -> u64 {
    let mut m = IndexMap::with_capacity_and_hasher(keys.len(), FixedState::default());
    let mut s = 0;
    for key in keys {
        let (index, _) = m.insert_full(key.clone(), ());
        s += index as u64;
    }
    fold(s, m.len() as u64)
}

pub fn bitsets(n: u64) -> (Vec<u64>, Vec<u64>) {
    let mut a = vec![0; n.div_ceil(64) as usize];
    let mut b = a.clone();
    for i in 0..n {
        if mix(i) & 1 == 0 {
            a[i as usize / 64] |= 1 << (i % 64);
        }
        if mix(i + 999) & 1 == 0 {
            b[i as usize / 64] |= 1 << (i % 64);
        }
    }
    (a, b)
}

pub fn bitset_and((a, b): &(Vec<u64>, Vec<u64>)) -> u64 {
    let c: Vec<_> = a.iter().zip(b).map(|(x, y)| x & y).collect();
    c.iter().map(|x| x.count_ones() as u64).sum()
}

pub fn map(n: u64) -> Map<u64, u64> {
    (0..n).map(|i| (i, mix(i))).collect()
}

pub fn lookup(m: &Map<u64, u64>) -> u64 {
    (0..m.len() as u64)
        .map(|i| m.get(&i).copied().unwrap_or_default())
        .fold(0, u64::wrapping_add)
}

pub fn insert(keys: &[String]) -> u64 {
    let mut m = IndexMap::with_capacity_and_hasher(keys.len(), FixedState::default());
    for (i, key) in keys.iter().enumerate() {
        m.insert(key.clone(), i as u64);
    }
    let mut h = fold(m.len() as u64, keys[0].len() as u64);
    for (k, &v) in &m {
        for b in k.bytes() {
            h = fold(h, b as u64);
        }
        h = absorb(absorb(h, k.len() as u64), v);
    }
    for i in (0..keys.len()).step_by(8) {
        h = absorb(h, m.get(&keys[i]).copied().unwrap_or(u64::MAX) ^ i as u64);
    }
    h
}

pub fn count(n: usize) -> u64 {
    let words: Vec<_> = (0..256).map(|i| format!("word{}", i + 100)).collect();
    let mut m: Map<&str, u64> = Map::default();
    for i in 0..n {
        *m.entry(&words[(i * 7) & 255]).or_default() += 1;
    }
    m.len() as u64 ^ m.get(words[3].as_str()).copied().unwrap_or_default()
}

pub fn sort_str(n: usize) -> u64 {
    let base: Vec<_> = (0..256u64)
        .map(|i| format!("key_{}", (i * 2654435761) % 1000003 + 1000000))
        .collect();
    let mut sum = 0u64;
    for _ in 0..n / 256 {
        let mut v = base.clone();
        v.sort_unstable();
        let mut word = 0u64;
        for (i, k) in v.iter().enumerate() {
            for b in k.bytes() {
                word = word.wrapping_mul(31).wrapping_add(b as u64);
            }
            if i + 1 < v.len() && *k > v[i + 1] {
                word = word.wrapping_add(i as u64 + 1);
            }
        }
        sum = sum.wrapping_add(word);
    }
    sum
}

pub fn sort_u64(n: u64) -> u64 {
    let mut sum = 0u64;
    for p in 0..n / 4096 {
        let mut v: Vec<_> = (0..4096).map(|i| mix((p << 12) | i)).collect();
        v.sort_unstable();
        let mut word = 0u64;
        for i in 0..4095 {
            word = word.wrapping_mul(31).wrapping_add(v[i]);
            if v[i] > v[i + 1] {
                word = word.wrapping_add(i as u64 + 1);
            }
        }
        sum = sum.wrapping_add(word.wrapping_mul(31).wrapping_add(v[4095]));
    }
    sum
}

pub fn insert_u64(n: u64) -> u64 {
    let mut sum = 0;
    for p in 0..n / 4096 {
        let mut m = Map::default();
        for i in 0..4096 {
            m.insert((i + p) * 2654435761, i);
        }
        sum += m.len() as u64 + m.get(&((p + 5) * 2654435761)).copied().unwrap_or_default();
    }
    sum
}

pub fn index_write(n: u64) -> u64 {
    let mut v = vec![0; 4096];
    for i in 0..n {
        v[(i as usize * 7) & 4095] = i;
    }
    v[0] ^ v[4095]
}

pub fn push_bytes(n: usize) -> u64 {
    let mut bytes = Vec::new();
    for i in 0..n {
        bytes.push(i as u8);
    }
    bytes.len() as u64 ^ bytes.get(n / 2).copied().unwrap_or_default() as u64
}

pub fn push_pop(n: u64) -> u64 {
    let mut v = Vec::new();
    for i in 0..n {
        v.push(i);
    }
    let mut sum = 0u64;
    for _ in 0..n {
        sum = sum.wrapping_add(v.pop().unwrap_or_default());
    }
    sum
}

pub fn push(n: u64) -> u64 {
    let mut v = Vec::new();
    for i in 0..n {
        v.push(i);
    }
    v.len() as u64 ^ v.last().copied().unwrap_or(7)
}
