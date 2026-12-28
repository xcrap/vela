"""One class per agent command. A new agent needs a command, an environment
and a parser that fills in a Usage."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


class AdapterError(Exception):
    pass


class Usage:
    """What an agent used, in terms that every adapter can report."""

    def __init__(self):
        self.model = None
        self.messages = []        # One per model turn: {"t", "input", ..., "output"}.
        self.tools = {}           # Tool name to number of calls.
        self.totals = None        # Final token counts, if the agent reports them.
        self.cost_usd = self.cost_basis = None
        self.stopped = None       # None means the agent never reported an end.
        self.error = None

    def tokens(self):
        keys = ("input", "cache_write", "cache_read", "output")
        summed = {k: sum(m[k] for m in self.messages) for k in keys}
        return self.totals or summed

    def until(self, t):
        """Turns and tokens of every model turn that began before time t."""
        seen = [m for m in self.messages if m["t"] <= t]
        return {"turns": len(seen), "output_tokens": sum(m["output"] for m in seen),
                "input_tokens": sum(m["input"] + m["cache_write"] + m["cache_read"] for m in seen)}


class Adapter:
    name = ""
    hosts = ()          # HTTPS hosts the agent may reach.
    ports = ()          # Extra local ports, for a stub.
    secrets = ()        # Strings to remove from saved transcripts.

    def version(self):
        raise NotImplementedError

    def command(self, home, mcp=None):
        """The argument list. The prompt arrives on standard input. `mcp` maps
        the names of tool servers to their command and arguments."""
        raise NotImplementedError

    def env(self, home):
        return {}

    def readable(self):
        return []

    def feed(self, usage, event, t):
        """Read one JSON line of output that arrived at time t."""
        raise NotImplementedError

    def keep(self, event):
        """Whether the transcript needs this line."""
        return True


def tokens(usage):
    return {"input": usage.get("input_tokens", 0),
            "cache_write": usage.get("cache_creation_input_tokens", 0),
            "cache_read": usage.get("cache_read_input_tokens", 0),
            "output": usage.get("output_tokens", 0)}


class Claude(Adapter):
    """Claude Code in print mode, without the user's settings, memory or tools."""

    name = "claude"
    hosts = ("api.anthropic.com",)
    TOOLS = "Bash,Read,Edit,Write,Glob,Grep"
    AUTH = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")

    def __init__(self, options):
        found = shutil.which(options.agent_command or "claude")
        if not found:
            raise AdapterError("the claude command is not on the PATH")
        self.binary, self.options = Path(found).resolve(), options
        self.auth = {k: os.environ[k] for k in self.AUTH if os.environ.get(k)}
        self.secrets = tuple(self.auth.values())

    def ready(self):
        if not self.options.model:
            raise AdapterError("name a model with --model, so that results can be compared")
        if not self.auth:
            raise AdapterError(
                "set CLAUDE_CODE_OAUTH_TOKEN (create one with `claude setup-token`) or ANTHROPIC_API_KEY.\n"
                "Agents run with an empty configuration folder and cannot use your normal login.")

    def version(self):
        return subprocess.run([str(self.binary), "--version"], stdout=subprocess.PIPE,
                              check=True).stdout.decode().strip()

    def readable(self):
        return [self.binary]

    def command(self, home, mcp=None):
        o, allowed = self.options, self.TOOLS
        if mcp:
            allowed += "".join(f",mcp__{name}" for name in mcp)
        command = [str(self.binary), "-p", "--output-format", "stream-json", "--verbose",
                   "--include-partial-messages", "--model", o.model, "--setting-sources", "",
                   "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
                   "--tools", self.TOOLS, "--allowedTools", allowed,
                   "--permission-mode", "dontAsk", "--max-turns", str(o.max_turns)]
        if mcp:
            command += ["--mcp-config", json.dumps({"mcpServers": mcp})]
        if o.effort:
            command += ["--effort", o.effort]
        if o.max_budget_usd:
            command += ["--max-budget-usd", str(o.max_budget_usd)]
        return command

    def env(self, home):
        config = Path(home) / "claude"
        config.mkdir(parents=True, exist_ok=True)
        return dict(self.auth, CLAUDE_CONFIG_DIR=str(config),
                    CLAUDE_CODE_TMPDIR=str(Path(home) / "tmp"), DISABLE_AUTOUPDATER="1",
                    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
                    # Keeps the token out of the shell, and so out of the conversation.
                    CLAUDE_CODE_SUBPROCESS_ENV_SCRUB="1",
                    # A command that hangs ends at its own limit. In the background
                    # it would hold up the whole run.
                    CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1")

    ENDS = {"success": "completed", "error_max_turns": "turn_limit",
            "error_max_budget_usd": "budget_limit"}

    def feed(self, usage, event, t):
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            usage.model = event.get("model")
        elif kind == "stream_event":
            inner = event.get("event", {})
            if inner.get("type") == "message_start":
                usage.messages.append(dict(tokens(inner["message"].get("usage", {})), t=t))
            elif inner.get("type") == "message_delta" and usage.messages:
                # The start of a message carries a placeholder for its output.
                usage.messages[-1]["output"] = inner.get("usage", {}).get("output_tokens", 0)
        elif kind == "assistant":
            for block in event["message"].get("content", []):
                if block.get("type") == "tool_use":
                    usage.tools[block["name"]] = usage.tools.get(block["name"], 0) + 1
        elif kind == "result":
            usage.stopped = self.ENDS.get(event.get("subtype"), "agent_error")
            if event.get("is_error") and usage.stopped == "completed":
                usage.stopped = "agent_error"
            if usage.stopped == "agent_error":
                usage.error = str(event.get("result") or event.get("errors") or event.get("subtype"))[:500]
            if event.get("usage"):
                usage.totals = tokens(event["usage"])
            usage.cost_usd = event.get("total_cost_usd")
            models = event.get("modelUsage") or {}
            usage.cost_basis = {m.get("costBasis") for m in models.values()} == {"list"} and "list" or "unknown"

    def keep(self, event):
        # Pieces of a message could hold a secret in two halves. The complete
        # message follows in an event of its own.
        return not (isinstance(event, dict) and event.get("type") == "stream_event"
                    and event.get("event", {}).get("type") not in ("message_start", "message_delta"))


class Fake(Claude):
    """Submits prepared files instead of calling a model. Used by the self-test."""

    name = "fake"
    hosts = ()

    def __init__(self, options, script):
        self.options, self.script, self.secrets, self.auth = options, script, ("fake-secret",), {}
        self.program = Path(__file__).with_name("fake_agent.py")

    def ready(self):
        pass

    def version(self):
        return "fake agent"

    def readable(self):
        return []

    def command(self, home, mcp=None):
        # The sandbox hides the repository, so the program and its script are copied.
        shutil.copy(self.program, Path(home) / "agent.py")
        (Path(home) / "script.json").write_text(json.dumps(self.script))
        python = "/usr/bin/python3" if sys.platform == "darwin" else sys.executable
        return [python, "-E", "-S", str(Path(home) / "agent.py"), str(Path(home) / "script.json")]

    def env(self, home):
        return {"FAKE_TOKEN": "fake-secret"}


AGENTS = {"claude": Claude}
