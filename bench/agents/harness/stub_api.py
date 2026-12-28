"""A local stand-in for the Claude Messages API that replays scripted steps.

It lets the self-test drive the real `claude` command through the sandbox, the
compiler shims and the usage accounting without calling a model.
"""
import http.server
import json
import threading


class StubAPI:
    """Answer the n-th request of a conversation with the n-th scripted step.

    A step is a list of content blocks. After the last step the reply is a
    plain text message, which ends the agent's loop.
    """

    def __init__(self, steps):
        self.steps, self.requests = steps, []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, status, kind, body):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply(404, "application/json", b"{}")

            do_HEAD = do_GET

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if not self.path.startswith("/v1/messages") or "count_tokens" in self.path:
                    return self.reply(404, "application/json", b"{}")
                request = json.loads(raw)
                names = {t.get("name") for t in request.get("tools", [])}
                turn = sum(m["role"] == "assistant" for m in request["messages"])
                main = "Bash" in names
                if main:
                    outer.requests.append(request)
                blocks = outer.steps[turn] if main and turn < len(outer.steps) else [
                    {"type": "text", "text": "Done."}]
                message = outer.message(turn, request["model"], blocks)
                if request.get("stream"):
                    return self.reply(200, "text/event-stream", events(message))
                self.reply(200, "application/json", json.dumps(message).encode())

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def message(turn, model, blocks):
        # Fixed, distinct counts make a wrong sum visible in the self-test.
        tools = any(b["type"] == "tool_use" for b in blocks)
        return {"id": f"msg_stub_{turn}", "type": "message", "role": "assistant", "model": model,
                "content": [dict(b, id=f"toolu_{turn}_{i}") if b["type"] == "tool_use" else b
                            for i, b in enumerate(blocks)],
                "stop_reason": "tool_use" if tools else "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 10, "cache_creation_input_tokens": 200,
                          "cache_read_input_tokens": 1000 * turn, "output_tokens": 30 + turn}}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def events(message):
    out = []

    def send(kind, **data):
        out.append(f"event: {kind}\ndata: {json.dumps(dict(data, type=kind))}\n\n")

    usage = message["usage"]
    send("message_start", message=dict(message, content=[], stop_reason=None,
                                       usage=dict(usage, output_tokens=1)))
    for i, block in enumerate(message["content"]):
        if block["type"] == "tool_use":
            send("content_block_start", index=i, content_block=dict(block, input={}))
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        else:
            send("content_block_start", index=i, content_block={"type": "text", "text": ""})
            delta = {"type": "text_delta", "text": block["text"]}
        send("content_block_delta", index=i, delta=delta)
        send("content_block_stop", index=i)
    send("message_delta", delta={"stop_reason": message["stop_reason"], "stop_sequence": None},
         usage={"output_tokens": usage["output_tokens"]})
    send("message_stop")
    return "".join(out).encode()
