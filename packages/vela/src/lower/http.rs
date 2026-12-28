// The public Request and Response records live in @std/http.vel. Native
// services consume ordinary words, and never take ownership of caller storage.
use super::*;

pub(super) fn signature(name: &str) -> Option<(&'static str, &'static [Ty], Ty)> {
    use Ty::*;
    let (symbol, args): (&str, &[Ty]) = match name {
        "get" => ("vx_http_get", &[Str]),
        "post" => ("vx_http_post", &[Str, Str]),
        "serve" => ("vx_http_serve", &[U64, Str, U64]),
        "addHeader" => ("vx_http_add_header", &[Str, Str, Str]),
        "findHeader" => ("vx_http_find_header", &[Str, Str]),
        "encode" => ("vx_http_encode", &[Str]),
        "encodeBytes" => ("vx_http_bytes", &[Bytes]),
        "decodeInto" => ("vx_http_decode_into", &[Str, Bytes]),
        "decode" => ("vx_http_decode", &[Str]),
        "form" => ("vx_http_form", &[Str, Str, Str]),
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
        _ => return None,
    };
    Some((symbol, args, Result))
}

impl Ctx<'_> {
    // Only named, checked Vela functions cross this callback boundary.
    // No captured environment or borrowed argument survives the caller.
    pub(super) fn http_run(&mut self, p: Pos, args: &[(bool, Expr)]) -> Res<(Ty, Val)> {
        let [(false, server), (false, workers), (false, limit), (false, callback)] = args else {
            return err(p, "arity", "use http.run(server, workers, limit, handler)");
        };
        let expected =
            "expected a named Vela handler with signature fn handle(request: string) -> Result";
        let handler = self
            .function_ref(callback, &[(false, Ty::Str)], &Ty::Result)
            .map_err(|_| Error {
                pos: callback.0,
                code: "http_handler",
                message: expected.into(),
            })?;
        let words = vec![
            self.value(server, Ty::Str)?,
            self.value(workers, Ty::U64)?,
            self.value(limit, Ty::U64)?,
            handler,
        ];
        let r = self.reg();
        let second = self.reg();
        self.code
            .push(Invoke(vec![r, second], "vx_http_run".into(), words));
        self.temps.extend([Reg(r), Reg(second)]);
        Ok((Ty::Result, Reg(r)))
    }
}
