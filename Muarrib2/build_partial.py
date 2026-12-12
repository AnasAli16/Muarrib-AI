"""Build the Arabic mod now from the lines translated so far (no new translation).
Lines not yet translated stay in English. Run translate_dawnwalker.bat later to finish."""
import json
import shutil
from pathlib import Path

from muarrib.adapters import unreal
from muarrib.core.cache import TranslationCache

APP = Path(__file__).resolve().parent
GAME = Path(r"F:\SteamLibrary\steamapps\common\The Blood of Dawnwalker")
PAKS = GAME / "Dawnwalker" / "Content" / "Paks"
AES = "0xE98095DA4BEA0C8C2B916AC25BBDAAB744A410BD409DB56CF6B5035E22489029"
work = APP / "work" / "Dawnwalker"

translations = dict(TranslationCache("Dawnwalker").all())
glossary = json.loads((work / "glossary.json").read_text(encoding="utf-8"))
translations.update(glossary)
print(f"{len(translations)} translated lines available")

files = unreal.find_locres(work / "extracted")
stage = work / "stage"
if stage.exists():
    shutil.rmtree(stage)
staged = unreal.build_translated(files, translations, "none", stage, print)
staged += unreal.fix_fonts(PAKS, AES, work, stage, print)
out = unreal.pack_mod(stage, staged, PAKS / "~mods" / "z_ar_P.pak", print, unreal.detect_pak_version(PAKS))
print("Done:", out)
