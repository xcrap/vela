use crate::stock::Item;

fn counts(quantity: u64, reserved: u64) -> String {
    format!("{quantity} {reserved} {}", quantity - reserved)
}

pub fn item_line(item: &Item) -> String {
    format!("{} {} {}", item.sku, item.name, counts(item.quantity, item.reserved))
}

pub fn total_line(quantity: u64, reserved: u64) -> String {
    format!("total {}", counts(quantity, reserved))
}

pub fn low_line(skus: &[String]) -> String {
    if skus.is_empty() {
        return "low: none".to_string();
    }
    format!("low: {}", skus.join(", "))
}
