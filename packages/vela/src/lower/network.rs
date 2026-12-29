// Net operations expose a checked word (value, owned error) or a text Result.
// Socket owners are created by assignment, never by a scalar expression.
use super::*;

pub(super) fn signature(name: &str) -> Option<(&'static str, &'static [Ty], Ty)> {
    use Ty::*;
    let checked = || Checked(Box::new(U64));
    Some(match name {
        "net.socket" => ("vx_net_new", &[], Socket),
        "net.reactor" => ("vx_net_reactor", &[], Reactor),
        "net.id" => ("vx_net_reactor_id", &[Reactor], U64),
        "net.pending" => ("vx_net_pending", &[Reactor], U64),
        "net.running" => ("vx_net_running", &[Reactor], U64),
        "net.workerId" => ("vx_net_worker_id", &[], U64),
        "net.pool" => ("vx_net_pool", &[Reactor, U64], checked()),
        "net.limit" => ("vx_net_limit", &[Reactor, U64], checked()),
        "net.resume" => ("vx_net_resume", &[Reactor, U64, Str], checked()),
        "net.submit" => (
            "vx_net_submit",
            &[Reactor, U64, Str, U64, Void, Void],
            checked(),
        ),
        "net.submitWord" => (
            "vx_net_submit_word",
            &[Reactor, U64, Str, U64, Void, Void],
            checked(),
        ),
        "net.schedule" => (
            "vx_net_schedule",
            &[Reactor, Socket, U64, Bool, U64, U64, Void],
            checked(),
        ),
        "net.at" => ("vx_net_at", &[Reactor, U64, U64, Void], checked()),
        "net.step" => ("vx_net_step", &[Reactor, U64], checked()),
        "net.abort" => ("vx_net_abort", &[Reactor, U64], checked()),
        "net.now" => ("vx_net_now", &[], U64),
        "net.listenReusable" => ("vx_net_listen_reusable", &[Socket, Str, U64], checked()),
        "net.listen" => ("vx_net_listen", &[Socket, Str, U64], checked()),
        "net.connect" => ("vx_net_connect", &[Socket, Str, U64], checked()),
        "net.bind" => ("vx_net_bind", &[Socket, Str, U64], checked()),
        "net.accept" => ("vx_net_accept", &[Socket, Socket], checked()),
        "net.wait" => ("vx_net_wait", &[Socket, Bool, U64], checked()),
        "net.readBatch" => ("vx_net_read_batch", &[Socket, U64], checked()),
        "net.read" => ("vx_net_read", &[Socket, Bytes, U64, U64], checked()),
        "net.write" => ("vx_net_write", &[Socket, Bytes, U64, U64], checked()),
        "net.sendTo" => (
            "vx_net_send_to",
            &[Socket, Bytes, U64, U64, Str, U64],
            checked(),
        ),
        "net.port" => ("vx_net_port", &[Socket], checked()),
        "net.peerHost" => ("vx_net_peer_host", &[Socket], Result),
        "net.peerPort" => ("vx_net_peer_port", &[Socket], checked()),
        "net.join" => ("vx_net_join", &[Socket, U64], checked()),
        // The second slot is a checked function reference, resolved during lowering.
        "net.spawn" => ("vx_net_spawn", &[Socket, Void], checked()),
        "net.dispatch" => ("vx_net_dispatch", &[Socket, Void], checked()),
        "net.cancel" => ("vx_net_cancel", &[Socket], Void),
        "net.close" => ("vx_net_close", &[Socket], Void),
        _ => return None,
    })
}

impl Ctx<'_> {
    #[cfg(not(vela_bootstrap))]
    pub(super) fn net_handler(&mut self, name: &str, index: usize, e: Expr) -> Res<Val> {
        use Ty::*;
        if let Some(reply) = super::typed_jobs::reply(name) {
            return self.job_callback(reply, index, e);
        }
        match name {
            "net.spawn" | "net.dispatch" => self.function_ref(e, &[(true, Socket)], &Void),
            "net.schedule" | "net.at" => self.function_ref(
                e,
                &[
                    (true, Reactor),
                    (true, Socket),
                    (true, Bytes),
                    (true, Words),
                    (false, U64),
                    (false, U64),
                ],
                &U64,
            ),
            _ => unreachable!("missing network callback signature"),
        }
    }

    #[cfg(vela_bootstrap)]
    pub(super) fn net_handler(&mut self, name: &str, index: usize, e: Expr) -> Res<Val> {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_native_handler")]
            fn vela_native_handler(name: *const u8, len: usize, slot: usize) -> u64;
        }

        // Decode the layout tags. The only checked payload in a network
        // handler is a word. The Vela planner selects each signature.
        fn ty(tag: u8) -> Ty {
            match tag {
                b'0' => Ty::Void,
                b'u' => Ty::U64,
                b's' => Ty::Str,
                b'S' => Ty::Socket,
                b'E' => Ty::Reactor,
                b'a' => Ty::Bytes,
                b'w' => Ty::Words,
                b'R' => Ty::Result,
                b'?' => Ty::Checked(Box::new(Ty::U64)),
                _ => unreachable!("invalid Vela handler tag"),
            }
        }

        // SAFETY: the callee reads the borrowed name only during this call.
        let plan = unsafe { vela_native_handler(name.as_ptr(), name.len(), index) };
        let [result, tags @ ..] = plan.to_le_bytes();
        let mut inputs = [const { (false, Ty::Void) }; 7];
        let count = tags.iter().position(|&t| t == 0).unwrap_or(tags.len());
        for (input, tag) in inputs.iter_mut().zip(&tags[..count]) {
            *input = (tag & 128 != 0, ty(tag & 127));
        }
        self.function_ref(e, &inputs[..count], &ty(result))
    }

    pub(super) fn reactor_argument(&self, e: Expr, write: bool) -> Res<Val> {
        let E::Var(id) = e.node() else {
            return err(e.pos(), "buffer_argument", "expected a named reactor");
        };
        let Binding::Reactor(ptr, writable) = self.lookup(e.pos(), id)? else {
            return err(e.pos(), "type_mismatch", "expected a Reactor");
        };
        if write && !writable {
            return err(e.pos(), "read_only", "reactor mutation requires mut");
        }
        Ok(ptr)
    }
}
