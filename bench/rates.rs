pub fn fee(amount: u64) -> u64 {
    if amount < 4000 {
        return 100;
    }
    (amount.wrapping_mul(3).wrapping_add(99)) / 100
}
