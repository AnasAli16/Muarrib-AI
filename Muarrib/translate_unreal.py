"""Command-line Unreal translation (no GUI). Resumable: finished lines live in the cache.

Usage:
  python translate_unreal.py "<game folder>" --aes-key 0x... [--provider google|local|claude]
"""
import argparse
import json
import sys
import time
from pathlib import Path

from muarrib.adapters import locres, unreal
from muarrib.core.detector import detect
from muarrib.core.translator import Settings, Translator

APP = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game")
    ap.add_argument("--aes-key")
    ap.add_argument("--provider", default="google")
    ap.add_argument("--dialect", default="msa")
    ap.add_argument("--mode", default="none")
    ap.add_argument("--glossary", help="JSON file {english: arabic}")
    args = ap.parse_args()

    log = lambda m: print(time.strftime("%H:%M:%S"), m, flush=True)
    d = detect(args.game)
    if d.engine != "unreal":
        sys.exit(f"Not an Unreal game: {d.engine_name}")
    name = d.extra.get("project", d.root.name)
    work = APP / "work" / name
    extracted = work / "extracted"
    glossary = json.loads(Path(args.glossary).read_text(encoding="utf-8")) if args.glossary else {}
    tr = Translator(Settings(game_name=name, provider=args.provider, dialect=args.dialect, glossary=glossary), log=log)

    if not unreal.find_locres(extracted):
        unreal.extract_paks(Path(d.extra["paks_dir"]), extracted, args.aes_key, log)
    files = unreal.find_locres(extracted)

    # Short UI/item/book files first, so the most visible text is done earliest
    files.sort(key=lambda f: f.stat().st_size)
    for f in files:
        texts = [e.text for _, e in locres.read(f).entries()]
        log(f"== {f.name}: {len(texts)} lines")
        tr.translate_all(texts, progress=lambda a, b: log(f"   {a}/{b}") if a % 2000 < 40 or a == b else None)

    unreal.run(d.root, Path(d.extra["paks_dir"]), work, tr, args.mode, args.aes_key, extracted, log=log)


if __name__ == "__main__":
    main()
