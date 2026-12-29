// Built-in operations with no user-visible pointers. The C ABI returns Result
// as two owned strings in x0 and x1. Both can safely be retained independently.
use super::*;

pub(crate) fn signature(name: &str) -> Option<(&'static str, &'static [Ty], Ty)> {
    if name.starts_with("net.") {
        return network::signature(name);
    }
    use Ty::*;
    Some(match name {
        "freeze" => ("vx_freeze", &[Bytes], Blob),
        "snapshot" => ("vx_snapshot", &[Bytes, U64, U64], Checked(Box::new(Blob))),
        "thaw" => ("vx_thaw", &[Blob], Bytes),
        "internKey" => ("vx_dict_intern", &[Dict, Str], U64),
        "home" => ("vx_home", &[], Str),
        "files" => ("vx_files", &[Str], Result),
        "arg" => ("vx_arg", &[U64], Str),
        "readFile" => ("vx_read_file", &[Str], Result),
        "readBlob" => ("vx_read_blob", &[Str], Checked(Box::new(Blob))),
        // Both immutable payloads carry their byte length in the same header.
        "writeFile" => ("vx_write_file", &[Str, Str], Result),
        "writeBlob" => ("vx_write_file", &[Str, Blob], Result),
        "failure" => ("vx_failure_result", &[Str], Result),
        "fail" => ("vx_fail", &[Str], Void),
        "slice" => ("vx_slice", &[Str, U64, U64], Result),
        "scan.equal" => ("vx_scan_equal", &[Bytes, Bytes], Bool),
        "scan.find" => ("vx_scan_find", &[Bytes, U64, Str], U64),
        "scan.lineLengths" => ("vx_line_lengths", &[Bytes], Words),
        "hex.encode" => ("vx_hex_encode", &[Bytes], Str),
        "hex.decode" => ("vx_hex_decode", &[Str, Bytes], Bool),
        "scan.words" => ("vx_scan_words", &[Str], U64),
        "scan.unsigned" => (
            "vx_scan_unsigned",
            &[Bytes, U64, U64],
            Struct("scan.Unsigned".into()),
        ),
        "scan.varint" => (
            "vx_varint_read", &[Bytes, U64, U64], Struct("scan.Varint".into()),
        ),
        "scan.putVarint" => ("vx_varint_write", &[Bytes, U64, U64], U64),
        "copyBytes" => ("vx_byte_copy", &[Bytes, U64, Bytes, U64, U64], Bool),
        "scan.little64" => ("", &[Bytes, U64], U64),
        "scan.utf8" => ("vx_scan_utf8", &[Bytes, U64, U64], Bool),
        "scan.integer" => (
            "vx_scan_integer",
            &[Str, U64],
            Struct("scan.Integer".into()),
        ),
        "escapeHtml" => ("vx_html", &[Str], Str),
        "jsonQuote" => ("vx_quote", &[Str], Str),
        "jsonUnquote" => ("vx_unquote", &[Str], Result),
        "jsonScan" => ("vx_json_scan", &[Str, U64, U64], U64),
        "jsonEvents" => ("vx_json_events", &[Str, Words], U64),
        "jsonNumericRows" => ("vx_json_numeric_rows", &[Str, Str, U64, Dict, Words], U64),
        "jsonRows" => ("vx_json_rows", &[Str, Str, Dict, Words], U64),
        "jsonFields" => ("vx_json_fields", &[Str, U64, Bool, Bool, Dict], U64),
        "scan.asBytes" => ("vx_blob_from_text", &[Str], Checked(Box::new(Blob))),
        "scan.asText" => ("vx_blob_to_text", &[Bytes], Result),
        _ => return None,
    })
}

