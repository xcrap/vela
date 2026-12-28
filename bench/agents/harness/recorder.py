"""Record every compiler call of an agent, from outside its sandbox.

The first call that sees changed sources is the agent's first attempt, so each
compile keeps the sources as they were at that moment.
"""
import json
import socketserver
import threading
import time

from .files import digest, redact, sources

# One rule for every language: a command that checks the types of the program is
# a try, whatever else it prints. Otherwise an agent could collect compiler
# errors for free. All other verbs are lookups. The self-test compares both
# lists with the help of each tool and with what the tools really report.
TRIES = {
    "vela": {"run", "build", "check", "asm", "fix", "brief", "map", "explain", "agent"},
    "cargo": {"run", "r", "build", "b", "check", "c", "test", "t", "bench", "doc", "d", "clippy", "fix", "rustc",
              "rustdoc", "package", "publish", "install", "miri"},
    "blood": {"run", "build", "check", "test", "lint", "map", "show", "profile", "bench", "load", "rewrite", "lsp"},
}
LOOKUPS = {
    "vela": {"primer", "tokens", "web", "test", "bench", "verify", "bootstrap"},
    "cargo": {"add", "clean", "config", "fetch", "fmt", "generate-lockfile", "git-checkout", "help", "info", "init",
              "locate-project", "login", "logout", "metadata", "new", "owner", "pkgid", "read-manifest", "remove",
              "report", "rm", "search", "tree", "uninstall", "update", "vendor", "verify-project", "version", "yank"},
    "blood": {"new", "pkg", "toolchain", "cache", "update", "daemon", "guide"},
}
# Verbs that print a language guide. A run without a guide refuses them.
GUIDES = {"vela": {"primer"}, "blood": {"guide"}}
NO_GUIDE = "This run has no language guide."
HELP = {"--help", "-h", "--version", "-V"}


def verb(tool, args):
    """The first known verb and its position. Options may come before it."""
    known = TRIES.get(tool, set()) | LOOKUPS.get(tool, set())
    return next(((a, i) for i, a in enumerate(args) if a in known), (None, 0))


def is_try(tool, args):
    if tool == "rustc":
        return bool(args) and not any(a in HELP or a.startswith(("--explain", "--print")) for a in args)
    name, at = verb(tool, args)
    return name in TRIES.get(tool, ()) and not HELP.intersection(args[:at + 2])


class Recorder:
    """Listens on a local port. Each compiler command keeps one connection open
    while it runs."""

    def __init__(self, project, lang, secrets=(), guide=True):
        self.project, self.lang, self.secrets, self.guide = project, lang, secrets, guide
        self.calls, self.versions, self.lock = [], {}, threading.Lock()
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                call = outer.begin(json.loads(self.rfile.readline()))
                self.wfile.write(json.dumps({"refuse": call.get("refused")}).encode() + b"\n")
                ending = self.rfile.readline()
                if ending:
                    call["exit"] = json.loads(ending)["exit"]
                call["seconds"] = round(time.time() - call["t"], 4)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass  # The command was killed. Its call is recorded already.

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def begin(self, request):
        tool, args = str(request["tool"]), [str(a) for a in request["args"]]
        # An exit status of None means that the command never ended by itself.
        call = {"t": time.time(), "tool": tool, "args": [a[:500] for a in redact(args[:20], self.secrets)],
                "compile": is_try(tool, args), "exit": None}
        if not self.guide and verb(tool, args)[0] in GUIDES.get(tool, ()):
            call["refused"] = NO_GUIDE
        if call["compile"]:
            files = redact(sources(self.project, self.lang), self.secrets)
            call["snapshot"] = digest(files)
            self.versions.setdefault(call["snapshot"], files)
        with self.lock:
            self.calls.append(call)
        return call

    def close(self):
        self.server.shutdown()
        self.server.server_close()
