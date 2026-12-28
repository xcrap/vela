use crate::parse::Transfer;

/// Makes the transfers of a batch from left to right. Returns false if the
/// batch is rejected.
pub fn apply(balances: &mut [u64], transfers: &[Transfer]) -> bool {
    for transfer in transfers {
        let available = balances[transfer.source];
        let received = balances[transfer.target];
        if available < transfer.amount {
            return false;
        }
        balances[transfer.source] = available - transfer.amount;
        balances[transfer.target] = received + transfer.amount;
    }
    true
}
