#!/usr/bin/env python3
"""Check the published guide tree offline, including GitHub Pages subpath links."""
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urljoin, urlsplit

SITE = Path(__file__).resolve().parents[1] / "site"
BASE = "https://xcrap.github.io/vela/"
# Keep the original bookmarks working even if both files are accidentally removed.
LEGACY = {
    "http": "index client concurrent content server transfers websockets",
    "web": ("index auth cloud commands cors coverage database deployment development frontend "
            "http linux logging portable providers registry services snapshots teams testing "
            "tooling utilities"),
}
REDIRECTS = {f"{group}/docs/{name}.html": f"docs/{group}/{name}.html"
             for group, names in LEGACY.items() for name in names.split()}


def public(path):
    if path.rsplit("/", 1)[-1] == "index.html":
        path = path.removesuffix("index.html")
    return BASE + path


def local(source, href):
    """Resolve as a browser would on /vela/, including directory indexes."""
    url = urlsplit(urljoin(public(source), href))
    if url.netloc != urlsplit(BASE).netloc:
        return None, ""
    path = unquote(url.path)
    if not path.startswith("/vela/"):
        return "outside /vela/" + path, ""
    path = path[len("/vela/"):]
    return path + ("index.html" if not path or path.endswith("/") else ""), unquote(url.fragment)


# These need their own closing tag. Browsers repair a missing one silently and
# then nest everything that follows, such as the older entries of the changelog.
PAIRED = frozenset("a article aside code details div footer h1 h2 h3 h4 h5 h6 header main nav ol pre section "
                   "span summary svg table ul".split())


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.unclosed = []
        self.stack = []
        self.refs = []
        self.ids = Counter()
        self.headings = set()
        self.in_rail = self.in_tabs = self.menu = self.search = False
        self.open_group = False
        self.tabs = set()
        self.nav = []
        self.current = []
        self.canonicals = []
        self.og = []
        self.refresh = []
        self.text = (SITE / path).read_text(encoding="utf-8")
        self.feed(self.text)
        self.close()
        self.unclosed += [f"<{tag}> in line {line} is never closed" for tag, line in self.stack]

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in PAIRED:
            self.stack.pop()

    def handle_starttag(self, tag, attrs):
        if tag in PAIRED:
            self.stack.append((tag, self.getpos()[0]))
        d = dict(attrs)
        classes = (d.get("class") or "").split()
        if d.get("id"):
            self.ids[d["id"]] += 1
            if tag in ("h2", "h3"):
                self.headings.add(d["id"])
        if tag == "nav":
            self.in_rail = "rail" in classes and d.get("id") == "docs-guides"
            self.in_tabs = "docs-sections" in classes
        if tag == "button":
            self.menu |= ("docs-menu" in classes and d.get("aria-controls") == "docs-guides"
                          and d.get("aria-expanded") == "false")
            self.search |= "docs-search" in classes
        if tag == "link" and d.get("rel") == "canonical":
            self.canonicals.append(d.get("href"))
        if tag == "meta":
            key = d.get("property", d.get("name"))
            value = d.get("content", "")
            if key == "og:url":
                self.og.append(value)
            if key in ("og:image", "twitter:image"):
                self.refs.append(("image", value))
            if d.get("http-equiv", "").lower() == "refresh":
                match = re.fullmatch(r"0\s*;\s*url=(.+)", value, re.I)
                if match:
                    self.refresh.append(match[1])
        if self.in_tabs and tag == "a" and d.get("href"):
            self.tabs.add(local(self.path, d["href"])[0])
        if self.in_rail and tag == "details":
            self.open_group = "open" in d
        if self.in_rail and tag == "a" and d.get("href"):
            target = local(self.path, d["href"])[0]
            self.nav.append(target)
            if d.get("aria-current") == "page":
                self.current.append((target, self.open_group))
        for key in ("href", "src", "poster", "action", "data-src"):
            if d.get(key):
                self.refs.append((d.get("rel") if tag == "link" else tag, d[key]))

    def handle_endtag(self, tag):
        if tag in PAIRED:
            if tag in (name for name, _ in self.stack):
                while (top := self.stack.pop())[0] != tag:
                    self.unclosed.append(f"<{top[0]}> in line {top[1]} is not closed before </{tag}> in line {self.getpos()[0]}")
            else:
                self.unclosed.append(f"</{tag}> in line {self.getpos()[0]} closes nothing")
        if tag == "nav":
            self.in_rail = self.in_tabs = False
        if tag == "details":
            self.open_group = False


def check_redirect(page, expect):
    name = page.path
    dest = REDIRECTS[name]
    expect(page.canonicals == [public(dest)], name, "incorrect redirect canonical")
    expect(len(page.refresh) == 1 and local(name, page.refresh[0]) == (dest, ""),
           name, f"missing instant refresh to {dest}")
    expect(any(k == "a" and local(name, v) == (dest, "") for k, v in page.refs),
           name, f"missing fallback link to {dest}")
    script = re.search(r"""location\.replace\(\s*['"]([^'"]+)['"]"""
                       r"\s*\+\s*location\.search\s*\+\s*location\.hash\s*\)", page.text)
    expect(script and local(name, script[1]) == (dest, ""), name,
           f"redirect should preserve the query and fragment at {dest}")


