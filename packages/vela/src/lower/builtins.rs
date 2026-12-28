// Built-in operations with no user-visible pointers. The C ABI returns Result
// as two owned strings in x0 and x1. Both can safely be retained independently.
use super::*;

pub(super) fn signature(name: &str) -> Option<(&'static str, &'static [Ty], Ty)> {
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
        "writeFile" => ("vx_write_file", &[Str, Str], Result),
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
        _ if name.starts_with("http.") => return super::http::signature(&name[5..]),
        _ => return None,
    })
}

impl Ctx<'_> {
    // The outer Option distinguishes unknown names from void functions.
    pub(super) fn builtin(
        &mut self,
        p: Pos,
        name: &str,
        args: &[(bool, Expr)],
    ) -> Res<Option<Option<(Ty, Val)>>> {
        if matches!(name, "http.run" | "http.wsHandoff") {
            return Ok(Some(Some(self.http_handler(p, name, args)?)));
        }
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
        if matches!(name, "vectors" | "byteVectors" | "dict" | "wordMap" | "array" | "vector" | "byteVector" | "stringVector") {
            return err(
                p,
                "array_context",
                "assign the collection to a fresh local name first",
            );
        }
        if matches!(name, "hasKey" | "keyAt" | "valueAt") {
            let [(false, Expr(pos, E::Var(id))), (false, k)] = args else {
                return err(p, "arity", format!("use {name}(dictionary, keyOrIndex)"));
            };
            let binding = self.lookup(*pos, id)?;
            if let Binding::WordMap(ptr, _) = binding {
                if name != "hasKey" {
                    return err(
                        *pos,
                        "type_mismatch",
                        format!("{name} expects a string dictionary"),
                    );
                }
                let key = self.value(k, Ty::U64)?;
                return Ok(Some(Some((
                    Ty::Bool,
                    self.native("vx_word_has", vec![ptr, key]),
                ))));
            }
            let Binding::Dict(ptr, _) = binding else {
                return err(
                    *pos,
                    "type_mismatch",
                    format!("{name} expects a dictionary"),
                );
            };
            if matches!(name, "keyAt" | "valueAt") {
                let i = self.value(k, Ty::U64)?;
                // Both helpers perform the bounds check before touching storage.
                if name == "valueAt" {
                    return Ok(Some(Some((
                        Ty::U64,
                        self.native("vx_dict_value", vec![ptr, i]),
                    ))));
                }
                return Ok(Some(Some(self.new_text("vx_dict_key", vec![ptr, i]))));
            }
            let key = self.value(k, Ty::Str)?;
            return Ok(Some(Some((
                Ty::Bool,
                self.native("vx_dict_has", vec![ptr, key]),
            ))));
        }
        let spec = if name == "files" && args.len() == 2 {
            Some(("vx_files_under", &[Ty::Str, Ty::Str][..], Ty::Result))
        } else {
            signature(name)
        };
        let mut words = vec![];
        let (symbol, out) = if matches!(name, "sqlite.exec" | "sqlite.query" | "sqlite.batch" | "sqlite.scan") {
            if !(2..=6).contains(&args.len()) {
                return err(
                    p,
                    "arity",
                    "expected a database path, SQL and up to four text bindings",
                );
            }
            for (marker, arg) in args {
                if *marker {
                    return err(arg.0, "borrow_mode", "pass text parameters by value");
                }
                words.push(self.value(arg, Ty::Str)?);
            }
            words.resize(6, Imm(0));
            words.push(Imm(match name {
                "sqlite.query" => 1,
                "sqlite.batch" => 2,
                "sqlite.scan" => 3,
                _ => 0,
            }));
            ("vx_sql", Ty::Result)
        } else if let Some((symbol, params, out)) = spec {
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
                    if *marker {
                        return err(e.0, "borrow_mode", "pass the handler by name");
                    }
                    words.push(self.net_handler(name, index, e)?);
                    continue;
                }
                if *ty == Ty::Reactor {
                    words.push(self.reactor_argument(e, *marker, !matches!(name, "net.pending" | "net.running"))?);
                    continue;
                }
                if *ty == Ty::Socket {
                    let write = !matches!(name, "net.port" | "net.peerHost" | "net.peerPort");
                    if *marker != write {
                        return err(e.0, "borrow_mode", if write { "use mut for the socket" } else { "remove mut for a shared socket" });
                    }
                    let E::Var(id) = &e.1 else {
                        return err(e.0, "buffer_argument", "expected a named socket");
                    };
                    let Binding::Socket(ptr, writable) = self.lookup(e.0, id)? else {
                        return err(e.0, "type_mismatch", "expected a Socket");
                    };
                    if write && !writable {
                        return err(e.0, "read_only", "socket mutation requires mut");
                    }
                    if socket == Some(ptr) {
                        return err(e.0, "borrow_conflict", "use distinct sockets");
                    }
                    socket = Some(ptr);
                    words.push(ptr);
                    continue;
                }
                // Dictionary outputs always require exclusive access.
                if *ty == Ty::Dict {
                    if !*marker {
                        return err(e.0, "borrow_mode", "use mut for the dictionary");
                    }
                    let E::Var(id) = &e.1 else {
                        return err(e.0, "buffer_argument", "expected a named dictionary");
                    };
                    let Binding::Dict(ptr, write) = self.lookup(e.0, id)? else {
                        return err(e.0, "type_mismatch", "expected a dictionary");
                    };
                    if !write {
                        return err(e.0, "read_only", "dictionary mutation requires mut");
                    }
                    words.push(ptr);
                    continue;
                }
                if matches!(ty, Ty::Bytes | Ty::Words) {
                    let write = match name {
                        "copyBytes" => index == 0,
                        "http.compressNative" => index == 2,
                        "net.read"
                        | "http.assetInfo"
                        | "http.readAssetInto"
                        | "http.metricSnapshot"
                        | "http.fetchNative"
                        | "http.readInto"
                        | "http.waitInto"
                        | "hex.decode"
                        | "jsonEvents"
                        | "jsonNumericRows"
                        | "jsonRows"
                        | "scan.putVarint" => true,
                        _ => false,
                    };
                    if *marker != write {
                        return err(
                            e.0,
                            "borrow_mode",
                            if write {
                                "use mut for the output buffer"
                            } else {
                                "remove mut for a shared buffer"
                            },
                        );
                    }
                    if *ty == Ty::Bytes && self.blob_loan(e, write, &mut words)? {
                        continue;
                    }
                    let E::Var(id) = &e.1 else {
                        return err(e.0, "buffer_argument", "expected a named buffer");
                    };
                    let Binding::Buffer(actual, ..) = self.lookup(e.0, id)? else {
                        return err(e.0, "type_mismatch", format!("expected {ty}"));
                    };
                    expect(e.0, ty.clone(), actual)?;
                    let (base, len) = self.buffer(e.0, id, write)?;
                    if name == "http.compressNative" && index == 2 && words[1] == base {
                        return err(
                            e.0,
                            "borrow_conflict",
                            "compression needs two distinct buffers",
                        );
                    }
                    if name == "copyBytes" && index == 2 && words[0] == base {
                        return err(e.0, "borrow_conflict", "copyBytes needs two distinct buffers");
                    }
                    words.extend([base, len]);
                    continue;
                }
                if *marker {
                    return err(e.0, "borrow_mode", "pass this argument by value");
                }
                words.push(self.value(e, ty.clone())?);
            }
            if name.starts_with("http.") {
                self.http_policies(p, name, &mut words)?;
            }
            if name == "scan.little64" {
                // Both targets support unaligned little-endian word loads.
                // Check length before subtracting and avoid offset + 8 overflow.
                let (base, len, at) = (words[0], words[1], words[2]);
                let why = "64-bit read out of bounds";
                self.guard(p, Lt, len, Imm(8), why)?;
                let limit = self.reg();
                self.code.push(Bin(limit, Sub, len, Imm(8)));
                self.guard(p, Gt, at, Reg(limit), why)?;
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