// The overload determines both the native entry point and the trailing
// SQLite mode word. The seed decides independently of the Vela stages.
enum TextCall {
    Files(&'static str),
    Sql(u64),
}

const FILES_ARITY: &str = "files expects 1 arguments";
const SQL_ARITY: &str = "expected a database path, SQL and up to four text bindings";

#[cfg(not(vela_bootstrap))]
fn text_call(p: Pos, name: &str, count: usize) -> Res<Option<TextCall>> {
    let mode = match name {
        "files" => return match count {
            1 => Ok(Some(TextCall::Files("vx_files"))),
            2 => Ok(Some(TextCall::Files("vx_files_under"))),
            _ => err(p, "arity", FILES_ARITY),
        },
        "sqlite.exec" => 0,
        "sqlite.query" => 1,
        "sqlite.batch" => 2,
        "sqlite.scan" => 3,
        _ => return Ok(None),
    };
    if !(2..=6).contains(&count) {
        return err(p, "arity", SQL_ARITY);
    }
    Ok(Some(TextCall::Sql(mode)))
}

#[cfg(vela_bootstrap)]
fn text_call(p: Pos, name: &str, count: usize) -> Res<Option<TextCall>> {
    if name != "files" && !name.starts_with("sqlite.") {
        return Ok(None);
    }
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_text_call")]
        fn vela_text_call(source: *const u8, len: usize, reference: u64, count: usize) -> u64;
    }
    let span = Tree::span(0, name.len());
    // SAFETY: the name and its span are valid for this synchronous call.
    let action = unsafe { vela_text_call(name.as_ptr(), name.len(), span, count) };
    if (256..=259).contains(&action) {
        return Ok(Some(TextCall::Sql(action - 256)));
    }
    match u8::try_from(action).expect("invalid text call action") {
        0 => Ok(None),
        b'F' => Ok(Some(TextCall::Files("vx_files"))),
        b'U' => Ok(Some(TextCall::Files("vx_files_under"))),
        b'B' => err(p, "arity", FILES_ARITY),
        b'Q' => err(p, "arity", SQL_ARITY),
        _ => unreachable!("invalid text call action"),
    }
}

// The seed resolves dictionary reads independently of the expression walk.
#[cfg(not(vela_bootstrap))]
fn dictionary_read(name: &str, binding: &Binding) -> u8 {
    match (binding, name) {
        (Binding::WordMap(..), "hasKey") => b'w',
        (Binding::WordMap(..), _) => b's',
        (Binding::Dict(..), "hasKey") => b'h',
        (Binding::Dict(..), "keyAt") => b'k',
        (Binding::Dict(..), "valueAt") => b'v',
        _ => b'd',
    }
}

#[cfg(vela_bootstrap)]
fn dictionary_read(name: &str, binding: &Binding) -> u8 {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_dictionary_read")]
        fn vela_dictionary_read(source: *const u8, len: usize, reference: u64, storage: u64) -> u64;
    }
    let span = Tree::span(0, name.len());
    let storage = expr_stage::access(binding).0;
    // SAFETY: the name and its span are valid for this synchronous call.
    let action = unsafe { vela_dictionary_read(name.as_ptr(), name.len(), span, storage) };
    u8::try_from(action).expect("invalid dictionary read action")
}

