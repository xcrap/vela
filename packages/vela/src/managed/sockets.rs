// The public Socket is an opaque, move-only owner. Inside these Linux
// services it lends an exact-sized private byte array, never a descriptor.
use crate::ast::{Func, Ty};
use crate::ir::{Function, Inst::*, Op, Val::*};
use std::collections::{BTreeMap, BTreeSet};

const SIZE: u64 = 40;
// Two private links follow the borrowed bytes only when a worker can run.
const TRACKED: u64 = SIZE + 16;

fn service(name: &str) -> Option<&'static str> {
    Some(match name {
        "vx_net_free" | "vx_net_close" => "socketStop",
        "vx_net_cancel" => "socketCancel",
        "vx_net_listen" => "socketListen",
        "vx_net_listen_reusable" => "socketListenReusable",
        "vx_net_connect" => "socketConnect",
        "vx_net_bind" => "socketBind",
        "vx_net_port" => "socketPort",
        "vx_net_peer_port" => "socketPeerPort",
        "vx_net_peer_host" => "socketPeerHost",
        "vx_net_accept" => "socketAccept",
        "vx_net_wait" => "socketWait",
        "vx_net_read" => "socketRead",
        "vx_net_read_batch" => "socketReadBatch",
        "vx_net_write" => "socketWrite",
        "vx_net_send_to" => "socketSendTo",
        "vx_net_spawn" | "vx_net_dispatch" => "socketStart",
        "vx_net_join" => "socketJoin",
        _ => return None,
    })
}

pub fn supported(name: &str) -> bool {
    name == "vx_net_new" || service(name).is_some()
}

fn valid(f: &Func) -> bool {
    use Ty::*;
    let args = f.params.iter().map(|p| (&p.ty, p.mutable));
    let word = (&U64, false);
    let text = (&Str, false);
    let input = (&Bytes, false);
    let output = (&Bytes, true);
    let count = Checked(Box::new(U64));
    match (f.external, f.name.as_str()) {
        (false, "socketStop" | "socketCancel") => f.ret == Void && args.eq([output]),
        (false, "socketListen" | "socketListenReusable" | "socketConnect" | "socketBind") =>
            f.ret == count && args.eq([output, text, word]),
        (false, "socketPort" | "socketPeerPort") => f.ret == count && args.eq([input]),
        (false, "socketPeerHost") => f.ret == Result && args.eq([input]),
        (false, "socketAccept") => f.ret == count && args.eq([output, output]),
        (false, "socketWait") => f.ret == count && args.eq([output, (&Bool, false), word]),
        (false, "socketReadBatch") => f.ret == count && args.eq([output, word]),
        (false, "socketRead") => f.ret == count && args.eq([output, output, word, word]),
        (false, "socketWrite") => f.ret == count && args.eq([output, input, word, word]),
        (false, "socketSendTo") => f.ret == count && args.eq([output, input, word, word, text, word]),
        (false, "socketStart") => f.ret == count && args.eq([
            output, (&Callback(vec![(true, Bytes)], Box::new(Void)), false), (&Bool, false),
        ]),
        (false, "socketJoin") => f.ret == count && args.eq([output, word]),
        (false, _) => true,
        (true, "osSocketPair") => f.ret == U64 && args.eq([output]),
        (true, "osFork" | "osPid" | "osParent" | "workerCount") => f.ret == U64 && args.len() == 0,
        (true, "osParentSignal") => f.ret == U64 && args.eq([word; 5]),
        (true, "osExit" | "workerStop") => f.ret == Void && args.eq([word]),
        (true, "workerTake") => f.ret == Void && args.eq([output]),
        (true, "workerPoll") => f.ret == U64 && args.eq([word, output]),
        (true, "osSocket" | "socketThreshold") => f.ret == U64 && args.eq([word, word, word]),
        (true, "osClose") => f.ret == Void && args.eq([word]),
        (true, "osBind" | "osConnect") => f.ret == U64 && args.eq([word, input]),
        (true, "osListen" | "osAccept") => f.ret == U64 && args.eq([word, word]),
        (true, "osLocal" | "osPeer" | "osError") => f.ret == U64 && args.eq([word, output]),
        (true, "osSetOption") => f.ret == U64 && args.eq([word, word, word, input]),
        (true, "osPoll") => f.ret == U64 && args.eq([output, output]),
        (true, "osRead") => f.ret == U64 && args.eq([word, output, word, word]),
        (true, "osSendTo") => f.ret == U64 && args.eq([word, input, word, input]),
        (true, "socketReceive") => f.ret == U64 && args.eq([word, output, word, word, output]),
        (true, "socketSend") => f.ret == U64 && args.eq([word, input, word, word]),
        (true, _) => false,
    }
}

