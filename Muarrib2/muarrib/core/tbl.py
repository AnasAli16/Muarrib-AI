"""Character tables (.tbl) and pointer blocks: texts in a game's own binary files (PS1/PS2 executables
and archives, and any file whose text is not a known format).

A table maps byte codes to characters, the romhacking way:
    41=A            one byte
    8140=　         several bytes (Shift-JIS and other double-byte tables)
    /00=<end>       end of a string (also "/00" alone)
    *0A             a new line ("\\n")
    F0=[wait]       a control code: a value in [] or <> is a code, kept as it is by the Arabic processing
Bytes the table doesn't know read as {B:hex} and are written back as they were.
A table can also start from a ready alphabet ("ascii", "shift_jis", "latin-1", "utf-8"; 00 the end unless
the table names its own), and its lines change it: "ascii" then "5F= " for a game that writes spaces as
"_" (Silent Hill's dialogue).

The game has no Arabic letters, so Arabic needs room: `free` names unused codes ("E0-FF", "889F-88FC")
and every Arabic shape (after the letters are joined and ordered) takes the next free code. Muarrib
writes that mapping to a table so the user (or a font tool) can draw each shape at its code in the
game's font.

A block is a stretch of a file holding strings:
    {"file", "start", "end"}                 strings one after another, split by the end code; each new
                                             text must fit its old length (padded with `fill`)
    + "ptr": {"start", "count", "size", "endian", "base"}   (or "at": [the place of each pointer])
                                             pointers (offset = value - base): the strings are laid again
                                             in the block's room and the pointers follow them, so a text
                                             may grow as long as the whole block still fits. A string no
                                             known pointer reaches stays where it is (the game's code may
                                             point at it).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

RAW_RE = re.compile(r"\{B:([0-9A-Fa-f]{2,})\}")
CODECS = {"ascii", "shift_jis", "latin-1", "utf-8", "cp1252", "euc-jp"}


def _hex(s: str) -> bytes:
    s = s.strip().replace(" ", "")
    if not s or len(s) % 2 or not re.fullmatch(r"[0-9A-Fa-f]+", s):
        raise ValueError(f"رمز غير صحيح في الجدول: {s!r}")
    return bytes.fromhex(s)


def parse_range(text: str) -> list[bytes]:
    """'E0-FF, 889F-88FC' -> the codes in order (all of one range have the same width)."""
    out: list[bytes] = []
    for part in re.split(r"[,\s]+", (text or "").strip()):
        if not part:
            continue
        a, _, b = part.partition("-")
        lo, hi = _hex(a), _hex(b or a)
        if len(lo) != len(hi):
            raise ValueError(f"طرفا المدى بطولين مختلفين: {part}")
        for v in range(int.from_bytes(lo, "big"), int.from_bytes(hi, "big") + 1):
            out.append(v.to_bytes(len(lo), "big"))
            if len(out) > 70000:
                raise ValueError("المدى أكبر من اللازم")
    return out


@dataclass
class Table:
    chars: dict[bytes, str] = field(default_factory=dict)   # code -> text
    ends: list[bytes] = field(default_factory=list)
    newline: bytes | None = None
    codec: str = ""
    free: list[bytes] = field(default_factory=list)
    assigned: dict[str, bytes] = field(default_factory=dict)  # Arabic shapes given free codes

    @classmethod
    def parse(cls, text: str, free: str = "") -> "Table":
        t = cls()
        ends_given = False
        for raw in (text or "").splitlines():
                line = raw.rstrip("\r\n")
                if not line.strip() or line.lstrip().startswith(("#", ";", "@")):
                    continue
                if line.strip().lower() in CODECS:  # a ready alphabet, the lines after it change it
                    t.codec = line.strip().lower()
                    continue
                if line.startswith("/"):
                    ends_given = True
                    t.ends.append(_hex(line[1:].split("=", 1)[0]))
                elif line.startswith("*"):
                    t.newline = _hex(line[1:].split("=", 1)[0])
                elif "=" in line:
                    k, v = line.split("=", 1)
                    if k.startswith("$"):
                        k = k[1:]
                    t.chars[_hex(k)] = v.replace("\\n", "\n")
                else:
                    raise ValueError(f"سطر غير مفهوم في الجدول: {line}")
        if t.codec and not ends_given:
            t.ends = [b"\x00"]
        t.free = [c for c in parse_range(free) if c not in t.chars and c not in t.ends and c != t.newline]
        t._index()
        return t

    def _index(self) -> None:
        self.maxlen = max((len(k) for k in self.chars), default=1)
        self.rev: dict[str, bytes] = {}
        for k, v in sorted(self.chars.items(), key=lambda kv: len(kv[0]), reverse=True):
            if v:
                self.rev[v] = k  # the shortest code wins for the same text
        self.maxval = max((len(v) for v in self.rev), default=1)

    # ---------------------------------------------------------------- reading
    def decode(self, data: bytes, pos: int = 0, end: int | None = None) -> tuple[str, int]:
        """The string at `pos` up to an end code (or `end`): (text, position after the end code)."""
        end = len(data) if end is None else end
        out: list[str] = []
        i = pos
        while i < end:
            e = next((c for c in self.ends if data.startswith(c, i)), None)
            if e is not None:
                return "".join(out), i + len(e)
            if self.newline and data.startswith(self.newline, i):
                out.append("\n")
                i += len(self.newline)
                continue
            n = self._table_len(data, i, end)
            if n:
                out.append(self.chars[bytes(data[i:i + n])])
                i += n
                continue
            if self.codec:
                n = self._codec_len(data, i, end)
                if n:
                    out.append(data[i:i + n].decode(self.codec))
                    i += n
                    continue
            out.append("{B:%02X}" % data[i])
            i += 1
        return "".join(out), i

    def _table_len(self, data: bytes, i: int, end: int) -> int:
        for n in range(min(self.maxlen, end - i), 0, -1):
            if bytes(data[i:i + n]) in self.chars:
                return n
        return 0

    def _codec_len(self, data: bytes, i: int, end: int) -> int:
        for n in (1, 2, 3, 4):
            if i + n > end:
                break
            try:
                s = bytes(data[i:i + n]).decode(self.codec)
            except UnicodeDecodeError:
                continue
            return n if s and (s.isprintable() or s in "\t\n") else 0
        return 0

    def known(self, data: bytes, i: int) -> int:
        """Length of the character at i if the table knows it (0 if not); ends and new lines count."""
        for c in self.ends:
            if data.startswith(c, i):
                return -len(c)
        if self.newline and data.startswith(self.newline, i):
            return len(self.newline)
        return self._table_len(data, i, len(data)) or (self._codec_len(data, i, len(data)) if self.codec else 0)

    # ---------------------------------------------------------------- writing
    def encode(self, text: str, missing: set | None = None) -> bytes:
        """The text in the table's codes, with the first end code. Characters the table lacks take a
        free code (Arabic shapes), or are listed in `missing` and left out."""
        out = bytearray()
        i = 0
        while i < len(text):
            m = RAW_RE.match(text, i)
            if m:
                out += bytes.fromhex(m.group(1))
                i = m.end()
                continue
            if text[i] == "\n" and self.newline:
                out += self.newline
                i += 1
                continue
            for n in range(min(self.maxval, len(text) - i), 0, -1):
                k = self.rev.get(text[i:i + n])
                if k is not None:
                    out += k
                    i += n
                    break
            else:
                n = 0
            if n:
                continue
            if self.codec:
                try:
                    out += text[i].encode(self.codec)
                    i += 1
                    continue
                except UnicodeEncodeError:
                    pass
            ch = text[i]
            code = self.assigned.get(ch)
            if code is None and self.free:
                code = self.assigned[ch] = self.free.pop(0)
            if code is not None:
                out += code
            elif missing is not None:
                missing.add(ch)
            i += 1
        return bytes(out + (self.ends[0] if self.ends else b""))

    def assigned_tbl(self) -> str:
        """The free codes Arabic shapes took, as table lines (for drawing them in the game's font)."""
        return "".join(f"{k.hex().upper()}={ch}\n" for ch, k in self.assigned.items())


# -------------------------------------------------------------------- discovering a table
def relative_search(data: bytes, word: str, limit: int = 50) -> list[dict]:
    """Places where the bytes keep the same distances as the letters of a known word (the classic way to
    find a game's alphabet): each gives the byte of 'A'/'a' and a table built from it."""
    letters = [c for c in word if c.isalnum()]
    if len(letters) < 3:
        raise ValueError("اكتب كلمة من 3 حروف على الأقل تظهر في اللعبة")
    w = word
    deltas = [ord(c) - ord(w[0]) for c in w]
    a = np.frombuffer(data, dtype=np.uint8).astype(np.int16)
    n = len(a) - len(w) + 1
    if n <= 0:
        return []
    ok = np.ones(n, dtype=bool)
    for k in range(1, len(w)):
        ok &= (a[k:k + n] - a[:n]) == deltas[k]
    out = []
    for i in np.flatnonzero(ok)[:limit]:
        base = int(a[i]) - ord(w[0])
        out.append({"offset": int(i), "shift": base, "table": table_from_shift(base, w)})
    return out


def table_from_shift(shift: int, word: str) -> str:
    """A table for A-Z, a-z and 0-9 moved by `shift` (only the groups the word's letters belong to)."""
    groups = []
    if any(c.isupper() for c in word):
        groups.append("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    if any(c.islower() for c in word):
        groups.append("abcdefghijklmnopqrstuvwxyz")
    if any(c.isdigit() for c in word):
        groups.append("0123456789")
    lines = []
    for g in groups:
        for c in g:
            v = ord(c) + shift
            if 0 <= v <= 255:
                lines.append(f"{v:02X}={c}")
    return "\n".join(lines) + "\n"


def scan(data: bytes, table: Table, start: int = 0, end: int | None = None, min_len: int = 4,
         limit: int = 2000) -> list[dict]:
    """Runs of characters the table knows, ending with an end code when the table has one."""
    end = len(data) if end is None else min(end, len(data))
    out = []
    i = start
    while i < end and len(out) < limit:
        j, chars = i, 0
        while j < end:
            n = table.known(data, j)
            if n <= 0:
                break
            j += n
            chars += 1
        ended = j < end and table.known(data, j) < 0
        if chars >= min_len and (ended or not table.ends):
            text, after = table.decode(data, i, end)
            out.append({"offset": i, "length": after - i, "text": text})
            i = after
        else:
            i = max(j, i + 1)
    return out


def _words(data: bytes, lo: int, hi: int, size: int, endian: str) -> np.ndarray:
    hi -= (hi - lo) % size
    dt = np.dtype(("<" if endian == "little" else ">") + {2: "u2", 4: "u4"}[size])
    return np.frombuffer(data[lo:hi], dtype=dt).astype(np.int64)


def find_pointers(data: bytes, offsets: list[int], size: int = 4, endian: str = "little",
                  limit: int = 20, window: int = 4 << 20) -> list[dict]:
    """Pointers to the strings at `offsets`, in the file around them (`window` before and after).
    First a table in the strings' order (consecutive values with the strings' differences, whatever
    the base is); if there is none, the base most pointers agree on: pointers in another order, with
    gaps, or scattered (each found pointer's place is kept)."""
    offsets = sorted(set(int(o) for o in offsets))
    if len(offsets) < 3:
        raise ValueError("أحتاج 3 نصوص على الأقل لإيجاد المؤشرات")
    lo = max(0, offsets[0] - window)
    lo -= lo % size
    hi = min(len(data), offsets[-1] + window)
    out = []
    diffs = [b - a for a, b in zip(offsets, offsets[1:4])]
    for phase in range(size):
        w = _words(data, lo + phase, hi, size, endian)
        n = len(w) - len(diffs)
        if n <= 0:
            continue
        ok = np.ones(n, dtype=bool)
        for k, d in enumerate(diffs):
            ok &= (w[k + 1:k + 1 + n] - w[k:k + n]) == d
        for i in np.flatnonzero(ok)[:limit]:
            base = int(w[i]) - offsets[0]
            count = 0
            while i + count < len(w) and 0 <= int(w[i + count]) - base < len(data):
                count += 1
            out.append({"start": lo + phase + int(i) * size, "count": count, "size": size, "endian": endian,
                        "base": base, "hits": len(offsets), "of": len(offsets)})
    if out:
        return out[:limit]
    # the base most strings agree on (each value counted once), near the strings, pointers aligned first
    offs = np.array(offsets, dtype=np.int64)
    sample = offs[::max(1, len(offs) // 48)]  # bounds the memory: values x strings
    vlo = max(0, offsets[0] - (1 << 20))
    vlo -= vlo % size
    vhi = min(len(data), offsets[-1] + (1 << 20))
    for phase in range(size):
        w = _words(data, vlo + phase, vhi, size, endian)
        vals = np.unique(w)
        vals = vals[vals > (0xFF if size == 2 else 0xFFFF)]  # small numbers are counters and flags, not pointers
        if not len(vals):
            continue
        bases, votes = np.unique((vals[:, None] - sample[None, :]).ravel(), return_counts=True)
        for k in np.argsort(-votes)[:5]:
            if votes[k] < min(3, len(sample)):
                break
            base = int(bases[k])
            wide = _words(data, lo + phase, hi, size, endian)  # the pointers with this base in the whole window
            at = np.flatnonzero(np.isin(wide - base, offs))
            if len(at) > 1:  # the densest group: one part's table, not the same values in other parts
                cuts = np.flatnonzero(np.diff(at) * size > 0x2000) + 1
                groups = np.split(at, cuts)
                at = max(groups, key=lambda g_: (len(set((wide[g_] - base).tolist())), len(g_)))
            hits = len(set((wide[at] - base).tolist()))
            if hits >= 3:
                # the window: a block with this pointer takes every pointer in it that reaches one of its
                # strings, not only the ones to the strings given here. Only around the pointers found: games
                # load each part (stage, overlay) at the same address, so farther pointers with the same
                # values belong to other parts and mean other strings
                first_at, last_at = lo + phase + int(at[0]) * size, lo + phase + int(at[-1]) * size
                wlo = max(lo + phase, first_at - 0x800)
                wlo -= (wlo - (lo + phase)) % size
                out.append({"at": [lo + phase + int(a) * size for a in at[:50000]], "start": first_at,
                            "count": len(at), "size": size, "endian": endian, "base": base, "hits": hits, "of": len(offsets),
                            "window": [wlo, min(hi, last_at + 0x800)]})
        if out:
            break
    out.sort(key=lambda x: -x["hits"])
    return out[:limit]


# -------------------------------------------------------------------- blocks
def _slots(p: dict, data: bytes | None = None, block: dict | None = None, table: "Table | None" = None) -> list[int]:
    size = int(p.get("size", 4))
    if p.get("window") and data is not None and block is not None:
        return _window_slots(data, p, block, table)
    if p.get("at"):
        return [int(a) for a in p["at"]]
    return [int(p["start"]) + k * size for k in range(int(p["count"]))]


def _window_slots(data: bytes, p: dict, block: dict, table: "Table | None") -> list[int]:
    """Every pointer in the window (with the found base) that reaches the start of a string of the block:
    the block's start, or a place right after an end code or padding."""
    size, endian, base = int(p.get("size", 4)), p.get("endian", "little"), int(p.get("base", 0))
    wlo, whi = int(p["window"][0]), min(int(p["window"][1]), len(data))
    start, end = int(block["start"]), min(int(block["end"]), len(data))
    if whi - wlo < size:
        return []
    w = _words(data, wlo, whi, size, endian)
    t = w - base
    idx = np.flatnonzero((t >= start) & (t < end))
    stops = {e[-1] for e in (table.ends if table else [b"\0"])} | {0}
    out = []
    for i in idx:
        target = int(t[i])
        if target != start and data[target - 1] not in stops:
            continue
        if table is not None:  # a pointer reaches real text: a word of code that happens to match reaches nothing
            text = table.decode(data, target, end)[0]
            if not re.search(r"\w", RAW_RE.sub("", text)):
                continue
        out.append(wlo + int(i) * size)
    return out


def _ptr_values(data: bytes, p: dict, block: dict | None = None, table: "Table | None" = None,
                slots: list[int] | None = None) -> list[int]:
    size, order = int(p.get("size", 4)), p.get("endian", "little")
    return [int.from_bytes(data[s:s + size], order) for s in (slots if slots is not None else _slots(p, data, block, table))]


def _sequential(data: bytes, table: Table, start: int, end: int) -> list[tuple[int, int, str]]:
    i, res = start, []
    while i < end:
        text, after = table.decode(data, i, end)
        if after <= i:
            break
        if RAW_RE.sub("", text).strip():  # not padding or bytes the table doesn't know
            res.append((i, after - i, text))
        i = after
    return res


def block_strings(data: bytes, table: Table, block: dict) -> list[tuple[int, int, str]]:
    """(offset, byte length with its end code, text) of each string in the block: the ones its
    pointers point to, or (without pointers) every string one after another."""
    start, end = int(block["start"]), min(int(block["end"]), len(data))
    p = block.get("ptr")
    if not p:
        return _sequential(data, table, start, end)
    base = int(p.get("base", 0))
    out: dict[int, tuple[int, int, str]] = {}
    for v in _ptr_values(data, p, block, table):
        off = v - base
        if start <= off < end and off not in out:
            text, after = table.decode(data, off, end)
            out[off] = (off, after - off, text)
    return sorted(out.values())


def block_texts(data: bytes, table: Table, block: dict) -> list[str]:
    return [t for _, _, t in block_strings(data, table, block)]


def write_block(data: bytes, table: Table, block: dict, tr: dict[str, str], log=print) -> tuple[bytes, dict]:
    """The file with the block's strings replaced by `tr` (texts already processed for the game).
    Returns (new data, report {written, too_long, missing})."""
    buf = bytearray(data)
    start, end = int(block["start"]), min(int(block["end"]), len(data))
    fill = int(block.get("fill", 0)) & 0xFF
    strings = block_strings(data, table, block)
    missing: set[str] = set()
    report = {"written": 0, "too_long": 0, "missing": missing}
    p = block.get("ptr")
    if not p:
        for off, length, text in strings:
            new = tr.get(text)
            if not new or new == text:
                continue
            enc = table.encode(new, missing)
            if len(enc) > length:
                report["too_long"] += 1
                continue
            buf[off:off + length] = enc + bytes([fill]) * (length - len(enc))
            report["written"] += 1
        return bytes(buf), report
    # pointers: the strings are laid again in the block's room and the pointers follow them. Strings
    # no found pointer reaches (the game's code may point at them) stay where they are.
    base, size, order = int(p.get("base", 0)), int(p.get("size", 4)), p.get("endian", "little")
    slots = _slots(p, data, block, table)
    pointed = {off: n for off, n, _ in strings}
    align = int(block.get("align") or 0) or (4 if all(o % 4 == 0 for o in pointed) else 2 if all(o % 2 == 0 for o in pointed) else 1)
    kept = [(o, o + n) for o, n, _ in _sequential(data, table, start, end)
            if o not in pointed and not any(q <= o < q + m for q, m in pointed.items())]
    gaps, cur = [], start
    for a, b in sorted(kept):
        if a > cur:
            gaps.append([cur, a])
        cur = max(cur, b)
    if cur < end:
        gaps.append([cur, end])
    for a, b in gaps:
        buf[a:b] = bytes([fill]) * (b - a)
    placed: dict[int, int] = {}
    seen: dict[bytes, int] = {}
    over = 0
    items = []
    for off, length, text in strings:
        new = tr.get(text) or text
        items.append((off, table.encode(new, missing) if new != text else bytes(data[off:off + length]), new != text))
    # the longest first: a text that is the end of a longer one is pointed into it (the game's own
    # trick for messages that share their end), so it takes no room of its own
    for off, enc, changed in sorted(items, key=lambda it: -len(it[1])):
        report["written"] += changed
        if enc in seen:
            placed[off] = seen[enc]
            continue
        host = next((at + len(h) - len(enc) for h, at in seen.items() if len(h) > len(enc) and h.endswith(enc)), None)
        if host is not None:
            placed[off] = seen[enc] = host
            continue
        for g in gaps:
            at = -(-g[0] // align) * align
            if at + len(enc) <= g[1]:
                buf[at:at + len(enc)] = enc
                placed[off] = seen[enc] = at
                g[0] = at + len(enc)
                break
        else:
            over += len(enc)
    if over:
        raise RuntimeError(f"النصوص الجديدة أطول من مكانها في {block.get('file', '')} (الكتلة {start:X}-{end:X}) بنحو {over} بايت "
                           f"(المكان {end - start} بايت): قصّر الترجمات أو وسّع نهاية الكتلة إن كان بعدها فراغ")
    for slot, v in zip(slots, _ptr_values(data, p, slots=slots)):
        new_off = placed.get(v - base)
        if new_off is not None:
            buf[slot:slot + size] = (new_off + base).to_bytes(size, order)
    return bytes(buf), report


# -------------------------------------------------------------------- blocks in a part of a big file
def block_window(block: dict) -> tuple[int, int]:
    """The bytes of its file a block needs (its strings and its pointers)."""
    lo, hi = int(block["start"]), int(block["end"])
    p = block.get("ptr")
    if p and p.get("window"):
        lo, hi = min(lo, int(p["window"][0])), max(hi, int(p["window"][1]))
    elif p:
        slots, size = _slots(p), int(p.get("size", 4))
        lo, hi = min(lo, min(slots)), max(hi, max(slots) + size)
    return lo, hi


def shift_block(block: dict, lo: int) -> dict:
    """The same block for the file's bytes from `lo` on (the pointers' values don't change: base moves)."""
    b = dict(block, start=int(block["start"]) - lo, end=int(block["end"]) - lo)
    p = block.get("ptr")
    if p:
        b["ptr"] = dict(p, start=int(p["start"]) - lo, base=int(p.get("base", 0)) + lo)
        if p.get("at"):
            b["ptr"]["at"] = [int(a) - lo for a in p["at"]]
        if p.get("window"):
            b["ptr"]["window"] = [int(p["window"][0]) - lo, int(p["window"][1]) - lo]
    return b


# -------------------------------------------------------------------- compressed parts (zlib, gzip)
STREAM_MAX = 64 << 20


def _is_zlib(b: bytes) -> bool:
    return len(b) >= 2 and b[0] & 0x0F == 8 and b[0] >> 4 <= 7 and (b[0] * 256 + b[1]) % 31 == 0


def xor32(data: bytes, add: int, mul: int) -> bytes:
    """A part hidden with a running 32-bit key (key = (key + add) * mul, each word XOR the key): the
    same call hides and shows it. Games that hide their code or tables this way (Silent Hill's 1ST
    files: add 0x01309125, mul 0x03A452F7) document it in their decompilations."""
    n = len(data) // 4 * 4
    words = np.frombuffer(bytes(data[:n]), "<u4")
    keys = np.empty(len(words), np.uint32)
    seed = 0
    for i in range(len(words)):
        seed = ((seed + add) * mul) & 0xFFFFFFFF
        keys[i] = seed
    return (words ^ keys).tobytes() + bytes(data[n:])


def _stream_kind(kind) -> tuple[str, dict]:
    if isinstance(kind, dict):
        return kind.get("kind", ""), kind
    return kind or "", {}


def unpack_stream(buf: bytes, kind="") -> tuple[bytes, int, object]:
    """The data of a part at the start of `buf`: zlib or gzip (kind "zlib"/"gzip" or found by its
    header), or a hidden part (kind {"kind": "xor32", "size", "add", "mul"}): (data, its size in the
    file, kind)."""
    import zlib
    name, st = _stream_kind(kind)
    if name == "xor32":
        size = int(st["size"])
        if len(buf) < size:
            raise ValueError("الجزء المموّه أطول من الملف")
        return xor32(buf[:size], int(st["add"]), int(st["mul"])), size, st
    kind = name or ("gzip" if bytes(buf[:3]) == b"\x1f\x8b\x08" else "zlib" if _is_zlib(bytes(buf[:2])) else "")
    if not kind:
        raise ValueError("لا يوجد جزء مضغوط (zlib/gzip) في هذا المكان")
    z = zlib.decompressobj(31 if kind == "gzip" else 15)
    data = z.decompress(buf, STREAM_MAX)
    if not z.eof:
        raise ValueError("الجزء المضغوط ناقص أو أكبر من 64MB")
    return data, len(buf) - len(z.unused_data), kind


def pack_stream(data: bytes, kind, room: int) -> bytes:
    """`data` compressed (or hidden) the same way, padded to the old part's size (the game reads it in place)."""
    import zlib
    name, st = _stream_kind(kind)
    if name == "xor32":
        if len(data) != room:
            raise RuntimeError("الجزء المموّه تغيّر حجمه")
        return xor32(data, int(st["add"]), int(st["mul"]))
    kind = name
    best = None
    for level in (9, 6, 1):
        z = zlib.compressobj(level, zlib.DEFLATED, 31 if kind == "gzip" else 15, 9)
        out = z.compress(data) + z.flush()
        best = out if best is None or len(out) < len(best) else best
    if len(best) > room:
        raise RuntimeError(f"النص المضغوط بعد التعريب ({len(best)} بايت) أكبر من مكانه ({room} بايت): قصّر الترجمات")
    return best + b"\0" * (room - len(best))


def find_streams(data: bytes, base: int = 0, limit: int = 300) -> list[dict]:
    """zlib and gzip streams that really unpack, with a taste of what is inside."""
    import zlib
    mv = memoryview(data)
    out, skip_to = [], 0
    for m in re.finditer(rb"\x1f\x8b\x08|[\x08\x18\x28\x38\x48\x58\x68\x78][\x01\x5e\x9c\xda]", data):
        i = m.start()
        if i < skip_to or (data[i] != 0x1F and not _is_zlib(data[i:i + 2])):
            continue
        try:  # a cheap look first: most matches are not streams
            zlib.decompressobj(31 if data[i] == 0x1F else 15).decompress(mv[i:i + 1024], 64)
            raw, csize, kind = unpack_stream(mv[i:i + STREAM_MAX], "")
        except (ValueError, zlib.error):
            continue
        if len(raw) < 16 or csize < 8:
            continue
        taste = re.findall(rb"[ -~]{4,}", raw[:4096])
        out.append({"offset": base + i, "csize": csize, "size": len(raw), "kind": kind,
                    "taste": b" | ".join(taste[:6]).decode("latin-1")[:160]})
        skip_to = i + csize
        if len(out) >= limit:
            break
    return out


def clean_stream(st: dict) -> dict:
    """A part as the page sends it: zlib/gzip at an offset, or xor32 with its size and key steps."""
    kind = st.get("kind")
    if kind == "xor32":
        return {"kind": "xor32", "offset": int(st["offset"]), "size": int(st["size"]),
                "add": int(st["add"]) & 0xFFFFFFFF, "mul": int(st["mul"]) & 0xFFFFFFFF}
    return {"kind": "gzip" if kind == "gzip" else "zlib", "offset": int(st["offset"])}


def stream_spec(name: str, st: dict | None) -> str:
    """'NAME', 'NAME#zlib@offset' or 'NAME#xor32@offset:size:add:mul' (hex)."""
    if not st:
        return name
    if st.get("kind") == "xor32":
        return f"{name}#xor32@{st['offset']}:{st['size']}:{st['add']:x}:{st['mul']:x}"
    return f"{name}#{st['kind']}@{st['offset']}"


def parse_spec(spec: str) -> tuple[str, dict | None]:
    path, _, part = str(spec or "").partition("#")
    path = path.upper().lstrip("/")
    if not part:
        return path, None
    kind, _, rest = part.partition("@")
    if kind == "xor32":
        off, size, add, mul = rest.split(":")
        return path, {"kind": "xor32", "offset": int(off), "size": int(size), "add": int(add, 16), "mul": int(mul, 16)}
    return path, {"kind": kind, "offset": int(rest)}


# -------------------------------------------------------------------- the project's tables
_current: dict = {}


def set_current(cfg: dict | None) -> None:
    """The open project's tables: {"tbl": text, "free": ranges, "blocks": [...]}"""
    global _current
    _current = dict(cfg or {})


def current() -> dict:
    return _current


def active() -> bool:
    return bool(_current.get("blocks"))


def fonts() -> list[dict]:
    return list(_current.get("fonts") or [])


def table(cfg: dict | None = None) -> Table:
    cfg = _current if cfg is None else cfg
    return Table.parse(cfg.get("tbl") or "ascii", cfg.get("free", ""))


def clean(cfg: dict) -> dict:
    """What the page sends, checked: a table that parses and blocks with whole numbers."""
    tbl = str(cfg.get("tbl") or "")[:400_000]
    free = str(cfg.get("free") or "")[:200]
    Table.parse(tbl or "ascii", free)
    blocks = []
    for b in (cfg.get("blocks") or [])[:500]:
        nb = {"file": str(b["file"]), "start": int(b["start"]), "end": int(b["end"]), "fill": int(b.get("fill", 0)) & 0xFF}
        if nb["end"] <= nb["start"]:
            raise ValueError(f"نهاية الكتلة قبل بدايتها في {nb['file']}")
        p = b.get("ptr")
        st = b.get("stream")
        if st:
            nb["stream"] = clean_stream(st)
        if b.get("align"):
            nb["align"] = max(1, min(16, int(b["align"])))
        if p:
            nb["ptr"] = {"start": int(p["start"]), "count": max(1, int(p["count"])), "size": 2 if int(p.get("size", 4)) == 2 else 4,
                         "endian": "big" if p.get("endian") == "big" else "little", "base": int(p.get("base", 0))}
            if p.get("window"):  # pointers gathered from the window each time (the at list is not kept)
                nb["ptr"]["window"] = [int(p["window"][0]), int(p["window"][1])]
                nb["ptr"]["count"] = int(p.get("count") or 1)
            elif p.get("at"):
                nb["ptr"]["at"] = [int(a) for a in p["at"][:50000]]
                nb["ptr"]["count"] = len(nb["ptr"]["at"])
        blocks.append(nb)
    from . import bitfont
    fonts = [bitfont.clean(g) for g in (cfg.get("fonts") or [])[:50]]
    out = {"tbl": tbl, "free": free, "blocks": blocks, "fonts": fonts}
    if cfg.get("codes"):  # the game's control codes in its texts (a pattern), kept in place by the Arabic shaping
        import re as _re
        _re.compile(str(cfg["codes"]))
        out["codes"] = str(cfg["codes"])[:300]
    al = cfg.get("align") or {}
    if al.get("right"):
        import re as _re
        out["align"] = {"right": True, "space": str(al.get("space") or "_")[:1], "space_w": max(1, int(al.get("space_w") or 6))}
        for k in ("newline", "zero"):
            if al.get(k):
                _re.compile(str(al[k]))  # refuses a broken pattern here, not while writing
                out["align"][k] = str(al[k])[:200]
    return out
