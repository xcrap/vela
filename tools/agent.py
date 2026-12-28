#!/usr/bin/env python3
"""Read-only local MCP server. Only check and map can reach the Vela compiler."""
import argparse
from collections import deque
from difflib import get_close_matches
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

DRIVER = "vela-linux" if sys.platform == "linux" else "vela"
COMPILER = Path(__file__).resolve().parents[1] / ".build" / DRIVER
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_LINE = 64 * 1024
MAX_BYTES = 1024 * 1024
TIMEOUT = 8

TOOLS = {
    "vela_check": "Type-check a .vel entry and its imports. Returns the first diagnostic with source coordinates.",
    "vela_map": "Inspect imports, declarations, signatures, calls and callers of a checked Vela project.",
    "vela_symbol": "Return one declaration and all callers and type users potentially affected by changing it.",
}
HINTS = {
    "unused_result": "Propagate with ? or bind the result and inspect .ok, .error and .value.",
    "propagation": "Use ? inside main or declare the enclosing function with -> Result.",
    "buffer_copy": "Borrow the collection or transfer ownership with move in its declaring block.",
    "use_after_move": "Use the new owner's name, or move the transfer after the last read.",
    "borrow_mode": "Match the mut markers at the call site and in the function signature.",
    "borrow_conflict": "Keep one exclusive borrow, or pass shared read-only borrows.",
    "buffer_escape": "Keep the buffer in the caller and pass it to the function with mut.",
    "type_mismatch": "Compare the inferred expression type with the declared parameter or result type.",
    "missing_return": "Check both arms of each conditional and the path after a loop with zero iterations.",
    "unknown_function": "Check spelling and imports. Use module.function(...) for imported functions.",
    "unknown_name": "Check the declaration, spelling and enclosing block.",
    "import_cycle": "Extract shared declarations into a separate module imported by both sides.",
}


class ToolError(Exception):
    """An expected tool failure that the caller can act on."""


class ProtocolError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def descriptor(name):
    fields = {"file": {"type": "string", "description": "Path to a .vel entry relative to the configured root."}}
    if name == "vela_symbol":
        fields["symbol"] = {"type": "string", "description": "Exact name from the map, such as main or math.add."}
    return {
        "name": name,
        "description": TOOLS[name],
        "inputSchema": {"type": "object", "properties": fields,
                        "required": list(fields), "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False,
                        "destructiveHint": False, "idempotentHint": True},
    }


def entry(root, value):
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".vel":
        raise ToolError("Use a relative .vel path inside the configured root.")
    try:
        resolved = (root / path).resolve(strict=True)
        allowed = resolved.relative_to(root)
        if resolved.suffix != ".vel" or not resolved.is_file():
            raise ToolError("Expected a regular .vel file.")
        if resolved.stat().st_size > MAX_BYTES:
            raise ToolError("Entry file exceeds 1 MiB.")
        return allowed
    except (OSError, RuntimeError, ValueError):
        raise ToolError("File missing or outside the configured root.") from None


