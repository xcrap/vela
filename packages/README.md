# Workspace packages

The compiler and reusable components share one Git history. Public names in Vela code stay short and independent of the working project name. Run commands from the repository root.

| Package | Interface | Focused check |
| --- | --- | --- |
| [Compiler](vela/) | `./vela` | `python3 packages/vela/tests/language.py` |
| [HTTP](vela-http/) | `import http` | [Loopback suites](vela-http/README.md#verification) |
| [JSON](vela-json/) | `import json` | `python3 packages/vela-json/tests/json_api.py` |
| [SQLite](vela-sqlite/) | `import sqlite` | `python3 packages/vela-sqlite/tests/sqlite_api.py` |
| [UI](vela-ui/) | `import ui` | `python3 packages/vela-ui/tests/ui.py` |
| [Web framework](vela-web/) | `./vela web` | `python3 packages/vela-web/test.py` |

Keep runnable projects in [apps](../apps/README.md). The web framework owns its starter project. Packages do not depend on apps at runtime. The UI integration tests render the dashboard as a consumer.

The compiler currently embeds four libraries. JSON and UI are Vela sources. HTTP implements records, headers, forms, content negotiation, file responses and events in Vela. Its client and [concurrent server](vela-http/CONCURRENT.md) share Vela implementations of TLS, HTTP/2 and QUIC. The regular API also supports freestanding Linux ARM64. SQLite uses a native adapter compiled against the shared runtime. Package boundaries here organize source and tests. Building and releasing them independently would require a package loader and versioned interfaces. The root launcher tracks source changes and runs the full suite with `./vela test`.
