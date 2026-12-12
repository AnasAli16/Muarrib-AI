"""Build web/icons.js from the Lucide SVGs in web/icons that the interface uses.

The page is opened from a local file, where fetch() can't read other files, so the icons it needs
go into one script: window.ICONS = {name: "<path .../>..."}. Any quoted name in index.html,
app.js or pages/*.js that has an SVG in icons/ is included. Run after adding an icon:
    python muarrib/web/build_icons.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent
ICONS = WEB / "icons"


def used_names() -> set[str]:
    names: set[str] = set()
    for f in [WEB / "index.html", WEB / "app.js", *sorted((WEB / "pages").glob("*.js"))]:
        if f.is_file():
            names.update(re.findall(r"""["'`]([a-z0-9]+(?:-[a-z0-9]+)*)["'`]""", f.read_text(encoding="utf-8")))
    return {n for n in names if (ICONS / f"{n}.svg").is_file()}


def body(svg: str) -> str:
    inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
    return re.sub(r"\s+", " ", inner).replace("> <", "><").strip()


def build() -> int:
    names = sorted(used_names())
    data = {n: body((ICONS / f"{n}.svg").read_text(encoding="utf-8")) for n in names}
    out = ("// Built by build_icons.py from Lucide (ISC licence, icons/LICENSE-lucide.txt). Do not edit.\n"
           "window.ICONS = " + json.dumps(data, ensure_ascii=False, indent=0) + ";\n")
    (WEB / "icons.js").write_text(out, encoding="utf-8")
    return len(names)


if __name__ == "__main__":
    print(f"icons.js: {build()} icons")