def compiler_output(root, filename, mode):
    # Bound the pipe while reading. A large map must not fill the server's memory.
    data = bytearray()
    deadline = time.monotonic() + TIMEOUT
    with subprocess.Popen([COMPILER, mode, filename, "--json"], cwd=root,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise ToolError("Compiler timed out.")
                    chunk = os.read(child.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise ToolError("Compiler output exceeds 1 MiB. Select a smaller entry.")
            if child.wait(timeout=max(0, deadline - time.monotonic())) not in (0, 1):
                raise ToolError("Compiler exited unexpectedly.")
        finally:
            if child.poll() is None:
                child.kill()
    try:
        result = json.loads(data)
    except (ValueError, RecursionError):
        raise ToolError("Compiler returned an invalid response.") from None
    if not isinstance(result, dict) or type(result.get("ok")) is not bool:
        raise ToolError("Expected a compiler JSON result.")
    # Keep every tool path relative and suitable for the next request.
    for item in [result] + result.get("modules", []) + result.get("symbols", []):
        if "file" in item and Path(item["file"]).is_absolute():
            try:
                item["file"] = str(Path(item["file"]).relative_to(root))
            except ValueError:
                raise ToolError("Invalid source location.") from None
    return result


def lookup(index, target):
    symbols = {s["name"]: s for s in index["symbols"]}
    if target not in symbols:
        return {"ok": False, "code": "unknown_symbol", "message": "Use an exact name from vela_map.",
                "suggestions": get_close_matches(target, symbols)}
    # Follow both call edges and explicit type dependencies. The visited set also
    # handles recursion, mutual calls, and multiple paths to the same function.
    todo = deque([target])
    visited = {target}
    while todo:
        current = symbols[todo.popleft()]
        for dependent in current["callers"] + current["used_by"]:
            if dependent not in visited:
                visited.add(dependent)
                todo.append(dependent)
    return {"ok": True, "symbol": symbols[target], "impact": sorted(visited - {target})}


def call_tool(root, params):
    name = params.get("name")
    if not isinstance(name, str) or name not in TOOLS:
        raise ProtocolError(-32602, "Unknown Vela tool.")
    args = params.get("arguments", {})
    schema = descriptor(name)["inputSchema"]
    if (not isinstance(args, dict) or set(args) != set(schema["required"])
            or any(not isinstance(v, str) or not v or len(v) > 4096 for v in args.values())):
        raise ProtocolError(-32602, "Expected string arguments: " + ", ".join(schema["required"]))
    try:
        filename = entry(root, args["file"])
        result = compiler_output(root, filename, "check" if name == "vela_check" else "map")
        if not result["ok"]:
            if result.get("code") in HINTS:
                result["hint"] = HINTS[result["code"]]
        elif name == "vela_symbol":
            result = lookup(result, args["symbol"])
        return result
    except ToolError as exc:
        return {"ok": False, "code": "tool_error", "message": str(exc)}
    except (OSError, subprocess.SubprocessError):
        return {"ok": False, "code": "compiler_error", "message": "Unable to query the local compiler."}


class Session:
    def __init__(self, root):
        self.root = root
        self.version = None
        self.ready = False

    def request(self, method, params):
        if method == "ping":
            return {}
        if method == "initialize":
            if self.version is not None:
                raise ProtocolError(-32600, "Session already initialized.")
            version = params.get("protocolVersion")
            if not isinstance(version, str):
                raise ProtocolError(-32602, "Expected protocolVersion.")
            self.version = version if version in PROTOCOLS else PROTOCOLS[0]
            return {"protocolVersion": self.version, "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "vela", "version": "0.6.0-dev"},
                    "instructions": "Use relative .vel paths. Check the entry, map it, then inspect qualified symbols."}
        if not self.ready:
            raise ProtocolError(-32002, "Initialize this session before using tools.")
        if method == "tools/list":
            return {"tools": [descriptor(name) for name in TOOLS]}
        if method == "tools/call":
            value = call_tool(self.root, params)
            result = {"content": [{"type": "text", "text": json.dumps(value, separators=(",", ":"))}],
                      "isError": not value["ok"]}
            if self.version != "2025-03-26":
                result["structuredContent"] = value
            return result
        raise ProtocolError(-32601, "Method not found.")

    def handle(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            raise ProtocolError(-32600, "Expected a JSON-RPC request.")
        if "id" not in msg:
            if msg["method"] == "notifications/initialized" and self.version:
                self.ready = True
            return None
        if type(msg["id"]) not in (int, str):
            raise ProtocolError(-32600, "Invalid request ID.")
        params = msg.get("params", {})
        if not isinstance(params, dict):
            raise ProtocolError(-32602, "Expected named parameters.")
        return self.request(msg["method"], params)


def serve(root):
    session = Session(root)
    stream = sys.stdin.buffer
    while True:
        line = stream.readline(MAX_LINE + 1)
        if not line:
            return
        response = {"jsonrpc": "2.0", "id": None}
        try:
            if len(line) > MAX_LINE:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(MAX_LINE)
                raise ProtocolError(-32600, "Request exceeds 64 KiB.")
            msg = json.loads(line.decode("utf-8"))
            if isinstance(msg, dict) and type(msg.get("id")) in (str, int):
                response["id"] = msg["id"]
            result = session.handle(msg)
            if result is None:
                continue
            response["result"] = result
        except ProtocolError as exc:
            response["error"] = {"code": exc.code, "message": str(exc)}
        except (ValueError, RecursionError):
            response["error"] = {"code": -32700, "message": "Parse error."}
        print(json.dumps(response, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Directory containing allowed Vela projects")
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error("--root must be a directory")
    try:
        serve(args.root.resolve())
    except BrokenPipeError:
        pass
