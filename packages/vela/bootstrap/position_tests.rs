// Exercise the linked Vela routine against the seed on every start/end
// combination, including non-scalar boundaries that the CLI never supplies.
use super::*;

fn compare(source: &str) -> usize {
    let offsets = (0..=source.len() + 1)
        .chain([usize::MAX])
        .collect::<Vec<_>>();
    let mut count = 0;
    for &start in &offsets {
        let from = seed(source, start).unwrap_or(ORIGIN);
        for &end in &offsets {
            let expected = source.get(start..end).and_then(|_| seed(source, end));
            let actual = advance(source, start, end, from);
            assert_eq!(actual, expected, "{source:?} at {start}..{end}");
            count += 1;
        }
    }

    // One cursor per file for map. Repeated and decreasing offsets should
    // also agree with a fresh diagnostic starting from the beginning.
    let mut lines = Lines::default();
    for &offset in offsets.iter().chain(offsets.iter().rev()) {
        if let Some(p) = seed(source, offset) {
            assert_eq!(lines.at(source, offset), (p.line, p.column));
            assert_eq!(diagnostic(source, offset), (p.line, p.column));
            count += 2;
        }
    }
    count
}

#[test]
fn positions() {
    let mut count = 0;
    for text in [
        "",
        "\0",
        "\n\r\n\r\r\n",
        "\tPico\rbrisa\r\n⚓🌊\n",
        "éa\u{301}\0\u{80}\u{2028}\u{2029}\u{10ffff}",
        "\u{7f}\u{80}\u{7ff}\u{800}\u{d7ff}\u{e000}\u{ffff}\u{10000}",
    ] {
        count += compare(text);
    }
    for n in [7, 8, 15, 16, 31, 32, 63, 64] {
        count += compare(&format!("{}🌊a\r\n⚓", "x".repeat(n)));
    }
    println!("Source positions matched {count} comparisons");
}