def check_search(pages, guides, reference, expect):
    index = "docs/search.json"
    try:
        entries = json.loads((SITE / index).read_text(encoding="utf-8"))
        if not isinstance(entries, list):
            raise ValueError("expected an array of search results")
    except (OSError, ValueError) as error:
        expect(False, index, str(error))
        entries = []
    indexed = set()
    for i, row in enumerate(entries):
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in ("href", "guide", "title")):
            expect(False, index, f"invalid result at index {i}")
            continue
        expect(isinstance(row.get("body"), str), index, f"missing body for {row['href']!r}")
        path, anchor = reference(index, row["href"])
        if path not in guides:
            expect(False, index, f"unexpected guide {row['href']!r}")
            continue
        group = {"http": "HTTP", "web": "Web", "ui": "UI"}.get(path.split("/")[1], "Vela")
        expect(row.get("group") == group, index, f"expected {group} for {row['href']!r}")
        expect((path, anchor) not in indexed, index, f"duplicate result {row['href']!r}")
        indexed.add((path, anchor))
    if entries:
        for path in guides:
            for anchor in pages[path].headings | {""}:
                expect((path, anchor) in indexed, index, f"missing {path}#{anchor}")
    else:
        expect(False, index, "empty index")
    return len(indexed)


def check():
    files = {p.relative_to(SITE).as_posix() for p in SITE.rglob("*") if p.is_file()}
    # Pages stages these together. A partial set must still fail validation.
    generated = {"install.sh", "download/vela.tar.gz", "download/vela.tar.gz.sha256"}
    if files.isdisjoint(generated) and all(Path(__file__).with_name(name).is_file()
                                           for name in ("install.sh", "prepare_install.py")):
        files.update(generated)
    pages = {name: Page(name) for name in sorted(files) if name.endswith(".html")}
    guides = {name for name in pages if name.startswith("docs/")}
    errors = set()

    def expect(ok, name, reason):
        if not ok:
            errors.add(f"{name} — {reason}")

    def reference(source, href):
        path, fragment = local(source, href)
        if path is not None:
            expect(path in files, source, f"missing {href!r} ({path})")
            page = pages.get(REDIRECTS.get(path, path))
            if page and fragment:
                expect(fragment in page.ids, source, f"unknown anchor in {href!r}")
            if source in guides:
                expect(path not in REDIRECTS, source, f"use {REDIRECTS.get(path)} directly for {href!r}")
        return path, fragment

    for name in ("docs/index.html", *REDIRECTS, *REDIRECTS.values()):
        expect(name in pages, name, "missing page")
    styles = set()
    for name, page in pages.items():
        for problem in page.unclosed:
            expect(False, name, problem)
        assets = set()
        for kind, href in page.refs:
            target, _ = reference(name, href)
            if name in guides and target and kind not in ("canonical", "image"):
                expect(not href.startswith(("/", BASE)), name, f"expected relative link {href!r}")
            if kind in ("script", "stylesheet"):
                assets.add(target)
                if kind == "stylesheet" and target in files:
                    styles.add(target)
        if name in REDIRECTS:
            check_redirect(page, expect)
        if name not in guides:
            continue
        expect(page.canonicals == [public(name)], name, "incorrect canonical URL")
        expect(page.og == [public(name)], name, "incorrect og:url")
        for key, n in page.ids.items():
            expect(n == 1, name, f"duplicate id {key!r}")
        expect(page.menu, name, "missing mobile navigation control")
        expect(page.search, name, "missing search control")
        for home in ("docs/index.html", "docs/web/index.html", "docs/http/index.html", "docs/ui/index.html"):
            expect(home in page.tabs, name, f"missing section link to {home}")
        missing = sorted(guides - set(page.nav))
        if missing:
            more = f" and {len(missing) - 3} others" if len(missing) > 3 else ""
            expect(False, name, f"missing navigation links {', '.join(missing[:3])}{more}")
        expect(len(page.nav) == len(set(page.nav)), name, "duplicate navigation links")
        expect(page.current == [(name, True)], name, "expected one active link in an open guide group")
        for asset in ("docs.css", "docs.js", "docs-nav.css", "docs-nav.js", "doc-search.css", "doc-search.js"):
            expect("assets/" + asset in assets, name, f"missing {asset}")
    for path in styles:
        css = (SITE / path).read_text(encoding="utf-8")
        for match in re.finditer(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)]*))\s*\)""", css):
            url = next(v for v in match.groups() if v is not None).strip()
            if not url.startswith(("#", "data:")):
                reference(path, url)

    result_count = check_search(pages, guides, reference, expect)
    if errors:
        for msg in sorted(errors):
            print(msg, file=sys.stderr)
        return 1
    print(f"Checked {len(guides)} guides, {len(REDIRECTS)} redirects, {result_count} search "
          f"results and {sum(len(p.refs) for p in pages.values()):,} page references under /vela/.")
    return 0


if __name__ == "__main__":
    sys.exit(check())
