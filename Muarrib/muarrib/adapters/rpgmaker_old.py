"""RPG Maker XP / VX / VX Ace (Ruby): the database and event text inside Data/*.rxdata|.rvdata|.rvdata2,
usually packed in an encrypted archive (Game.rgssad / Game.rgss2a / Game.rgss3a).

Strings are replaced in place in the Marshal data (rmarshal.replace): every other byte stays as
it was, and the archive is written again from its untouched backup (Game.rgss3a.muarrib.bak).
Games shipped with loose Data/ files get those replaced (each with its .muarrib.bak).

RGSS draws text left to right with no shaping, so Arabic is written shaped and in visual order
(arabic mode "full"), and the game's fonts in Fonts/ get Arabic letters merged in under their own
names (the game keeps asking for "VL Gothic" and now finds Arabic there): no script is changed.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from ..core import integrity
from . import rgss, rmarshal as M

KEY = "rpgmaker_old"
NAME = "RPG Maker XP / VX / VX Ace"
METHOD = "ترجمة نصوص قاعدة البيانات والأحداث داخل Data (في الأرشيف المشفّر)، ودمج الحروف العربية في خطوط اللعبة"
MODE = "full"
FONT = True
SIZE = True  # the per-game Arabic text size scales the merged letters

BAK = integrity.BAK
ARCHIVES = ("Game.rgss3a", "Game.rgss2a", "Game.rgssad")
EXTS = (".rvdata2", ".rvdata", ".rxdata")

# event commands with text: 401 show text line (101 in XP is the first line), 405 scrolling text,
# 102 choices, 402 "when [choice]", 320/324/325 change actor name / nickname / profile
TEXT_CODES = {401: 0, 405: 0}
NAME_CODES = {320: 1, 324: 1, 325: 1}
DB_FIELDS = {
    "Actors": ("name", "nickname", "description"),
    "Classes": ("name",),
    "Skills": ("name", "description", "message1", "message2"),
    "Items": ("name", "description"),
    "Weapons": ("name", "description"),
    "Armors": ("name", "description"),
    "Enemies": ("name",),
    "States": ("name", "message1", "message2", "message3", "message4"),
}


# ------------------------------------------------------------------ where the data is
class ArchiveBox:
    kind = "archive"

    def __init__(self, path: Path):
        self.path = Path(path)

    @property
    def bak(self) -> Path:
        return self.path.with_name(self.path.name + BAK)

    def _archive(self) -> rgss.Archive:
        return rgss.Archive(self.bak if self.bak.is_file() else self.path)

    def names(self) -> list[str]:
        return [n for n in self._archive().names() if n.startswith("Data/") and n.endswith(EXTS)]

    def read_all(self) -> dict[str, bytes]:
        a = self._archive()
        return {n: a.read(n) for n in a.names() if n.startswith("Data/") and n.endswith(EXTS)}

    def write(self, changes: dict[str, bytes]) -> None:
        integrity.refresh_backup(self.path)
        rgss.Archive(self.bak).save(self.path, changes)
        integrity.record(self.path)

    def restore(self) -> int:
        if not self.bak.is_file():
            return 0
        shutil.copy2(self.bak, self.path)
        self.bak.unlink()
        integrity.forget(self.path)
        return 1


class FolderBox:
    kind = "folder"

    def __init__(self, data: Path):
        self.path = Path(data)

    def names(self) -> list[str]:
        return ["Data/" + p.name for p in sorted(self.path.iterdir()) if p.suffix in EXTS]

    def read_all(self) -> dict[str, bytes]:
        out = {}
        for n in self.names():
            f = self.path / n[5:]
            bak = f.with_name(f.name + BAK)
            out[n] = (bak if bak.is_file() else f).read_bytes()
        return out

    def write(self, changes: dict[str, bytes]) -> None:
        for n, data in changes.items():
            f = self.path / n[5:]
            integrity.refresh_backup(f)
            f.write_bytes(data)
            integrity.record(f)

    def restore(self) -> int:
        n = 0
        for bak in self.path.glob("*" + BAK):
            cur = bak.with_name(bak.name[:-len(BAK)])
            shutil.copy2(bak, cur)
            bak.unlink()
            integrity.forget(cur)
            n += 1
        return n


def find_box(root: Path):
    root = Path(root)
    for name in ARCHIVES:
        if (root / name).is_file():
            return ArchiveBox(root / name)
    d = root / "Data"
    if d.is_dir() and any(p.suffix in EXTS for p in d.iterdir()):
        return FolderBox(d)
    return None


# ------------------------------------------------------------------ the text in the data
def _is_xp(name: str) -> bool:
    return name.endswith(".rxdata")


class Block:
    """The lines of one message (consecutive 401/405 commands): translated as one text, then
    spread back over the same lines (a line can't be added: that would be a new event command)."""

    def __init__(self, lines: list[M.RStr]):
        self.lines = lines

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.lines if s.text.strip())


