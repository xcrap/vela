use std::collections::HashMap;

pub struct Transfer {
    pub source: usize,
    pub target: usize,
    pub amount: u64,
}

fn is_name(part: &str) -> bool {
    (1..=20).contains(&part.len()) && part.bytes().all(|b| b.is_ascii_lowercase())
}

fn number(part: &str) -> Result<u64, String> {
    if part.len() > 12 || !part.bytes().all(|b| b.is_ascii_digit()) {
        return Err("expected 1 to 12 digits".into());
    }
    part.parse().map_err(|_| "expected 1 to 12 digits".into())
}

pub fn account(line: &str) -> Result<(&str, u64), String> {
    let (name, balance) = line.split_once(' ').ok_or("expected NAME BALANCE")?;
    if !is_name(name) {
        return Err("bad account name".into());
    }
    Ok((name, number(balance)?))
}

fn known(name: &str, ids: &HashMap<String, usize>) -> Result<usize, String> {
    ids.get(name).copied().ok_or_else(|| format!("unknown account {name}"))
}

fn transfer(part: &str, ids: &HashMap<String, usize>) -> Result<Transfer, String> {
    let shape = "expected FROM>TO:AMOUNT";
    let (accounts, amount) = part.split_once(':').ok_or(shape)?;
    let (source, target) = accounts.split_once('>').ok_or(shape)?;
    Ok(Transfer {
        source: known(source, ids)?,
        target: known(target, ids)?,
        amount: number(amount)?,
    })
}

pub fn batch(line: &str, ids: &HashMap<String, usize>) -> Result<Vec<Transfer>, String> {
    line.split(',').map(|part| transfer(part, ids)).collect()
}
