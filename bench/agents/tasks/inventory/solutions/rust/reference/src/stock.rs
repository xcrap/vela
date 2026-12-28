pub struct Item {
    pub sku: String,
    pub name: String,
    pub quantity: u64,
    pub reserved: u64,
}

impl Item {
    pub fn available(&self) -> u64 {
        self.quantity - self.reserved
    }
}

pub fn number(digits: &str) -> Result<u64, String> {
    if digits.len() > 6 || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err("expected 1 to 6 digits".into());
    }
    digits.parse().map_err(|_| "expected 1 to 6 digits".into())
}

fn valid_sku(sku: &str) -> bool {
    (1..=8).contains(&sku.len())
        && sku.bytes().all(|b| b.is_ascii_uppercase() || b.is_ascii_digit())
}

pub fn parse(line: &str) -> Result<Item, String> {
    let fields: Vec<&str> = line.split(';').collect();
    if fields.len() != 3 && fields.len() != 4 {
        return Err("expected SKU;name;quantity or SKU;name;quantity;reserved".into());
    }
    if !valid_sku(fields[0]) {
        return Err("a SKU needs 1 to 8 uppercase letters or digits".into());
    }
    if fields[1].is_empty() {
        return Err("the name is empty".into());
    }
    let quantity = number(fields[2])?;
    let reserved = match fields.get(3) {
        Some(field) => number(field)?,
        None => 0,
    };
    if reserved > quantity {
        return Err("more units reserved than in stock".into());
    }
    Ok(Item {
        sku: fields[0].to_string(),
        name: fields[1].to_string(),
        quantity,
        reserved,
    })
}