impl Ctx<'_> {
    // The outer Option distinguishes unknown names from void functions.
    pub(super) fn builtin(
        &mut self,
        p: Pos,
        name: &str,
        args: Args,
    ) -> Res<Option<Option<(Ty, Val)>>> {
        if name == "net.reactor" {
            return err(p, "reactor_owner", "assign net.reactor() to a fresh local");
        }
        if name == "net.socket" {
            return err(p, "socket_owner", "assign net.socket() to a fresh local");
        }
        if name == "success" {
            return Ok(Some(Some(self.success(p, args, None)?)));
        }
        if matches!(name, "push" | "pop" | "clear" | "sort" | "joinText") {
            return self.vector_op(p, name, args).map(Some);
        }
        if name == "swapRow" {
            self.swap_row(p, args)?;
            return Ok(Some(None));
        }
        if matches!(name, "vectors" | "byteVectors" | "dict" | "wordMap" | "array" | "floats" | "vector" | "byteVector" | "stringVector") {
            return err(
                p,
                "array_context",
                "assign the collection to a fresh local name first",
            );
        }
        if matches!(name, "hasKey" | "keyAt" | "valueAt") {
            let usage = || err(p, "arity", format!("use {name}(dictionary, keyOrIndex)"));
            let Some([(false, dictionary), (false, k)]) = args.exact() else {
                return usage();
            };
            let E::Var(id) = dictionary.node() else {
                return usage();
            };
            let pos = dictionary.pos();
            let binding = self.lookup(pos, id)?;
            let action = dictionary_read(name, &binding);
            let ptr = match (action, binding) {
                (b's', _) => return err(pos, "type_mismatch", format!("{name} expects a string dictionary")),
                (b'd', _) => return err(pos, "type_mismatch", format!("{name} expects a dictionary")),
                (b'w', Binding::WordMap(ptr, _)) | (b'h' | b'k' | b'v', Binding::Dict(ptr, _)) => ptr,
                _ => unreachable!("invalid dictionary read action"),
            };
            let key = self.value(k, if action == b'h' { Ty::Str } else { Ty::U64 })?;
            // Both positional helpers check bounds before touching storage.
            return Ok(Some(Some(match action {
                b'w' => (Ty::Bool, self.native("vx_word_has", vec![ptr, key])),
                b'h' => (Ty::Bool, self.native("vx_dict_has", vec![ptr, key])),
                b'k' => self.new_text("vx_dict_key", vec![ptr, key]),
                b'v' => (Ty::U64, self.native("vx_dict_value", vec![ptr, key])),
                _ => unreachable!(),
            })));
        }
        let mut words = vec![];
        let (symbol, out) = if let Some(plan) = text_call(p, name, args.len())? {
            for (marker, arg) in args.iter() {
                if marker {
                    let why = match plan {
                        TextCall::Files(_) => "pass this argument by value",
                        TextCall::Sql(_) => "pass text parameters by value",
                    };
                    return err(arg.pos(), "borrow_mode", why);
                }
                words.push(self.value(arg, Ty::Str)?);
            }
            match plan {
                TextCall::Files(symbol) => (symbol, Ty::Result),
                TextCall::Sql(mode) => {
                    words.resize(6, Imm(0));
                    words.push(Imm(mode));
                    ("vx_sql", Ty::Result)
                }
            }
        } else if let Some((mut symbol, params, out)) = signature(name) {
            if args.len() != params.len() {
                return err(
                    p,
                    "arity",
                    format!("{name} expects {} arguments", params.len()),
                );
            }
            let mut socket = None;
            for (index, ((marker, e), ty)) in args.iter().zip(params).enumerate() {
                if *ty == Ty::Void && name.starts_with("net.") {
                    if marker {
                        return err(e.pos(), "borrow_mode", "pass the handler by name");
                    }
                    words.push(self.net_handler(name, index, e)?);
                    continue;
                }
                if *ty == Ty::Reactor {
                    words.push(self.reactor_argument(e, marker, !matches!(name, "net.id" | "net.pending" | "net.running"))?);
                    continue;
                }
                if *ty == Ty::Socket {
                    let write = !matches!(name, "net.port" | "net.peerHost" | "net.peerPort");
                    if marker != write {
                        return err(e.pos(), "borrow_mode", if write { "use mut for the socket" } else { "remove mut for a shared socket" });
                    }
                    let E::Var(id) = e.node() else {
                        return err(e.pos(), "buffer_argument", "expected a named socket");
                    };
                    let Binding::Socket(ptr, writable) = self.lookup(e.pos(), id)? else {
                        return err(e.pos(), "type_mismatch", "expected a Socket");
                    };
                    if write && !writable {
                        return err(e.pos(), "read_only", "socket mutation requires mut");
                    }
                    if socket == Some(ptr) {
                        return err(e.pos(), "borrow_conflict", "use distinct sockets");
                    }
                    socket = Some(ptr);
                    words.push(ptr);
                    continue;
                }
                // Dictionary outputs always require exclusive access.
                if *ty == Ty::Dict {
                    if !marker {
                        return err(e.pos(), "borrow_mode", "use mut for the dictionary");
                    }
                    let E::Var(id) = e.node() else {
                        return err(e.pos(), "buffer_argument", "expected a named dictionary");
                    };
                    let Binding::Dict(ptr, write) = self.lookup(e.pos(), id)? else {
                        return err(e.pos(), "type_mismatch", "expected a dictionary");
                    };
                    if !write {
                        return err(e.pos(), "read_only", "dictionary mutation requires mut");
                    }
                    words.push(ptr);
                    continue;
                }
                if matches!(ty, Ty::Bytes | Ty::Words) {
                    let write = match name {
                        "copyBytes" => index == 0,
                        "net.read"
                        | "hex.decode"
                        | "jsonEvents"
                        | "jsonNumericRows"
                        | "jsonRows"
                        | "scan.putVarint" => true,
                        _ => false,
                    };
                    if marker != write {
                        return err(
                            e.pos(),
                            "borrow_mode",
                            if write {
                                "use mut for the output buffer"
                            } else {
                                "remove mut for a shared buffer"
                            },
                        );
                    }
                    if *ty == Ty::Bytes && self.blob_loan(e, write, &mut words)? {
                        // Only a whole immutable Blob has a managed header.
                        // Views and ordinary buffers still need a validated copy.
                        if name == "scan.asText" {
                            symbol = "vx_blob_share_text";
                        }
                        continue;
                    }
                    if *ty == Ty::Bytes {
                        if let Some(source) = self.byte_view(e, write, &mut words)? {
                            let first = args.iter().next().map(|(_, d)| d.node());
                            if name == "copyBytes" && matches!((first, source), (Some(E::Var(d)), Some(v)) if d == v) {
                                return err(e.pos(), "borrow_conflict", "copyBytes needs two distinct buffers");
                            }
                            continue;
                        }
                    }
                    let E::Var(id) = e.node() else {
                        return err(e.pos(), "buffer_argument", "expected a named buffer");
                    };
                    let Binding::Buffer(actual, ..) = self.lookup(e.pos(), id)? else {
                        return err(e.pos(), "type_mismatch", format!("expected {ty}"));
                    };
                    expect(e.pos(), ty.clone(), actual)?;
                    let (base, len) = self.buffer(e.pos(), id, write)?;
                    if name == "copyBytes" && index == 2 && words[0] == base {
                        return err(e.pos(), "borrow_conflict", "copyBytes needs two distinct buffers");
                    }
                    words.extend([base, len]);
                    continue;
                }
                if marker {
                    return err(e.pos(), "borrow_mode", "pass this argument by value");
                }
                words.push(self.value(e, ty.clone())?);
            }
            if name == "scan.little64" {
                // Both targets support unaligned little-endian word loads.
                // Check length before subtracting and avoid offset + 8 overflow.
                let (base, len, at) = (words[0], words[1], words[2]);
                let why = "64-bit read out of bounds";
                let offset = args.iter().nth(1).map_or(p, |(_, e)| e.pos());
                self.guard(offset, Lt, len, Imm(8), why)?;
                let limit = self.reg();
                self.code.push(Bin(limit, Sub, len, Imm(8)));
                self.guard(offset, Gt, at, Reg(limit), why)?;
                let address = self.reg();
                self.code.push(Bin(address, Add, base, at));
                let word = self.reg();
                self.code.push(LoadWord(word, Reg(address), Imm(0)));
                return Ok(Some(Some((out, Reg(word)))));
            }
            (symbol, out)
        } else {
            return Ok(None);
        };
        let value = match out {
            Ty::Blob => {
                let ptr = self.native(symbol, words);
                self.temps.push(ptr);
                Some((out, ptr))
            }
            Ty::Str => Some(self.new_text(symbol, words)),
            Ty::U64 | Ty::Bool => Some((out, self.native(symbol, words))),
            Ty::Bytes | Ty::Words | Ty::Struct(_) => {
                let first = self.reg();
                let second = self.reg();
                self.code
                    .push(Invoke(vec![first, second], symbol.into(), words));
                Some((out, Reg(first)))
            }
            Ty::Checked(_) => {
                let r = self.reg();
                let error = self.reg();
                self.code.push(Invoke(vec![r, error], symbol.into(), words));
                if self.is_managed(&out, 0) { self.temps.push(Reg(r)); }
                self.temps.push(Reg(error));
                Some((out, Reg(r)))
            }
            Ty::Result => {
                let r = self.reg();
                let second = self.reg();
                self.code
                    .push(Invoke(vec![r, second], symbol.into(), words));
                self.temps.extend([Reg(r), Reg(second)]);
                Some((Ty::Result, Reg(r)))
            }
            Ty::Void => {
                self.code.push(Call(None, symbol.into(), words));
                None
            }
            _ => unreachable!(),
        };
        Ok(Some(value))
    }
}
