"""Render one static documentation header and guide list at any docs depth."""

from functools import lru_cache
from html import escape
from pathlib import Path
import posixpath
import re


# Directory, section name, navigation groups. Keep the order readers follow.
SECTIONS = (
    ("", "Language", (
        ("Essentials", (
            ("index", "Get started"),
            ("language", "Language guide"),
            ("projects", "Projects and packages"),
        )),
        ("Language", (
            ("bytes", "Owned buffers"),
            ("vectors", "Vectors"),
            ("typed-results", "Typed results"),
            ("callbacks", "Callbacks"),
            ("providers", "Dependency injection"),
        )),
        ("Runtime", (
            ("files", "Files and compression"),
            ("network", "Networking"),
            ("async", "Async I/O"),
            ("jobs", "Background jobs"),
            ("taskgroup", "Task groups"),
            ("native", "Native adapters"),
            ("gpu", "GPU loops"),
            ("linux", "Linux"),
        )),
        ("Project", (
            ("tooling", "Compiler tools"),
            ("incremental", "Incremental checks"),
            ("modelcheck", "Model checking"),
            ("bootstrap", "Bootstrap"),
            ("roadmap", "Roadmap"),
            ("measurements", "Benchmark data"),
        )),
    )),
    ("http", "HTTP", (
        ("Essentials", (("index", "Get started"),)),
        ("Client", (
            ("client", "HTTP client"),
            ("transfers", "Forms and files"),
        )),
        ("Server", (
            ("server", "Direct HTTP/1 server"),
            ("concurrent", "Concurrent servers"),
            ("content", "Content and logs"),
        )),
        ("Connections", (("websockets", "WebSockets"),)),
    )),
    ("web", "Web", (
        ("Essentials", (
            ("index", "Get started"),
            ("linux", "Linux ARM64"),
            ("portable", "Portable Web"),
            ("commands", "Web CLI"),
        )),
        ("Application", (
            ("development", "Application setup"),
            ("tooling", "Resources and clients"),
            ("providers", "Providers and services"),
            ("registry", "Install a package"),
            ("http", "HTTP and views"),
            ("cors", "Cross-origin requests"),
            ("database", "Models and databases"),
            ("auth", "Accounts and sessions"),
            ("teams", "Teams starter"),
            ("frontend", "Inertia and SSR"),
        )),
        ("Services", (
            ("services", "Jobs and workflows"),
            ("cloud", "Cloud storage"),
            ("utilities", "Dates and strings"),
        )),
        ("Operations", (
            ("testing", "Testing and CI"),
            ("logging", "Logging"),
            ("deployment", "Deployment"),
            ("snapshots", "SQLite recovery"),
            ("coverage", "Platform support"),
        )),
    )),
    ("ui", "UI", (
        ("Essentials", (
            ("index", "Get started"),
            ("components", "Controls and layout"),
            ("admin", "Vela Admin"),
        )),
        ("Delivery", (
            ("platforms", "Platforms and packaging"),
            ("testing", "Replay and accessibility"),
        )),
    )),
)


@lru_cache(maxsize=1)
def _wordmark():
    """Use the Vela home page's actual inline logo."""
    source = (Path(__file__).resolve().parents[1] / "site/index.html").read_text(encoding="utf-8")
    match = re.search(r'<a [^>]*aria-label="Vela home"[^>]*>\s*(<svg\b.*?</svg>)', source, re.S)
    if not match:
        raise ValueError("Missing Vela home wordmark")
    return match[1]


def render(path):
    """Return header and sidebar HTML for a path relative to site/docs/."""
    path = str(path)
    current = posixpath.dirname(path)
    home = posixpath.relpath(".", current) + "/"
    root = posixpath.relpath("..", current) + "/"
    tabs = []
    rail = ['<nav class="rail" id="docs-guides" aria-label="Documentation">']
    found = False
    for folder, title, groups in SECTIONS:
        active = folder == current
        url = posixpath.relpath(folder or ".", current) + "/"
        section = ' aria-current="location"' if active else ""
        tabs.append(f'<a href="{url}"{section}>{title}</a>')
        rail.append(f'<details{" open" if active else ""}><summary>{title}</summary>')
        for group, guides in groups:
            rail.append(f'<p>{escape(group)}</p>')
            for slug, label in guides:
                filename = posixpath.join(folder, slug + ".html")
                href = url if slug == "index" else posixpath.relpath(filename, current)
                selected = filename == path
                found |= selected
                page = ' aria-current="page"' if selected else ""
                rail.append(f'<a href="{href}"{page}>{escape(label)}</a>')
        rail.append('</details>')
    rail.append('</nav>')
    if not found:
        raise ValueError(f"No navigation entry for docs/{path}")

    header = f"""<header class="docs-header"><div class="wrap">
<a class="logo" href="{root}" aria-label="Vela home">{_wordmark()}</a>
<a class="docs" href="{home}">Docs</a>
<nav class="docs-sections" aria-label="Documentation sections">{''.join(tabs)}</nav>
<button type="button" class="docs-search" hidden aria-label="Search docs"></button>
<a class="docs-repo" href="https://github.com/xcrap/vela">GitHub <span aria-hidden="true">↗</span></a>
<button class="docs-menu" type="button" aria-expanded="false" aria-controls="docs-guides" hidden>
<svg aria-hidden="true" viewBox="0 0 18 18" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2 4h14M2 9h14M2 14h14"/></svg>Guides</button>
</div></header>"""
    return header, "\n".join(rail)
