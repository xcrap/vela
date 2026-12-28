// The public Request and Response records live in @std/http.vel. Native
// services consume ordinary words, and never take ownership of caller storage.
use super::*;

pub(super) fn signature(name: &str) -> Option<(&'static str, &'static [Ty], Ty)> {
    use Ty::*;
    let (symbol, args): (&str, &[Ty]) = match name {
        "get" => ("vx_http_get", &[Str]),
        "post" => ("vx_http_post", &[Str, Str]),
        "serve" => ("vx_http_serve", &[U64, Str, U64]),
        "encode" => ("vx_http_encode", &[Str]),
        "encodeBytes" => ("vx_http_bytes", &[Bytes]),
        "decodeInto" => ("vx_http_decode_into", &[Str, Bytes]),
        "decode" => ("vx_http_decode", &[Str]),
        "field" => ("vx_http_field", &[Str, Str, Str]),
        "file" => ("vx_http_file", &[Str, Str, Str, Str]),
        "session" => ("vx_http_session", &[]),
        "clearCookies" => ("vx_http_clear_cookies", &[Str]),
        "closeSession" => ("vx_http_close_session", &[Str]),
        "queue" => ("vx_http_queue", &[Str, Str, Str, Str, Str, Str, Str, Str]),
        "wait" => ("vx_http_wait", &[Str]),
        "cancel" => ("vx_http_cancel", &[Str]),
        "poll" => ("vx_http_poll", &[Str, U64]),
        "streamHead" => ("vx_http_stream_head", &[Str]),
        "readChunk" => ("vx_http_read_chunk", &[Str]),
        "statusCode" => return Some(("vx_http_status_code", &[Str], U64)),
        "responseHeaders" => return Some(("vx_http_response_headers", &[Str], Str)),
        "responseBody" => return Some(("vx_http_response_body", &[Str], Str)),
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
        "body64" => ("vx_http_body64", &[Str]),
        "respond" => ("vx_http_respond", &[Str, U64, Str, Str]),
        "respond64" => ("vx_http_respond64", &[Str, U64, Str, Str]),
        "start" => ("vx_http_start", &[Str, U64, Str]),
        "chunk64" => ("vx_http_chunk64", &[Str, Str]),
        "chunk" => ("vx_http_chunk", &[Str, Str]),
        "finish" => ("vx_http_finish", &[Str]),
        "shutdown" => ("vx_http_shutdown", &[Str]),
        "wsConnect" => ("vx_http_ws_connect", &[Str, Str, U64]),
        "wsUpgrade" => ("vx_http_ws_upgrade", &[Str, U64]),
        "wsSend" => ("vx_http_ws_send", &[Str, Str]),
        "wsSendBinary" => ("vx_http_ws_send_binary", &[Str, Str]),
        "wsRead" => ("vx_http_ws_read", &[Str]),
        "wsBinary" => ("vx_http_ws_binary", &[Str]),
        "wsPing" => ("vx_http_ws_ping", &[Str, Str]),
        "wsClose" => ("vx_http_ws_close", &[Str, U64, Str]),
        "readInto" => return Some(("vx_http_read_into", &[Str, Bytes], Checked(Box::new(U64)))),
        "waitInto" => ("vx_http_wait_into", &[Str, Bytes]),
        "supportsVersion" => return Some(("vx_http_supports_version", &[Str], Bool)),
        "responseVersion" => return Some(("vx_http_response_version", &[Str], Str)),
        "waitBytes" => return Some(("vx_http_wait_bytes", &[Str], Checked(Box::new(Blob)))),
        "queueBytes" => (
            "vx_http_queue_bytes",
            &[Str, Str, Str, Bytes, Str, Str, Str],
        ),
        "jobHead" => ("vx_http_job_head", &[Str]),
        "configure" => ("vx_http_configure", &[Str, Str, Str]),
        "bodyChunk" => return Some(("vx_http_body_chunk", &[Str], Checked(Box::new(Blob)))),
        "bodyBytes" => return Some(("vx_http_body_bytes", &[Str], Checked(Box::new(Blob)))),
        "respondBytes" => ("vx_http_respond_bytes", &[Str, U64, Str, Bytes]),
        "chunkBytes" => ("vx_http_chunk_bytes", &[Str, Bytes]),
        "peer" => ("vx_http_peer", &[Str]),
        "metrics" => ("vx_http_metrics", &[Str]),
        "clockMillis" => return Some(("vx_http_clock_millis", &[], U64)),
        "headLength" => ("vx_http_head_length", &[Str, U64, Str, U64]),
        "openAsset" => ("vx_http_open_asset", &[Str]),
        "closeAsset" => ("vx_http_close_asset", &[Str]),
        "assetSize" => return Some(("vx_http_asset_size", &[Str], Checked(Box::new(U64)))),
        "assetTag" => ("vx_http_asset_tag", &[Str]),
        "assetModified" => ("vx_http_asset_modified", &[Str]),
        "readAsset" => {
            return Some((
                "vx_http_read_asset",
                &[Str, U64, U64],
                Checked(Box::new(Blob)),
            ))
        }
        "hasCodec" => return Some(("vx_http_has_codec", &[Str], Bool)),
        "compressBytes" => {
            return Some((
                "vx_http_compress_bytes",
                &[Str, Bytes],
                Checked(Box::new(Blob)),
            ))
        }
        "textBytes" => return Some(("vx_http_text_bytes", &[Str], Checked(Box::new(Blob)))),
        "clientCertificate" => {
            return Some((
                "vx_http_client_certificate",
                &[Str],
                Checked(Box::new(Blob)),
            ))
        }
        "bytesText" => ("vx_http_bytes_text", &[Bytes]),
        "trace" => ("vx_http_trace", &[Str]),
        "wsOpen" => ("vx_http_ws_open", &[Str, Str, U64, Str, Bool]),
        "wsAccept" => ("vx_http_ws_accept", &[Str, U64, Str, Bool]),
        "wsProtocol" => ("vx_http_ws_protocol", &[Str]),
        "wsCompressed" => ("vx_http_ws_compressed", &[Str]),
        "wsPoll" => ("vx_http_ws_poll", &[Str, U64]),
        "wsWaitAny" => ("vx_http_ws_wait_any", &[U64]),
        "wsSendBytes" => ("vx_http_ws_send_bytes", &[Str, Bytes]),
        "wsReadBlob" => return Some(("vx_http_ws_read_blob", &[Str], Checked(Box::new(Blob)))),
        "wsQueue" => ("vx_http_ws_queue", &[Str, Str]),
        "wsQueueBytes" => ("vx_http_ws_queue_bytes", &[Str, Bytes]),
        "wsFlush" => ("vx_http_ws_flush", &[Str, U64]),
        "wsAbort" => ("vx_http_ws_abort", &[Str]),
        _ => return None,
    };
    Some((symbol, args, Result))
}

impl Ctx<'_> {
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
                "vx_http_run",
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
        let r = self.reg();
        let second = self.reg();
        self.code
            .push(Invoke(vec![r, second], symbol.into(), words));
        self.temps.extend([Reg(r), Reg(second)]);
        Ok((Ty::Result, Reg(r)))
    }
}
