# Workspace packages

The compiler and JSON live here. HTTP, Web, UI and SQLite each have their own repository, pinned by the [workspace](../docs/workspace.md). Public names in Vela code stay short and independent of the working project name. Run commands from the repository root.

| Package | Interface | Focused check |
| --- | --- | --- |
| [Compiler](vela/) | `./vela` | `python3 packages/vela/tests/language.py` |
| [HTTP](https://github.com/xcrap/vela-http) | `import http` | [Loopback suites](https://github.com/xcrap/vela-http/blob/main/README.md#verification) |
| [JSON](vela-json/) | `import json` | `python3 packages/vela-json/tests/json_api.py` |
| [SQLite](https://github.com/xcrap/vela-sqlite) | `import sqlite` | `python3 packages/vela-sqlite/tests/sqlite_api.py` |
| [UI](https://github.com/xcrap/vela-ui) | `import ui` for HTML, [application controls](https://github.com/xcrap/vela-ui/blob/main/docs/desktop.md) for AppKit, local browsers and Qt | `python3 -B packages/vela-ui/tests/ui.py` and `python3 -B packages/vela-ui/tests/desktop.py` |
| [Web framework](https://github.com/xcrap/vela-web) | `./vela web` | `python3 packages/vela-web/test.py` |

Keep runnable projects in [apps](../apps/README.md). The web framework owns its starter project. Packages do not depend on apps at runtime. The UI integration tests render the dashboard as a consumer.

The compiler currently embeds four libraries. JSON and the HTML UI module are Vela sources. The desktop modules and AppKit adapter ship separately in the UI checkout. HTTP implements records, headers, forms, content negotiation, file responses and events in Vela. Its client and [concurrent server](https://github.com/xcrap/vela-http/blob/main/CONCURRENT.md) share Vela implementations of TLS, HTTP/2 and QUIC. The regular API also supports freestanding Linux ARM64. SQLite uses a native adapter compiled against the shared runtime. The workspace pins the exact sources used by the compiler and tests. After pulling changes, run `git submodule update --init --recursive`. The root launcher tracks source changes and runs the full suite with `./vela test`.