def split_lines(text: str, n: int) -> list[str]:
    """text over n lines of about the same length, breaking between words (extra lines empty)."""
    words = text.split()
    if n <= 1 or len(words) <= 1:
        return [text] + [""] * (n - 1)
    target = len(text) / n
    out, cur = [], []
    for w in words:
        if cur and len(out) < n - 1 and len(" ".join(cur + [w])) > target * 1.08:
            out.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    out.append(" ".join(cur))
    return out + [""] * (n - len(out))


def _cmd_slots(cmds, xp: bool, out: list) -> None:
    block: list[M.RStr] = []
    block_code = None

    def close():
        nonlocal block, block_code
        if block:
            out.append(Block(block) if len(block) > 1 else block[0])
        block, block_code = [], None

    for c in cmds or []:
        if not isinstance(c, M.RObj):
            continue
        code, params = c.get("code"), c.get("parameters") or []
        line_code = code in TEXT_CODES or (xp and code == 101)
        if line_code and params and isinstance(params[0], M.RStr):
            same = block_code == code or (xp and block_code == 101 and code == 401)
            if not same or (xp and code == 101):
                close()
            block.append(params[0])
            block_code = code
            continue
        close()
        idx = NAME_CODES.get(code)
        if idx is not None and len(params) > idx and isinstance(params[idx], M.RStr):
            out.append(params[idx])
        elif code == 102 and params and isinstance(params[0], list):
            out += [p for p in params[0] if isinstance(p, M.RStr)]
        elif code == 402 and len(params) > 1 and isinstance(params[1], M.RStr):
            out.append(params[1])
    close()


def slots(name: str, obj) -> list[M.RStr]:
    """The strings of one data file a player reads, in the order they appear."""
    stem = Path(name).stem
    xp = _is_xp(name)
    out: list[M.RStr] = []
    if stem in DB_FIELDS and isinstance(obj, list):
        for row in obj:
            if isinstance(row, M.RObj):
                out += [row.get(f) for f in DB_FIELDS[stem] if isinstance(row.get(f), M.RStr)]
    elif stem == "System" and isinstance(obj, M.RObj):
        for f in ("game_title", "currency_unit"):
            if isinstance(obj.get(f), M.RStr):
                out.append(obj.get(f))
        for f in ("elements", "skill_types", "weapon_types", "armor_types"):
            out += [s for s in obj.get(f) or [] if isinstance(s, M.RStr)]
        terms = obj.get("terms") or obj.get("words")
        if isinstance(terms, M.RObj):
            for v in terms.ivars.values():
                if isinstance(v, M.RStr):
                    out.append(v)
                elif isinstance(v, list):
                    out += [s for s in v if isinstance(s, M.RStr)]
    elif stem.startswith("Map") and stem != "MapInfos" and isinstance(obj, M.RObj):
        if isinstance(obj.get("display_name"), M.RStr):
            out.append(obj.get("display_name"))
        events = obj.get("events") or {}
        for key in sorted(events, key=lambda k: k if isinstance(k, int) else 0):
            ev = events[key]
            for pg in (ev.get("pages") or []) if isinstance(ev, M.RObj) else []:
                _cmd_slots(pg.get("list") if isinstance(pg, M.RObj) else None, xp, out)
    elif stem == "CommonEvents" and isinstance(obj, list):
        for ce in obj:
            if isinstance(ce, M.RObj):
                _cmd_slots(ce.get("list"), xp, out)
    elif stem == "Troops" and isinstance(obj, list):
        for tr in obj:
            for pg in (tr.get("pages") or []) if isinstance(tr, M.RObj) else []:
                _cmd_slots(pg.get("list") if isinstance(pg, M.RObj) else None, xp, out)
    return [s for s in out if s.text.strip()]


RTL_SCRIPT = Path(__file__).with_name("rgss_rtl.rb")
RTL_TITLE = "Muarrib RTL"
RTL_ID = 77002201


def add_rtl_script(scripts: bytes) -> bytes:
    """VX Ace's Scripts.rvdata2 with Muarrib's right-to-left script inserted before Main
    (which starts the game and must stay last). Only RGSS3 (Ruby 1.9: \\u in regular expressions)."""
    items = M.load(scripts)
    titles = [it[1].text if isinstance(it, list) and len(it) > 1 and isinstance(it[1], M.RStr) else ""
              for it in items]
    if RTL_TITLE in titles:
        return scripts
    # before Main wherever it is (games keep empty scripts after it): scripts after Main never run
    at = len(titles) - 1 - titles[::-1].index("Main") if "Main" in titles else len(items)
    entry = M.script_entry(RTL_ID, RTL_TITLE, RTL_SCRIPT.read_text(encoding="utf-8"))
    return M.insert_item(scripts, at, entry)