pub fn add(functions: &mut Vec<Function>) -> Result<(), String> {
    let mut roots = BTreeSet::new();
    let track = functions.iter().flat_map(|f| &f.code).any(|op| {
        matches!(op, Call(_, n, _) | Invoke(_, n, _) if service(n) == Some("socketStart"))
    });
    for f in &mut *functions {
        if !f.code.iter().any(|op| matches!(op, Call(_, n, _) | Invoke(_, n, _) if supported(n))) {
            continue;
        }
        let mut code = Vec::with_capacity(f.code.len());
        for mut op in f.code.drain(..) {
            if let Call(Some(r), name, _) = &op {
                if name == "vx_net_new" {
                    let size = if track { TRACKED } else { SIZE };
                    code.push(Call(Some(*r), "calloc".into(), vec![Imm(1), Imm(size)]));
                    code.push(Guard(Op::Eq, Reg(*r), Imm(0), "allocation failed".into()));
                    if track {
                        code.push(Call(None, "vx_socket_track".into(), vec![Reg(*r)]));
                    }
                    continue;
                }
            }
            let mut drop = None;
            if let Call(_, name, args) | Invoke(_, name, args) = &mut op {
                if let Some(target) = service(name) {
                    if name == "vx_net_free" { drop = Some(args[0]); }
                    args.insert(1, Imm(SIZE));
                    if name == "vx_net_accept" { args.insert(3, Imm(SIZE)); }
                    if target == "socketStart" { args.push(Imm((name == "vx_net_dispatch") as u64)); }
                    *name = format!("vx_service_{target}");
                    roots.insert(target);
                }
            }
            code.push(op);
            if let Some(owner) = drop {
                if track {
                    code.push(Call(None, "vx_socket_forget".into(), vec![owner]));
                }
                code.push(Call(None, "free".into(), vec![owner]));
            }
        }
        f.code = code;
    }
    if roots.is_empty() { return Ok(()); }
    let report = |e: crate::ast::Error| format!("internal socket [{}] {}", e.code, e.message);
    let mut source = crate::parse::unit(&include_str!("../runtime/sockets.vel").into(), 0)
        .map_err(report)?;
    source.seal();
    let mut symbols = BTreeMap::new();
    for f in &source.funcs {
        let name = f.name.as_str();
        if !valid(f) { return Err(format!("invalid managed socket ABI for {name}")); }
        if !f.external {
            symbols.insert(crate::runtime::symbol(name), format!("vx_service_{name}"));
        } else if name.starts_with("os") {
            symbols.insert(format!("vx_ext_{name}"), format!("vx_host_{name}"));
        }
    }
    let mut code = crate::lower::with_runtime(
        &source.funcs, &source.records, &Default::default(), false, true, true, true,
    ).map_err(report)?;
    crate::reachability::retain_services(&mut code, |name| roots.contains(name));
    super::services::rename(&mut code, &symbols);
    // Inside this one trusted service the callback borrows the full array.
    // The checked public handler receives the same base as a one-word Socket.
    for f in &mut code {
        if f.name != "vx_service_socketStart" { continue; }
        for op in &mut f.code {
            if let Indirect(out, _, args, scoped) = op {
                if *scoped || !out.is_empty() || args.len() != 2 {
                    return Err("invalid worker callback ABI".into());
                }
                args.pop();
            }
        }
    }
    functions.append(&mut code);
    Ok(())
}
