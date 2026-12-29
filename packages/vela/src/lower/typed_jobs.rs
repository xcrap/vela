// Background job callbacks. `net.submit` carries a text Result and
// `net.submitWord` carries a checked word, Result<u64>, through the worker.
// The rebuilt compiler obtains both callback signatures from callcheck.vel.
#![cfg(not(vela_bootstrap))]
use super::*;

/// The payload type a job provider returns and its completion receives.
pub(super) fn reply(name: &str) -> Option<Ty> {
    match name {
        "net.submit" => Some(Ty::Result),
        "net.submitWord" => Some(Ty::Checked(Box::new(Ty::U64))),
        _ => None,
    }
}

impl Ctx<'_> {
    /// Check the provider (slot 4) or completion (slot 5) of a job submission.
    pub(super) fn job_callback(&mut self, reply: Ty, index: usize, e: Expr) -> Res<Val> {
        use Ty::*;
        if index == 4 {
            return self.function_ref(e, &[(false, Str)], &reply);
        }
        self.function_ref(e, &[(true, Reactor), (false, U64), (false, reply)], &Void)
    }
}
