#!/usr/bin/env python3
"""Inline local CSS, JS and fonts into one self-contained HTML file.

Usage:
    python3 inline_assets.py input.html output.html

Supports:
  - <script src="local.js"></script>      -> <script>...</script>
  - <link rel="stylesheet" href="a.css">  -> <style>...</style>
  - url("./fonts/x.ttf") in CSS           -> url(data:font/ttf;base64,...)
  - @import "local.css"                   -> inlined recursively (one level)

Fails loudly if any local relative reference remains.
"""

import base64
import pathlib
import re
import sys

MIME = {
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}

SCRIPT_RE = re.compile(r'<script\s+src="([^"]+)"\s*>\s*</script>', re.I)
LINK_RE = re.compile(r'<link\s+[^>]*rel="stylesheet"[^>]*href="([^"]+)"[^>]*>', re.I)
URL_RE = re.compile(r'url\(\s*["\']?([^"\')]+)["\']?\s*\)')
IMPORT_RE = re.compile(r'@import\s+(?:url\()?["\']([^"\')]+)["\']\)?\s*;')


def is_local(ref: str) -> bool:
    return not re.match(r'^(https?:|data:|#|//)', ref, re.I)


def inline_fonts(text: str, base_dir: pathlib.Path) -> str:
    def repl(m: re.Match) -> str:
        ref = m.group(1)
        if not is_local(ref):
            return m.group(0)
        path = (base_dir / ref).resolve()
        if not path.exists():
            raise FileNotFoundError(f"font not found: {path}")
        mime = MIME.get(path.suffix.lower(), "application/octet-stream")
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"url(data:{mime};base64,{b64})"

    return URL_RE.sub(repl, text)


def load_css(path: pathlib.Path, depth: int = 0) -> str:
    if depth > 3:
        raise RuntimeError(f"@import too deep: {path}")
    text = path.read_text(encoding="utf-8")

    def repl(m: re.Match) -> str:
        ref = m.group(1)
        if not is_local(ref):
            return m.group(0)
        return load_css((path.parent / ref).resolve(), depth + 1)

    text = IMPORT_RE.sub(repl, text)
    return inline_fonts(text, path.parent)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("usage: inline_assets.py input.html output.html")
    src = pathlib.Path(sys.argv[1]).resolve()
    out = pathlib.Path(sys.argv[2]).resolve()
    html = src.read_text(encoding="utf-8")
    base = src.parent

    def inline_script(m: re.Match) -> str:
        ref = m.group(1)
        if not is_local(ref):
            return m.group(0)
        js = (base / ref).read_text(encoding="utf-8")
        js = js.replace("</script", "<\\/script")
        return "<script>\n" + js + "\n</script>"

    html = SCRIPT_RE.sub(inline_script, html)

    def inline_link(m: re.Match) -> str:
        ref = m.group(1)
        if not is_local(ref):
            return m.group(0)
        return "<style>\n" + load_css((base / ref).resolve()) + "\n</style>"

    html = LINK_RE.sub(inline_link, html)
    html = inline_fonts(html, base)

    leftovers = [
        m.group(0)
        for m in re.finditer(r'(?:src|href)="(\.{0,2}/[^"]+)"', html)
        if "data:" not in m.group(0)
    ]
    if leftovers:
        raise RuntimeError("local references remain: " + "; ".join(leftovers))

    out.write_text(html, encoding="utf-8")
    print(f"written {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
