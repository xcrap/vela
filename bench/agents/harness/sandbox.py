"""Keep an agent inside its workspace, and away from this repository.

The macOS sandbox hides the home folder and shared temporary folders, so an
agent cannot read the hidden tests, the reference solutions, earlier runs or
old transcripts. Its network goes through a local proxy that only knows the
model provider, so it cannot fetch the published repository either.
"""
import ctypes
import os
from pathlib import Path
import select
import signal
import socket
import socketserver
import sys
import threading
import time
import uuid

HOME = Path.home().resolve()
HIDDEN = (HOME, Path("/private/tmp"), Path("/private/var/tmp"), Path("/private/var/folders"),
          Path("/Volumes"))
# Written by the system toolchain on first use. It holds SDK paths only.
XCRUN = r'(regex #"^/private/var/folders/[^/]+/[^/]+/[TC]/xcrun_db")'
# Services that would act outside the sandbox on the agent's behalf, or show it
# something of the user: opening apps, scripting them, the clipboard, Spotlight,
# other processes and other terminals.
OUTSIDE = r"""(deny signal)
(allow signal (target same-sandbox))
(deny process-info* (target others))
(deny sysctl-read (sysctl-name-prefix "kern.procargs"))
(deny mach-lookup (global-name-prefix "com.apple.coreservices") (global-name-prefix "com.apple.lsd")
  (global-name-prefix "com.apple.pasteboard") (global-name "com.apple.pboard")
  (global-name-prefix "com.apple.metadata"))
(deny appleevent-send)
(deny file-read-data file-write* (regex #"^/dev/(tty|pty)[a-z0-9]+$"))"""
# A name that no sandbox of ours denies.
CONTROL = "vela.agents.control"


def available():
    return sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK)


def quote(path):
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def profile(read, write, ports=(), hide=(), never=(), marker=None):
    """A profile allowing reads of `read`, writes to `write` and some local
    ports. `hide` can be opened again by `read`, `never` cannot."""
    def rule(verb, action, paths):
        return [f"({verb} {action} (subpath {quote(p)}) (literal {quote(p)}))" for p in paths]
    lines = ["(version 1)", "(allow default)"]
    # Metadata stays visible so that resolving an allowed path still works. Both
    # rules name file-read-data: a rule for file-read* would rank below it.
    lines += rule("deny", "file-read-data", [*HIDDEN, *hide])
    lines += ["(deny file-write*)", '(allow file-write* (subpath "/dev"))']
    lines += rule("allow", "file-read-data", [*read, *write])
    # Blood opens each parent of its cache in turn. This shows folder names only.
    above = sorted({str(a) for p in write for a in Path(p).parents})
    lines += [f"(allow file-read-data (literal {quote(a)}))" for a in above]
    lines += rule("allow", "file-write*", write)
    lines += [f"(allow file-read-data file-write* {XCRUN})", "(deny network*)"]
    lines += [f'(allow network-outbound (remote ip "localhost:{port}"))' for port in ports]
    lines += [OUTSIDE, *rule("deny", "file-read-data", never)]
    if marker:
        lines.append(f'(deny mach-lookup (global-name "{marker}"))')
    return "\n".join(lines) + "\n"


class Fence:
    """One sandbox, or none on a system without it.

    The profile denies a service name that exists nowhere else. The system can
    tell which processes are denied that name, so every process of this sandbox
    can be found, even if it left its process group, parent and folder.
    """

    def __init__(self, path=None, **rules):
        self.path = path
        self.marker = f"vela.agents.{uuid.uuid4().hex}" if path else None
        if path:
            Path(path).write_text(profile(marker=self.marker, **rules))

    def wrap(self, command, file_limit):
        """The command inside the sandbox, with a limit on the size of each file."""
        limited = ["/bin/sh", "-c", 'ulimit -f "$1"; shift; exec "$@"', "sh", str(file_limit // 512)]
        return limited + (["/usr/bin/sandbox-exec", "-f", str(self.path)] if self.path else []) + list(command)

    def members(self):
        """The processes inside this sandbox. Other sandboxes deny most names, so
        a process only counts if it may look up the control name."""
        if not self.marker:
            return []
        return [p for p in processes() if denied(p, self.marker) and not denied(p, CONTROL)]

    def clear(self, patience=10):
        """Kill everything inside. A process may fork meanwhile, so look again."""
        end = time.monotonic() + patience
        while self.kill(self.members()):
            if time.monotonic() > end:
                raise RuntimeError("some processes of this run cannot be stopped")
            time.sleep(0.02)

    def trim(self, memory):
        """Kill each process inside that uses more memory than allowed."""
        return self.kill(p for p in self.members() if footprint(p) > memory)

    @staticmethod
    def kill(pids):
        count = 0
        for count, pid in enumerate(pids, 1):
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        return count


SYSTEM = ctypes.CDLL(None)


def processes():
    """All process numbers."""
    room = (ctypes.c_int * 32768)()
    return room[:max(0, SYSTEM.proc_listallpids(room, ctypes.sizeof(room)))]


def denied(pid, name):
    """Whether the sandbox of a process denies it a service name."""
    check = SYSTEM.sandbox_check
    check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    # 2 is a global service name. The high bit keeps the question out of the log.
    return check(pid, b"mach-lookup", 2 | 0x40000000, ctypes.c_char_p(name.encode())) == 1


def footprint(pid):
    """The memory of a process in bytes, or 0 if that is unknown."""
    if sys.platform != "darwin":
        return 0
    usage = (ctypes.c_uint64 * 64)()  # Two words of identifier, then the counters.
    failed = SYSTEM.proc_pid_rusage(pid, 0, ctypes.byref(usage))
    return 0 if failed else usage[9]


class Proxy:
    """A CONNECT proxy for an explicit list of hosts. It records refusals."""

    def __init__(self, hosts):
        self.hosts, self.refused = set(hosts), []
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            timeout = 600

            def handle(self):
                words = self.rfile.readline(8192).decode("latin-1").split()
                while self.rfile.readline(8192) not in (b"\r\n", b"\n", b""):
                    pass
                target = words[1] if len(words) > 1 else ""
                host, _, port = target.rpartition(":")
                if not words or words[0] != "CONNECT" or host not in outer.hosts or port != "443":
                    outer.refused.append(host or target[:200])
                    self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                    return
                try:
                    upstream = socket.create_connection((host, 443), 30)
                except OSError:
                    self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
                    return
                with upstream:
                    self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    relay(self.connection, upstream)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

            def handle_error(self, request, client_address):
                pass  # A client that disconnects early is not a harness error.

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def relay(a, b):
    peers = {a: b, b: a}
    while True:
        ready, _, _ = select.select(list(peers), [], [], 600)
        if not ready:
            return
        for side in ready:
            data = side.recv(65536)
            if not data:
                return
            peers[side].sendall(data)
