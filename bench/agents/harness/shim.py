"""Stands in for a compiler command. Announces the call to the harness, runs the
real tool and reports how it ended.

The harness keeps the log, so an agent cannot edit it, and it knows about the
call before the tool starts. A program that hangs or is killed still counts.
This file is copied next to the agent's commands and imports nothing else.
"""
import json
import socket
import subprocess
import sys


def main():
    tool, real, port = sys.argv[1:4]
    args = sys.argv[4:]
    with socket.create_connection(("127.0.0.1", int(port))) as link, link.makefile("rw") as talk:
        def say(message):
            talk.write(json.dumps(message) + "\n")
            talk.flush()

        say({"tool": tool, "args": args})
        answer = json.loads(talk.readline())
        if answer.get("refuse"):
            print(answer["refuse"], file=sys.stderr)
            return 1
        try:
            status = subprocess.call([real, *args])
        except KeyboardInterrupt:
            status = 130
        say({"exit": status})
        talk.readline()  # The harness closes the link once it has the status.
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main())
