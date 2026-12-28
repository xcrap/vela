use crate::fold;
use std::fmt::Write;

pub fn texts(n: usize) -> (String, String) {
    let (mut a, mut b) = (String::new(), String::new());
    for i in 0..n {
        writeln!(a, "line {i}").unwrap();
        writeln!(b, "line {i}{}", if i % 20 == 0 { " changed" } else { "" }).unwrap();
    }
    b.push_str("extra tail\n");
    (a, b)
}

// Keep the same Myers trace and deletion tie break as suite.blood.
fn myers(a: &[&str], b: &[&str]) -> (Vec<bool>, Vec<bool>) {
    let (n, m) = (a.len() as i32, b.len() as i32);
    let off = n + m + 1;
    let mut v = vec![0; (2 * off + 1) as usize];
    let mut windows = Vec::new();
    'search: for d in 0..=n + m {
        windows.push(v[(off - d - 1) as usize..=(off + d + 1) as usize].to_vec());
        for k in (-d..=d).step_by(2) {
            let at = (off + k) as usize;
            let mut x = if k == -d || (k != d && v[at - 1] < v[at + 1]) {
                v[at + 1]
            } else {
                v[at - 1] + 1
            };
            let mut y = x - k;
            while x < n && y < m && a[x as usize] == b[y as usize] {
                x += 1;
                y += 1;
            }
            v[at] = x;
            if x >= n && y >= m {
                break 'search;
            }
        }
    }
    let (mut deleted, mut inserted) = (vec![false; a.len()], vec![false; b.len()]);
    let (mut x, mut y) = (n, m);
    for (d, w) in windows.iter().enumerate().rev() {
        let d = d as i32;
        let k = x - y;
        let at = (d + 1 + k) as usize;
        let prev = if k == -d || (k != d && w[at - 1] < w[at + 1]) {
            k + 1
        } else {
            k - 1
        };
        let px = w[(d + 1 + prev) as usize];
        let py = px - prev;
        while x > px && y > py {
            x -= 1;
            y -= 1;
        }
        if d > 0 {
            if x == px {
                y -= 1;
                inserted[y as usize] = true;
            } else {
                x -= 1;
                deleted[x as usize] = true;
            }
        }
    }
    (deleted, inserted)
}

fn count(lines: &[&str], marks: &[bool]) -> (u64, u64) {
    lines
        .iter()
        .zip(marks)
        .filter(|(_, mark)| **mark)
        .fold((0, 0), |(n, len), (s, _)| (n + 1, len + s.len() as u64 + 1))
}

pub fn diff((before, after): &(String, String)) -> u64 {
    let a: Vec<_> = before.lines().collect();
    let b: Vec<_> = after.lines().collect();
    let (deleted, inserted) = myers(&a, &b);
    let (dels, dlen) = count(&a, &deleted);
    let (adds, alen) = count(&b, &inserted);
    fold(fold(fold(adds, dels), alen), dlen)
}
