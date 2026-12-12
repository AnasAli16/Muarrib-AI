"""Add interface strings to i18n/ar.js and i18n/en.js together.

    python muarrib/web/i18n/add_keys.py keys.json

keys.json: {"key": ["العربية", "English"], ...}. An existing key is replaced in both files.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(lang: str) -> tuple[str, dict]:
    text = (HERE / f"{lang}.js").read_text(encoding="utf-8")
    start = text.index("{", text.index(f"I18N.{lang}"))
    return text[:start], json.loads(text[start:text.rindex("}") + 1])


def add(keys: dict[str, list[str]]) -> None:
    for i, lang in enumerate(("ar", "en")):
        head, data = _load(lang)
        for k, pair in keys.items():
            data[k] = pair[i]
        body = json.dumps(data, ensure_ascii=False, indent=2)
        (HERE / f"{lang}.js").write_text(head + body + ";\n", encoding="utf-8")


if __name__ == "__main__":
    add(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print("ok")
