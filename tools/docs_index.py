#!/usr/bin/env python3
"""Rebuild the local, section-level search index from the published Vela guides."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path


DOCS = Path(__file__).resolve().parents[1] / "site" / "docs"
GROUPS = {"": "Vela", "http": "HTTP", "web": "Web", "ui": "UI"}
HEADINGS = {"h1", "h2", "h3"}
BLOCKS = {"br", "div", "figcaption", "h4", "li", "p", "pre", "td", "th"}


class Guide(HTMLParser):
    """Keep inline syntax highlighting intact and omit navigation and copy controls."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.main = False
        self.skip = None
        self.heading = None
        self.sections = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "main":
            self.main = True
        if not self.main or self.skip:
            return
        if tag in {"nav", "aside", "button", "script", "style", "svg", "template"} or (
            tag == "div" and "caption" in attrs.get("class", "").split()
        ):
            self.skip = tag
        elif tag in HEADINGS:
            self.finish_body()
            fragment = "" if tag == "h1" else attrs.get("id")
            if fragment is None:
                raise ValueError(f"{self.path}: missing id on {tag}")
            self.heading = fragment
        elif tag in BLOCKS:
            self.text.append(" ")

    def handle_data(self, text):
        if self.main and not self.skip:
            self.text.append(text)

    def handle_endtag(self, tag):
        if not self.main:
            return
        if self.skip:
            if tag == self.skip:
                self.skip = None
        elif tag == "main":
            self.finish_body()
            self.main = False
        elif tag in HEADINGS:
            self.sections.append({"anchor": self.heading, "title": self.take_text()})
        elif tag in BLOCKS:
            self.text.append(" ")

    def take_text(self):
        value = " ".join("".join(self.text).split())
        self.text.clear()
        return value

    def finish_body(self):
        if self.sections:
            self.sections[-1]["body"] = self.take_text()
        else:
            self.text.clear()  # Discard breadcrumbs above the guide title.


def build_index(root):
    rows = []
    seen = set()
    for folder, group in GROUPS.items():
        guides = sorted((root / folder).glob("*.html"), key=lambda p: (p.name != "index.html", p.name))
        if not guides:
            raise ValueError(f"No {group} guides under {root / folder}")
        for path in guides:
            page = Guide(path)
            page.feed(path.read_text(encoding="utf-8"))
            page.close()
            if page.main or not page.sections or page.sections[0]["anchor"]:
                raise ValueError(f"{path}: expected a complete main element with an h1")
            guide = page.sections[0]["title"]
            route = path.relative_to(root).as_posix()
            if path.name == "index.html":
                route = route.removesuffix("index.html") or "./"
            for section in page.sections:
                anchor = section["anchor"]
                href = route + ("#" + anchor if anchor else "")
                if href in seen or not section["title"]:
                    raise ValueError(f"{path}: duplicate or untitled section {href}")
                seen.add(href)
                rows.append(dict(href=href, group=group, guide=guide,
                                 title=section["title"], body=section["body"]))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the search index is outdated")
    args = parser.parse_args()
    rows = build_index(DOCS)
    target = DOCS / "search.json"
    content = json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + "\n"
    if args.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != content:
            raise SystemExit("Search index is outdated. Run python3 -B tools/docs_index.py")
    else:
        target.write_text(content, encoding="utf-8")
    count = sum("#" not in row["href"] for row in rows)
    print(f"Search index covers {count} guides and {len(rows) - count} sections")


if __name__ == "__main__":
    main()
