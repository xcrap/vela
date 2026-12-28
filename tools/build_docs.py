#!/usr/bin/env python3
"""Refresh shared guide navigation, the search index and old package URLs."""
import argparse
from html import escape
import json
from pathlib import Path

import docs_index
import docs_nav

DOCS = docs_index.DOCS
SITE = DOCS.parent


def shared_layout(path, source):
    """Keep guide prose, source links, page metadata and section IDs local."""
    relative = path.relative_to(DOCS)
    header, sidebar = docs_nav.render(relative.as_posix())
    assets = "../" * len(relative.parts) + "assets/"
    bundles = ("docs", "docs-nav", "doc-search")
    includes = [f'<link rel="stylesheet" href="{assets}{name}.css">' for name in bundles]
    includes.extend(f'<script defer src="{assets}{name}.js"></script>' for name in bundles)
    # Replace only the repeated shell. A missing boundary must not eat an article.
    head, marker, body = source.partition('<link rel="icon"')
    if not marker or '<main id="content">' not in body or '</aside>' not in body:
        raise ValueError(f"{path}: expected a guide with an icon, main content and section links")
    article = body[body.index('<main id="content">'):]
    return (head + f'<link rel="icon" href="{assets}flame.svg">\n'
            + "\n".join(includes) + '\n</head>\n<body>'
            + '<a class="skip" href="#content">Skip to content</a>\n'
            + header + '\n<div class="wrap layout">\n' + sidebar + '\n' + article)


def redirect(slug, filename):
    # Static hosting has no server-side redirects. JavaScript preserves both
    # query and fragment, with an ordinary link and timed fallback without JS.
    page = "" if filename == "index.html" else filename
    url = f"../../docs/{slug}/{page}"
    canonical = f"https://xcrap.github.io/vela/docs/{slug}/{page}"
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vela documentation</title>
<link rel="canonical" href="{escape(canonical)}">
<script>location.replace({json.dumps(url)} + location.search + location.hash)</script>
<meta http-equiv="refresh" content="0;url={escape(url)}">
</head><body><a href="{escape(url)}">Continue to Vela documentation</a></body></html>
"""


def outputs():
    for path in sorted(DOCS.rglob("*.html")):
        yield path, shared_layout(path, path.read_text(encoding="utf-8"))
    # Generate only previously published routes. New guides start in docs/.
    for slug in ("http", "web"):
        for path in sorted((SITE / slug / "docs").glob("*.html")):
            if not (DOCS / slug / path.name).is_file():
                raise ValueError(f"No guide for {path}")
            if '<main' in path.read_text(encoding="utf-8"):
                raise ValueError(f"Move updated guide content from {path} into docs/{slug} first")
            yield path, redirect(slug, path.name)
    rows = docs_index.build_index(DOCS)
    yield DOCS / "search.json", json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report stale files without writing")
    args = parser.parse_args()
    changes = [(path, value) for path, value in outputs()
               if not path.is_file() or path.read_text(encoding="utf-8") != value]
    if args.check and changes:
        stale = ", ".join(str(p.relative_to(SITE)) for p, _ in changes)
        raise SystemExit(f"Run python3 -B tools/build_docs.py to refresh {stale}")
    for path, value in changes:
        path.write_text(value, encoding="utf-8")
    print(f"Updated {len(changes)} files" if changes else "Guide navigation, redirects and search are current")


if __name__ == "__main__":
    main()
