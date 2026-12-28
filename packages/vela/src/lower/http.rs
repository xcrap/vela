// The public Request and Response records live in @std/http.vel. Native
// services consume ordinary words, and never take ownership of caller storage.
use super::*;

pub(super) fn signature(name: &str) -> Option<(&'static str, &'static [Ty], Ty)> {
    use Ty::*;
    let (symbol, args): (&str, &[Ty]) = match name {
        "fetchNative" => ("vx_http_fetch_checked", &[Str, Str, Str, U64, U64, Words]),
        "maxPathBytes" => return Some(("vx_http_max_path_bytes", &[], U64)),
        "queueNative" => (
            "vx_http_queue_native",
            &[
                Str, Str, Str, Str, Str, Str, Str, U64, Str, Str, U64, Str, Str, Str, Str, U64,
                U64, U64, U64, U64, Words,
            ],
        ),
        "queueBytesNative" => (
            "vx_http_queue_bytes_native",
            &[
                Str, Str, Str, Bytes, Str, Str, U64, Str, Str, U64, Str, Str, Str, Str, U64, U64,
                U64, U64, U64,
            ],
        ),
        "session" => ("vx_http_session", &[]),
        "clearCookies" => ("vx_http_clear_cookies", &[Str]),
        "closeSession" => ("vx_http_close_session", &[Str]),
        "waitNative" => ("vx_http_wait", &[Str]),
        "binaryJob" => return Some(("vx_http_binary_job", &[Str], Bool)),
        "cancel" => ("vx_http_cancel", &[Str]),
        "poll" => ("vx_http_poll", &[Str, U64]),
        "streamHead" => ("vx_http_stream_head", &[Str]),
        "readChunkBytes" => {
            return Some(("vx_http_read_chunk_bytes", &[Str], Checked(Box::new(Blob))))
        }
        "listenTls" => ("vx_http_listen_tls", &[Str, U64, Str, Str]),
        "listenConcurrent" => ("vx_http_listen_concurrent", &[Str, U64]),
        "protocol" => ("vx_http_protocol", &[Str]),
        "listen" => ("vx_http_listen", &[Str, U64]),
        "port" => ("vx_http_port", &[Str]),
        "acceptFor" => ("vx_http_accept_for", &[Str, U64]),
        "accept" => ("vx_http_accept", &[Str]),
        "method" => ("vx_http_method", &[Str]),
        "target" => ("vx_http_target", &[Str]),
        "trailers" => ("vx_http_trailers", &[Str]),
        "headers" => ("vx_http_headers", &[Str]),
        "header" => ("vx_http_header", &[Str, Str]),
        "body" => ("vx_http_body", &[Str]),
        "respond" => ("vx_http_respond", &[Str, U64, Str, Str]),
        "start" => ("vx_http_start", &[Str, U64, Str]),
        "chunk" => ("vx_http_chunk", &[Str, Str]),
        "finish" => ("vx_http_finish", &[Str]),
        "shutdown" => ("vx_http_shutdown", &[Str]),
        "wsSend" => ("vx_http_ws_send", &[Str, Str]),
        "wsBinary" => ("vx_http_ws_binary", &[Str]),
        "wsPing" => ("vx_http_ws_ping", &[Str, Str]),
        "wsClose" => ("vx_http_ws_close", &[Str, U64, Str]),
        "readInto" => return Some(("vx_http_read_into", &[Str, Bytes], Checked(Box::new(U64)))),
        "waitInto" => ("vx_http_wait_into", &[Str, Bytes]),
        "supportsVersion" => return Some(("vx_http_supports_version", &[Str], Bool)),
        "waitBytes" => return Some(("vx_http_wait_bytes", &[Str], Checked(Box::new(Blob)))),
        "jobHead" => ("vx_http_job_head", &[Str]),
        "configureNative" => ("vx_http_configure", &[Str, Str, Str, U64]),
        "bodyChunk" => return Some(("vx_http_body_chunk", &[Str], Checked(Box::new(Blob)))),
        "bodyBytes" => return Some(("vx_http_body_bytes", &[Str], Checked(Box::new(Blob)))),
        "respondBytes" => ("vx_http_respond_bytes", &[Str, U64, Str, Bytes]),
        "chunkBytes" => ("vx_http_chunk_bytes", &[Str, Bytes]),
        "peer" => ("vx_http_peer", &[Str]),
        "metricSnapshot" => ("vx_http_metric_snapshot", &[Str, Words]),
        "headLength" => ("vx_http_head_length", &[Str, U64, Str, U64]),
        "openAsset" => ("vx_http_open_asset", &[Str]),
        "closeAsset" => ("vx_http_close_asset", &[Str]),
        "assetInfo" => ("vx_http_asset_info", &[Str, Words]),
        "readAssetInto" => {
            return Some((
                "vx_http_read_asset_into",
                &[Str, U64, Bytes],
                Checked(Box::new(U64)),
            ))
        }
        "readAsset" => {
            return Some((
                "vx_http_read_asset",
                &[Str, U64, U64],
                Checked(Box::new(Blob)),
            ))
        }
        "hasCodec" => return Some(("vx_http_has_codec", &[Str], Bool)),
        "compressNative" => {
            return Some((
                "vx_http_compress_into",
                &[Str, Bytes, Bytes, U64],
                Checked(Box::new(U64)),
            ))
        }
        "textBytes" => return Some(("vx_blob_from_text", &[Str], Checked(Box::new(Blob)))),
        "clientCertificate" => {
            return Some((
                "vx_http_client_certificate",
                &[Str],
                Checked(Box::new(Blob)),
            ))
        }
        "bytesText" => ("vx_blob_to_text", &[Bytes]),
        "trace" => ("vx_http_trace", &[Str]),
        "wsOpenNative" => ("vx_http_ws_open", &[Str, Str, U64, Str, Bool]),
        "wsAcceptNative" => ("vx_http_ws_accept", &[Str, U64, Str, Bool]),
        "wsProtocol" => ("vx_http_ws_protocol", &[Str]),
        "wsCompressed" => ("vx_http_ws_compressed", &[Str]),
        "wsPollNative" => ("vx_http_ws_poll", &[Str, U64]),
        "wsWaitAnyNative" => ("vx_http_ws_wait_any", &[U64]),
        "wsSendBytes" => ("vx_http_ws_send_bytes", &[Str, Bytes]),
        "wsReadBlob" => return Some(("vx_http_ws_read_blob", &[Str], Checked(Box::new(Blob)))),
        "wsQueue" => ("vx_http_ws_queue", &[Str, Str]),
        "wsQueueBytes" => ("vx_http_ws_queue_bytes", &[Str, Bytes]),
        "wsFlushNative" => ("vx_http_ws_flush", &[Str, U64]),
        "wsAbort" => ("vx_http_ws_abort", &[Str]),
        _ => return None,
    };
    Some((symbol, args, Result))
}