def _order(names: list[str]) -> list[str]:
    """System and the database first, then common events, troops and the maps in number order."""
    def key(n):
        stem = Path(n).stem
        rank = 0 if stem == "System" else 1 if stem in DB_FIELDS else 2 if stem == "CommonEvents" else \
            3 if stem == "Troops" else 4
        return rank, n
    return sorted(names, key=key)


def _gather(box) -> tuple[dict[str, bytes], dict[str, list[M.RStr]]]:
    data = box.read_all()
    found = {}
    for n in _order(list(data)):
        if Path(n).stem in ("Scripts", "MapInfos", "Animations", "Tilesets", "Areas"):
            continue
        try:
            found[n] = slots(n, M.load(data[n]))
        except Exception:  # noqa: BLE001 - an unreadable file is left as it is
            continue
    return data, found


# ------------------------------------------------------------------ fonts
FONT_EXTS = (".ttf", ".otf")


def _fonts(root: Path) -> list[Path]:
    d = Path(root) / "Fonts"
    return sorted(p for p in d.iterdir() if p.suffix.lower() in FONT_EXTS) if d.is_dir() else []


def merge_fonts(root: Path, font_file: Path | None, size: float, log) -> int:
    """Arabic letters (every presentation form) merged into the game's own fonts, keeping their names."""
    from ..core import fontmerge
    from . import unity_fonts
    arabic_ttf = unity_fonts.arabic_ttf(font_file)
    n = 0
    for f in _fonts(root):
        integrity.refresh_backup(f)
        src = f.with_name(f.name + BAK)
        if fontmerge.has_arabic(src):
            continue
        try:
            # merge's default size times the user's; grow: RGSS clips glyphs to the font's declared height
            fontmerge.merge_arabic(src, arabic_ttf, f, scale=1.15 * size, grow=True)
            integrity.record(f)
            n += 1
        except Exception as e:  # noqa: BLE001
            log(f"تعذّر دمج الحروف العربية في {f.name}: {e}")
    if n:
        log(f"أُضيفت الحروف العربية إلى {n} من خطوط اللعبة")
    return n


def _restore_fonts(root: Path) -> int:
    n = 0
    for f in _fonts(root):
        bak = f.with_name(f.name + BAK)
        if bak.is_file():
            shutil.copy2(bak, f)
            bak.unlink()
            integrity.forget(f)
            n += 1
    return n


# ------------------------------------------------------------------ engine interface
def detect(root: Path) -> dict | None:
    box = find_box(root)
    if not box:
        return None
    return {"evidence": [f"RPG Maker ({box.kind}): {box.path.name}"]}


def collect(root: Path) -> list[str]:
    box = find_box(root)
    if not box:
        return []
    _data, found = _gather(box)
    return [s.text for n in found for s in found[n]]


def run(root: Path, ctx) -> int:
    from ..core import arabic
    box = find_box(root)
    if not box:
        raise RuntimeError("لم أجد بيانات RPG Maker في مجلد اللعبة")
    data, found = _gather(box)
    src = [s.text for n in found for s in found[n]]
    ctx.log(f"ملفات البيانات: {len(found)}، النصوص: {len(src)} (فريدة {len(set(src))})")
    tr = ctx.translator.translate_all(src, ctx.progress, ctx.should_stop, ctx.cache_only)
    changes, total = {}, 0
    for n, items in found.items():
        edits = []
        for it in items:
            ar = tr.get(it.text)
            if not ar or ar == it.text:
                continue
            if isinstance(it, Block):  # one message: spread back over its lines
                parts = split_lines(" ".join(ar.split()), len(it.lines))
                edits += [(line, arabic.prepare(part, ctx.mode)) for line, part in zip(it.lines, parts)]
            else:
                edits.append((it, arabic.prepare(ar, ctx.mode)))
            total += 1
        if edits:
            changes[n] = M.replace(data[n], edits)
    # RGSS3 draws from the left: a small script puts Arabic lines at the right edge
    if total and "Data/Scripts.rvdata2" in data and ctx.mode in ("full", "full_base"):
        try:
            changes["Data/Scripts.rvdata2"] = add_rtl_script(data["Data/Scripts.rvdata2"])
            ctx.log("أُضيف سكربت المحاذاة من اليمين (Muarrib RTL)")
        except Exception as e:  # noqa: BLE001 - the text is still written without it
            ctx.log(f"تعذّر إضافة سكربت المحاذاة من اليمين: {e}")
    box.write(changes)
    ctx.log(f"كُتبت {total} ترجمة داخل بيانات اللعبة ({box.kind})")
    merge_fonts(root, ctx.font_file, getattr(ctx, "size", 1.0) or 1.0, ctx.log)
    return total


def remove(root: Path, log=print) -> bool:
    box = find_box(root)
    n = (box.restore() if box else 0) + _restore_fonts(root)
    log(f"أُعيدت ملفات اللعبة الأصلية ({n})")
    return True


def added_paths(root: Path) -> list[Path]:
    return []
