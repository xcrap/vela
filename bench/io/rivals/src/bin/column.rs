//! column FILE. Sum the third of several tab-separated columns.
use io_rivals::map;
use memchr::memchr;
use std::path::Path;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let data = map(Path::new(&std::env::args().nth(1).ok_or("expected a file")?))?;
    let (mut rest, mut sum) = (&data[..], 0u64);
    while !rest.is_empty() {
        for _ in 0..2 {
            // Fields are short, so a byte loop beats a call to memchr here.
            let at = rest.iter().position(|&b| b == b'\t' || b == b'\n').ok_or("short row")?;
            if rest[at] == b'\n' {
                return Err("short row".into());
            }
            rest = &rest[at + 1..];
        }
        let (mut value, mut digits) = (0u64, 0);
        for &b in rest {
            let digit = b.wrapping_sub(b'0');
            if digit > 9 {
                break;
            }
            value = value.checked_mul(10).and_then(|v| v.checked_add(digit as u64)).ok_or("bad integer")?;
            digits += 1;
        }
        if digits == 0 {
            return Err("bad integer".into());
        }
        sum = sum.wrapping_add(value);
        rest = memchr(b'\n', rest).map_or(&[], |i| &rest[i + 1..]);
    }
    println!("{sum}");
    Ok(())
}
