#!/usr/bin/env python3
"""Read-only local MCP server. Only check, brief, map, explain and primer reach the compiler."""
import argparse
import json
import os
from pathlib import Path
import re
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
# Clients cut off long results, often near 25,000 tokens. Ask the compiler for
# whole declarations up to this many bytes.
PAGE = 60_000
# Characters that move a cursor, reorder a line or stay invisible. Text from a
# source file can contain any of them. Line breaks and tabs are harmless here.
UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\xad\u061c\u180e\u200b\u200e\u200f"
                    "\u2028-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb\U000e0000-\U000e0fff]")
LONGEST = 4000

TOOLS = {
    "vela_brief": "Start here before editing a .vel file. Returns its declarations with their callers, and the signatures it can use from its imports. Name a module for all its public signatures, or a symbol for one declaration and what it uses.",
    "vela_primer": "One page on writing Vela. Read it once before writing Vela for the first time: syntax and ownership differ from Rust, Go and Python.",
    "vela_check": "Type-check a .vel entry and its imports. Returns every independent error in "
                  "diagnostics, some with an exact fix: remove that many characters at line and column, then insert.",
    "vela_map": "Inspect imports, declarations, signatures, calls and callers of a checked Vela project. A large program lists the modules it left out. Name one of them to read its declarations, and pass next as offset for more.",
    "vela_symbol": "Return one declaration and all callers and type users potentially affected by changing it.",
    "vela_explain": "Show optimizations the compiler could not apply, each with its reason and a source change that allows it. This is static information, not a profile. Use it on a loop known to be slow, then measure.",
}
INSTRUCTIONS = (
    "Use relative .vel paths. Call vela_brief on a file before you edit it: it is the smallest context "
    "for a correct change. Read vela_primer once if Vela is new to you. Call vela_check after each edit. "
    "Use vela_symbol before changing a signature, and vela_map for the whole program."
)


class ToolError(Exception):
    """An expected tool failure that the caller can act on."""


class ProtocolError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


FILE = {"type": "string", "description": "Path to a .vel entry relative to the configured root."}
# Every tool takes the required arguments first, then the optional ones.
ARGUMENTS = {
    "vela_check": ({"file": FILE}, {}),
    "vela_map": ({"file": FILE}, {
        "module": {"type": "string", "description": "Only this module, such as http or main."},
        "offset": {"type": "integer", "minimum": 0, "description": "Skip this many declarations of the module."},
    }),
    "vela_symbol": ({"file": FILE, "symbol": {
        "type": "string", "description": "Exact name from the map, such as main or math.add."}}, {}),
    "vela_brief": ({"file": {"type": "string", "description": "Path to the .vel file to edit, relative to the configured root."}}, {
        "symbol": {"type": "string", "description": "Only this declaration and what it uses, such as main or http.send."},
        "module": {"type": "string", "description": "All public signatures of this imported module, such as http."},
        "entry": {"type": "string", "description": "Program that imports the file, to limit callers to it. Needed for a package with its own imports."},
    }),
    "vela_primer": ({}, {}),
    "vela_explain": ({"file": FILE}, {}),
}


def descriptor(name):
    required, optional = ARGUMENTS[name]
    return {
        "name": name,
        "description": TOOLS[name],
        "inputSchema": {"type": "object", "properties": {**required, **optional},
                        "required": list(required), "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False,
                        "destructiveHint": False, "idempotentHint": True},
    }


def valid(name, args):
    required, optional = ARGUMENTS[name]
    fields = {**required, **optional}
    if not isinstance(args, dict) or not set(required) <= set(args) <= set(fields):
        return False
    for key, value in args.items():
        if fields[key]["type"] == "integer":
            if type(value) is not int or not 0 <= value < 1 << 53:
                return False
        elif not isinstance(value, str) or not value or len(value) > 4096 or not printable(value):
            return False
    return True


def printable(value):
    # Process arguments cannot hold a NUL or half of a surrogate pair.
    return not UNSAFE.search(value) and not any("\ud800" <= c <= "\udfff" for c in value)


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


def operand(root, value):
    # A name such as --draft.vel would read as an option.
    name = str(entry(root, value))
    return "./" + name if name.startswith("-") else name


