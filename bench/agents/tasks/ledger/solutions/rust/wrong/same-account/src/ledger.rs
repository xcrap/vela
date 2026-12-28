use crate::parse::Transfer;

/// Makes the transfers of a batch from left to right. Returns false if the
/// batch is rejected, and then leaves the balances as they were.
pub fn apply(balances: &mut [u64], transfers: &[Transfer]) -> bool {
    let mut next = balances.to_vec();
    for transfer in transfers {
        if transfer.source == transfer.target {
            continue;
        }
        if next[transfer.source] < transfer.amount {
            return false;
        }
        next[transfer.source] -= transfer.amount;
        next[transfer.target] += transfer.amount;
    }
    balances.copy_from_slice(&next);
    true
}
