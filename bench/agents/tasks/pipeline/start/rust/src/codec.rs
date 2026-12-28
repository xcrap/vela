/// The bytes that `source` spells out. It may end in a line break.
pub fn decode(source: &str) -> Result<Vec<u8>, String> {
    let digits = source.strip_suffix('\n').unwrap_or(source);
    let values: Option<Vec<u32>> = digits.chars().map(|c| c.to_digit(16)).collect();
    match values {
        Some(values) if values.len() % 2 == 0 => {
            Ok(values.chunks(2).map(|pair| (pair[0] * 16 + pair[1]) as u8).collect())
        }
        _ => Err("FILE must hold pairs of hexadecimal digits".into()),
    }
}

pub fn encode(data: Vec<u8>) -> String {
    data.iter().map(|byte| format!("{byte:02x}")).collect()
}