def compiler_text(root, *args):
    """Run one query. Return its exit status and standard output."""
    # Bound the pipe while reading. A large map must not fill the server's memory.
    data = bytearray()
    deadline = time.monotonic() + TIMEOUT
    with subprocess.Popen([COMPILER, *map(str, args)], cwd=root,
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
            status = child.wait(timeout=max(0, deadline - time.monotonic()))
            if status not in (0, 1):
                raise ToolError("Compiler exited unexpectedly.")
        finally:
            if child.poll() is None:
                child.kill()
    return status, data


def compiler_output(root, *args):
    _, data = compiler_text(root, *args, "--json")
    try:
        result = json.loads(data)
    except (ValueError, RecursionError):
        raise ToolError("Compiler returned an invalid response.") from None
    if not isinstance(result, dict) or type(result.get("ok")) is not bool:
        raise ToolError("Expected a compiler JSON result.")
    return tidy(root, result)


def clean(text):
    """Text that may come from a source file, safe to display and bounded."""
    text = UNSAFE.sub("\ufffd", text)
    return text if len(text) <= LONGEST else f"{text[:LONGEST]}... ({len(text)} characters)"


def relative(root, name):
    # Keep every tool path relative and suitable for the next request.
    path = Path(name)
    try:
        return str(path.relative_to(root) if path.is_absolute() else path)
    except ValueError:
        raise ToolError("Invalid source location.") from None


def tidy(root, value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [tidy(root, item) for item in value]
    if not isinstance(value, dict):
        return value
    fix = value.get("fix")
    if isinstance(fix, dict) and any(isinstance(v, str) and clean(v) != v for v in fix.values()):
        # An altered edit would be wrong, so leave the error without one.
        value = {key: item for key, item in value.items() if key != "fix"}
    return {key: clean(relative(root, item)) if key == "file" and isinstance(item, str) else tidy(root, item)
            for key, item in value.items()}


def query(root, name, args):
    """Return a result object, or plain text for the tools that produce pages."""
    if name == "vela_primer":
        status, data = compiler_text(root, "primer")
        if status:
            raise ToolError("This compiler has no primer.")
        return data.decode("utf-8")
    filename = operand(root, args["file"])
    if name in ("vela_check", "vela_explain"):
        return compiler_output(root, name.removeprefix("vela_"), filename)
    if name == "vela_symbol":
        return compiler_output(root, "map", filename, "--symbol", args["symbol"], "--limit", PAGE)
    if name == "vela_map":
        options = ["--limit", PAGE]
        if "module" in args:
            options += ["--module", args["module"], "--offset", args.get("offset", 0)]
        elif "offset" in args:
            raise ToolError("Name a module to use offset.")
        return compiler_output(root, "map", filename, *options)
    options = []
    if "symbol" in args and "module" in args:
        raise ToolError("Use either symbol or module.")
    for key in ("symbol", "module"):
        if key in args:
            options += ["--" + key, args[key]]
    if "entry" in args:
        options += ["--entry", operand(root, args["entry"])]
    status, data = compiler_text(root, "brief", filename, *options)
    if status:
        # Failures are easier to act on as an object with a code.
        return compiler_output(root, "brief", filename, *options)
    return data.decode("utf-8")


def call_tool(root, params):
    name = params.get("name")
    if not isinstance(name, str) or name not in TOOLS:
        raise ProtocolError(-32602, "Unknown Vela tool.")
    args = params.get("arguments", {})
    if not valid(name, args):
        required, optional = ARGUMENTS[name]
        expected = [*required, *(key + " (optional)" for key in optional)]
        raise ProtocolError(-32602, "Expected arguments: " + (", ".join(expected) or "none") +
                            ". Text takes 1 to 4,096 characters, without control characters.")
    try:
        return query(root, name, args)
    except ToolError as exc:
        return {"ok": False, "code": "tool_error", "message": str(exc)}
    except (OSError, subprocess.SubprocessError):
        return {"ok": False, "code": "compiler_error", "message": "Unable to query the local compiler."}


def compiler_version(root):
    try:
        words = compiler_text(root, "--version")[1].decode("utf-8").split()
        return words[1] if len(words) > 1 and words[0] == "vela" else "unknown"
    except (ToolError, OSError, subprocess.SubprocessError, ValueError):
        return "unknown"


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
                    "serverInfo": {"name": "vela", "version": compiler_version(self.root)},
                    "instructions": INSTRUCTIONS}
        if not self.ready:
            raise ProtocolError(-32002, "Initialize this session before using tools.")
        if method == "tools/list":
            return {"tools": [descriptor(name) for name in TOOLS]}
        if method == "tools/call":
            value = call_tool(self.root, params)
            if isinstance(value, str):
                return {"content": [{"type": "text", "text": value}], "isError": False}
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
