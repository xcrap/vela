/// Apply one operation to the bytes and hand them back.
pub fn apply(data: Vec<u8>, operation: &str) -> Result<Vec<u8>, String> {
    let (name, argument) = split(operation);
    match name {
        "reverse" => Ok(reverse(data)),
        "xor:" => Ok(xor(data, number(argument, 255)? as u8)),
        _ => Err(format!("operation 1: unknown operation {operation}")),
    }
}

/// Split `xor:5` into `xor:` and `5`. The name keeps its colon.
fn split(operation: &str) -> (&str, &str) {
    let end = operation.find(':').map_or(operation.len(), |colon| colon + 1);
    operation.split_at(end)
}

/// A decimal number up to `limit`, written with digits only.
fn number(argument: &str, limit: usize) -> Result<usize, String> {
    let digits = argument.bytes().all(|b| b.is_ascii_digit());
    match argument.parse() {
        Ok(value) if digits && value <= limit => Ok(value),
        _ => Err(format!("operation 1: expected a number up to {limit}")),
    }
}

fn reverse(mut data: Vec<u8>) -> Vec<u8> {
    data.reverse();
    data
}

fn xor(mut data: Vec<u8>, mask: u8) -> Vec<u8> {
    for byte in &mut data {
        *byte ^= mask;
    }
    data
}
