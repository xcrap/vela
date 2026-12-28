/// The most bytes that the file or a result may have.
pub const LIMIT: usize = 65536;

/// Apply one operation to the bytes and hand them back.
pub fn apply(data: Vec<u8>, operation: &str) -> Result<Vec<u8>, String> {
    let (name, argument) = split(operation);
    let result = match name {
        "reverse" => reverse(data),
        "xor:" => xor(data, number(argument, 0, 255)? as u8),
        "drop:" => drop(data, number(argument, 0, LIMIT)?)?,
        "repeat:" => data.repeat(number(argument, 1, 100)?),
        "pack" => pack(&data),
        "unpack" => unpack(&data)?,
        _ => return Err(format!("unknown operation {operation}")),
    };
    if result.len() >= LIMIT {
        return Err(format!("the result is longer than {LIMIT} bytes"));
    }
    Ok(result)
}

/// Split `xor:5` into `xor:` and `5`. The name keeps its colon.
fn split(operation: &str) -> (&str, &str) {
    let end = operation.find(':').map_or(operation.len(), |colon| colon + 1);
    operation.split_at(end)
}

/// A decimal number from `least` to `most`, written with digits only.
fn number(argument: &str, least: usize, most: usize) -> Result<usize, String> {
    let digits = argument.bytes().all(|b| b.is_ascii_digit());
    match argument.parse() {
        Ok(value) if digits && (least..=most).contains(&value) => Ok(value),
        _ => Err(format!("expected a number from {least} to {most}")),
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

fn drop(mut data: Vec<u8>, count: usize) -> Result<Vec<u8>, String> {
    if count > data.len() {
        return Err(format!("there are only {} bytes", data.len()));
    }
    data.drain(..count);
    Ok(data)
}

fn pack(data: &[u8]) -> Vec<u8> {
    let mut result = Vec::new();
    for run in data.chunk_by(|a, b| a == b) {
        for part in run.chunks(255) {
            result.extend([part.len() as u8, part[0]]);
        }
    }
    result
}

fn unpack(data: &[u8]) -> Result<Vec<u8>, String> {
    if data.len() % 2 == 1 {
        return Err("a length without a byte".into());
    }
    let mut result = Vec::new();
    for pair in data.chunks(2) {
        if pair[0] == 0 {
            return Err("a run of length 0".into());
        }
        result.resize(result.len() + pair[0] as usize, pair[1]);
    }
    Ok(result)
}
