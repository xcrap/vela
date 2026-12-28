use crate::stock::Item;

pub fn item_line(item: &Item) -> String {
    format!("{} {} {}", item.sku, item.name, item.quantity)
}

pub fn total_line(quantity: u64) -> String {
    format!("total {quantity}")
}

pub fn low_line(skus: &[String]) -> String {
    if skus.is_empty() {
        return "low: none".to_string();
    }
    format!("low: {}", skus.join(", "))
}