impl Ctx<'_> {
    // Bind only the bundled, checked protocol functions. Native code borrows
    // buffers for one call and may retain the static function address. Pass
    // the address explicitly so normal reachability and linking still apply.
    fn http_policy(&mut self, p: Pos, name: &str, params: &[(bool, Ty)]) -> Res<Val> {
        let target = if self.prefix == "http." {
            E::Var(name.into())
        } else {
            E::Field("http".into(), name.into())
        };
        self.function_ref(&Expr(p, target), params, &Ty::U64)
    }

    pub(super) fn http_policies(&mut self, p: Pos, name: &str, words: &mut Vec<Val>) -> Res<()> {
        use Ty::*;
        const INPUT: (bool, Ty) = (false, Ty::Bytes);
        const WORD: (bool, Ty) = (false, Ty::U64);
        match name {
            "http.accept" | "http.acceptFor" => {
                words.push(self.http_policy(p, "directPolicy", &[INPUT, (true, Words), WORD])?);
                words.push(self.http_policy(
                    p,
                    "directWrite",
                    &[INPUT, (true, Bytes), (false, Words), WORD],
                )?);
            }
            "http.fetchNative"
            | "http.metricSnapshot"
            | "http.compressNative"
            | "http.configureNative"
            | "http.waitNative"
            | "http.binaryJob"
            | "http.assetInfo"
            | "http.maxPathBytes"
            | "http.queueNative"
            | "http.queueBytesNative"
            | "http.wsOpenNative"
            | "http.wsAcceptNative"
            | "http.wsWaitAnyNative"
            | "http.wsPollNative"
            | "http.wsFlushNative"
                if self.prefix != "http." =>
            {
                return err(p, "unknown_function", "internal HTTP adapter");
            }
            "http.fetchNative" => {
                words.push(self.function_ref(
                    &Expr(p, E::Var("textResponseLine".into())),
                    &[INPUT, (true, Words), WORD],
                    &Checked(Box::new(U64)),
                )?);
            }
            "http.wsOpenNative" | "http.wsAcceptNative" => {
                words.push(self.http_policy(
                    p,
                    "wsWireHandshake",
                    &[INPUT, INPUT, INPUT, (true, Bytes)],
                )?);
                words.push(self.http_policy(
                    p,
                    "wsWireParse",
                    &[INPUT, (true, Words), WORD, WORD, WORD],
                )?);
                words.push(self.http_policy(
                    p,
                    "wsWireWrite",
                    &[(true, Bytes), WORD, WORD, WORD, WORD, WORD],
                )?);
            }
            "http.queueNative" | "http.queueBytesNative" => {
                words.push(self.http_policy(
                    p,
                    "transferDecision",
                    &[(false, Str), WORD, WORD, WORD, WORD],
                )?);
                words.push(self.function_ref(
                    &Expr(p, E::Var("resumeDecision".into())),
                    &[(false, Str), WORD, (false, Str), WORD],
                    &Checked(Box::new(U64)),
                )?);
                words.push(self.function_ref(
                    &Expr(p, E::Var("clientPolicy".into())),
                    &[INPUT, (false, Words), WORD],
                    &Checked(Box::new(U64)),
                )?);
            }
            _ => {}
        }
        Ok(())
    }

    // Only named, checked Vela functions cross this callback boundary.
    // No captured environment or borrowed argument survives the caller.
    pub(super) fn http_handler(
        &mut self,
        p: Pos,
        name: &str,
        args: &[(bool, Expr)],
    ) -> Res<(Ty, Val)> {
        let (symbol, callback, mut words, expected) = match (name, args) {
            (
                "http.run",
                [(false, server), (false, workers), (false, limit), (false, callback)],
            ) => (
                "vx_http_run_policy_v2",
                callback,
                vec![
                    self.value(server, Ty::Str)?,
                    self.value(workers, Ty::U64)?,
                    self.value(limit, Ty::U64)?,
                ],
                "expected a named Vela handler with signature fn handle(request: string) -> Result",
            ),
            ("http.wsHandoff", [(false, socket), (false, callback)]) => (
                "vx_http_ws_handoff",
                callback,
                vec![self.value(socket, Ty::Str)?],
                "expected a named Vela handler with signature fn message(socket: string) -> Result",
            ),
            ("http.wsHandoff", _) => return err(p, "arity", "use http.wsHandoff(socket, handler)"),
            _ => return err(p, "arity", "use http.run(server, workers, limit, handler)"),
        };
        let handler = self
            .function_ref(callback, &[(false, Ty::Str)], &Ty::Result)
            .map_err(|_| Error {
                pos: callback.0,
                code: "http_handler",
                message: expected.into(),
            })?;
        words.push(handler);
        if name == "http.run" {
            words.push(self.http_policy(
                p,
                "streamPolicy",
                &[
                    (false, Ty::Bytes),
                    (false, Ty::Bytes),
                    (true, Ty::Words),
                    (false, Ty::U64),
                ],
            )?);
        }
        let r = self.reg();
        let second = self.reg();
        self.code
            .push(Invoke(vec![r, second], symbol.into(), words));
        self.temps.extend([Reg(r), Reg(second)]);
        Ok((Ty::Result, Reg(r)))
    }
}
