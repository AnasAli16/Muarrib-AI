"""Godot binary resources (RSRC): read a resource's properties and write changed values back.

Covers what Muarrib changes in a Godot game:
  * Translation / OptimizedTranslation (`.translation`, from csv or po import)
  * FontFile (`.fontdata`, Godot 4) whose `data` holds the font file itself

Every property is kept as its exact bytes, and only the ones Muarrib sets are encoded again, so a
value of a type this module only knows how to skip stays as it was. Format: Godot's
core/io/resource_format_binary.cpp (Godot 3: format 3, Godot 4: formats 4-6).
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

MAGIC = b"RSRC"
MAGIC_COMPRESSED = b"RSCC"

NIL, BOOL, INT, FLOAT, STRING = 1, 2, 3, 4, 5
VECTOR2, RECT2, VECTOR3, PLANE, QUAT, AABB, BASIS, TRANSFORM3D, TRANSFORM2D = 10, 11, 12, 13, 14, 15, 16, 17, 18
COLOR, NODE_PATH, RID, OBJECT, INPUT_EVENT, DICTIONARY, ARRAY = 20, 22, 23, 24, 25, 26, 30
P_BYTE, P_INT32, P_FLOAT32, P_STRING, P_VECTOR3, P_COLOR, P_VECTOR2 = 31, 32, 33, 34, 35, 36, 37
INT64, DOUBLE, CALLABLE, SIGNAL, STRING_NAME, VECTOR2I, RECT2I, VECTOR3I = 40, 41, 42, 43, 44, 45, 46, 47
P_INT64, P_FLOAT64, VECTOR4, VECTOR4I, PROJECTION = 48, 49, 50, 51, 52
P_VECTOR4 = 53

FLAG_UIDS = 2
FLAG_REAL_DOUBLE = 4
FLAG_SCRIPT_CLASS = 8


class ResError(Exception):
    pass


class _R:
    def __init__(self, data: bytes, pos: int = 0, real64: bool = False):
        self.d, self.p, self.real = data, pos, 8 if real64 else 4

    def u32(self) -> int:
        v = struct.unpack_from("<I", self.d, self.p)[0]
        self.p += 4
        return v

    def u64(self) -> int:
        v = struct.unpack_from("<Q", self.d, self.p)[0]
        self.p += 8
        return v

    def take(self, n: int) -> bytes:
        if self.p + n > len(self.d):
            raise ResError("نهاية الملف قبل وقتها")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def ustr(self) -> str:
        n = self.u32()
        return self.take(n).rstrip(b"\0").decode("utf-8", "replace") if n else ""

    def pad(self, n: int) -> None:
        extra = 4 - (n % 4)
        if extra < 4:
            self.p += extra


@dataclass
class Prop:
    name: str
    name_raw: bytes          # the name as stored (string-table index or inline)
    raw: bytes               # the value's exact bytes, type id included
    value: object = None     # decoded value for the types Muarrib reads


@dataclass
class Resource:
    data: bytes
    ver_major: int
    ver_format: int
    type: str
    real64: bool
    strings: list[str]
    main_offset: int         # where the main (last) resource's record starts
    main_type: str
    props: list[Prop] = field(default_factory=list)
    tail: bytes = b""        # bytes after the properties (the closing "RSRC")

    def get(self, name: str):
        p = next((p for p in self.props if p.name == name), None)
        return p.value if p else None

    def set(self, name: str, kind: int, value) -> None:
        """Replace a property's value (it must exist: new properties are not added)."""
        p = next((p for p in self.props if p.name == name), None)
        if p is None:
            raise ResError(f"لا توجد خاصية {name}")
        p.raw = encode(kind, value)
        p.value = value

    def drop(self, prefix: str) -> int:
        """Remove the properties whose name starts with prefix (a FontFile's "cache/" of glyphs
        drawn ahead of time: they point at glyph numbers, which merging fonts changes)."""
        n = len(self.props)
        self.props = [p for p in self.props if not p.name.startswith(prefix)]
        return n - len(self.props)

    def to_bytes(self) -> bytes:
        out = bytearray(self.data[:self.main_offset])
        out += _ustr_bytes(self.main_type)
        out += struct.pack("<I", len(self.props))
        for p in self.props:
            out += p.name_raw + p.raw
        out += self.tail
        return bytes(out)


def _ustr_bytes(s: str) -> bytes:
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<I", len(b)) + b


def encode(kind: int, value) -> bytes:
    if kind == P_BYTE:
        b = bytes(value)
        return struct.pack("<II", P_BYTE, len(b)) + b + b"\0" * ((4 - len(b) % 4) % 4)
    if kind == P_INT32:
        return struct.pack("<II", P_INT32, len(value)) + struct.pack(f"<{len(value)}i", *value)
    if kind in (STRING, STRING_NAME):
        return struct.pack("<I", kind) + _ustr_bytes(value)
    if kind == DICTIONARY:  # String -> String, as a Translation's messages
        out = bytearray(struct.pack("<II", DICTIONARY, len(value)))
        for k, v in value.items():
            out += encode(STRING, k) + encode(STRING, v)
        return bytes(out)
    raise ResError(f"لا أكتب هذا النوع بعد: {kind}")


def _value(r: _R, strings: list[str]):
    """Read one variant at r.p; returns its decoded value (None for the types only skipped)."""
    t = r.u32()
    real = r.real
    if t == NIL:
        return None
    if t in (BOOL, INT, RID):
        v = r.u32()
        return bool(v) if t == BOOL else struct.unpack("<i", struct.pack("<I", v))[0]
    if t == INT64:
        return struct.unpack("<q", r.take(8))[0]
    if t == FLOAT:
        return struct.unpack("<d" if real == 8 else "<f", r.take(real))[0]
    if t == DOUBLE:
        return struct.unpack("<d", r.take(8))[0]
    if t in (STRING, STRING_NAME):
        return r.ustr()
    sizes = {VECTOR2: 2 * real, RECT2: 4 * real, VECTOR3: 3 * real, PLANE: 4 * real, QUAT: 4 * real,
             AABB: 6 * real, BASIS: 9 * real, TRANSFORM3D: 12 * real, TRANSFORM2D: 6 * real,
             COLOR: 16, VECTOR2I: 8, RECT2I: 16, VECTOR3I: 12, VECTOR4: 4 * real, VECTOR4I: 16,
             PROJECTION: 16 * real}
    if t in sizes:
        r.take(sizes[t])
        return None
    if t == NODE_PATH:
        names = r.u32()
        subs = r.u32()
        absolute = subs & 0x80000000
        for _ in range(names + (subs & 0x7FFFFFFF)):
            _name(r, strings)
        return None
    if t == OBJECT:
        kind = r.u32()
        if kind == 1:
            r.ustr(), r.ustr()
        elif kind in (2, 3):
            r.u32()
        return None
    if t in (CALLABLE, SIGNAL, INPUT_EVENT):
        return None
    if t == DICTIONARY:
        n = r.u32() & 0x7FFFFFFF
        out = {}
        for _ in range(n):
            k = _value(r, strings)
            v = _value(r, strings)
            if isinstance(k, (str, int, float, bool)):
                out[k] = v
        return out
    if t == ARRAY:
        n = r.u32() & 0x7FFFFFFF
        return [_value(r, strings) for _ in range(n)]
    if t == P_BYTE:
        n = r.u32()
        b = r.take(n)
        r.pad(n)
        return b
    if t == P_INT32:
        n = r.u32()
        return list(struct.unpack(f"<{n}i", r.take(4 * n)))
    if t == P_STRING:
        n = r.u32()
        return [r.ustr() for _ in range(n)]
    per = {P_FLOAT32: 4, P_INT64: 8, P_FLOAT64: 8, P_VECTOR2: 2 * real, P_VECTOR3: 3 * real,
           P_COLOR: 16, P_VECTOR4: 4 * real}
    if t in per:
        n = r.u32()
        r.take(per[t] * n)
        return None
    raise ResError(f"نوع قيمة غير معروف في المورد: {t}")


def _name(r: _R, strings: list[str]) -> str:
    i = r.u32()
    if i & 0x80000000:
        return r.take(i & 0x7FFFFFFF).rstrip(b"\0").decode("utf-8", "replace")
    if i >= len(strings):
        raise ResError("فهرس اسم خارج الجدول")
    return strings[i]


def parse(data: bytes) -> Resource:
    if data[:4] == MAGIC_COMPRESSED:
        raise ResError("مورد مضغوط (RSCC): غير مدعوم بعد")
    if data[:4] != MAGIC:
        raise ResError("ليس مورد Godot ثنائياً")
    r = _R(data, 4)
    if r.u32():
        raise ResError("مورد big-endian غير مدعوم")
    real64 = bool(r.u32())
    ver_major, _ver_minor, ver_format = r.u32(), r.u32(), r.u32()
    rtype = r.ustr()
    r.u64()  # import metadata offset
    flags = 0
    if ver_format >= 4 or ver_major >= 4:
        flags = r.u32()
        r.u64()  # uid
        if flags & FLAG_SCRIPT_CLASS:
            r.ustr()
        real64 = real64 or bool(flags & FLAG_REAL_DOUBLE)
        r.take(11 * 4)
    else:
        r.take(14 * 4)
    r.real = 8 if real64 else 4
    strings = [r.ustr() for _ in range(r.u32())]
    for _ in range(r.u32()):  # external resources
        r.ustr(), r.ustr()
        if flags & FLAG_UIDS:
            r.u64()
    internal = []
    for _ in range(r.u32()):
        r.ustr()
        internal.append(r.u64())
    if not internal:
        raise ResError("مورد بلا محتوى")
    main = internal[-1]
    r.p = main
    main_type = r.ustr()
    props = []
    for _ in range(r.u32()):
        n0 = r.p
        name = _name(r, strings)
        v0 = r.p
        value = _value(r, strings)
        props.append(Prop(name, data[n0:v0], data[v0:r.p], value))
    return Resource(data, ver_major, ver_format, rtype, real64, strings, main, main_type, props, data[r.p:])


# ---- Translations -----------------------------------------------------------------------------

def is_translation(res: Resource) -> bool:
    return res.main_type in ("Translation", "OptimizedTranslation", "PHashTranslation")


def _smaz_rcb() -> list[bytes]:
    return [s.encode("latin-1") for s in _SMAZ_RCB]


def smaz_decompress(b: bytes) -> bytes:
    rcb = _smaz_rcb()
    out = bytearray()
    i = 0
    while i < len(b):
        c = b[i]
        if c == 254:
            out.append(b[i + 1])
            i += 2
        elif c == 255:
            n = b[i + 1] + 1
            out += b[i + 2:i + 2 + n]
            i += 2 + n
        else:
            out += rcb[c]
            i += 1
    return bytes(out)


@dataclass
class Message:
    """One message of a translation. key: the source text for a plain Translation; for an
    optimized one the keys are only hashes, so key is the bucket slot (bucket index, element)."""
    key: object
    text: str


def _optimized_elems(res: Resource):
    """(slot, element index into bucket_table) for every message, in table order."""
    ht = res.get("hash_table") or []
    bt = res.get("bucket_table") or []
    seen = set()
    for h in ht:
        if h == -1:
            continue
        p = h & 0xFFFFFFFF
        if p in seen:
            continue
        seen.add(p)
        size = bt[p]
        for i in range(size):
            yield p, p + 2 + 4 * i


def messages(res: Resource) -> list[Message]:
    if res.main_type == "Translation":
        msgs = res.get("messages") or {}
        return [Message(k, v if isinstance(v, str) else "") for k, v in msgs.items()]
    bt = res.get("bucket_table") or []
    strings = res.get("strings") or b""
    out = []
    for p, e in _optimized_elems(res):
        off, comp, uncomp = bt[e + 1], bt[e + 2], bt[e + 3]
        raw = strings[off:off + comp]
        if comp != uncomp:
            raw = smaz_decompress(raw)
        out.append(Message((p, e), raw.split(b"\0", 1)[0].decode("utf-8", "replace")))
    return out


def set_messages(res: Resource, texts: dict) -> int:
    """Put texts ({message key: new text}) into the translation; returns how many changed.
    An optimized translation keeps its hash tables: only the strings and their offsets change,
    and every string is stored plainly (Godot reads it so when its two sizes are equal)."""
    if res.main_type == "Translation":
        msgs = dict(res.get("messages") or {})
        n = 0
        for k in msgs:
            if k in texts:
                msgs[k] = texts[k]
                n += 1
        res.set("messages", DICTIONARY, msgs)
        return n
    bt = list(res.get("bucket_table") or [])
    old = res.get("strings") or b""
    new = bytearray()
    n = 0
    for p, e in _optimized_elems(res):
        key = (p, e)
        if key in texts:
            raw = texts[key].encode("utf-8") + b"\0"
            n += 1
        else:
            raw = old[bt[e + 1]:bt[e + 1] + bt[e + 2]]
            if bt[e + 2] != bt[e + 3]:
                raw = smaz_decompress(raw).split(b"\0", 1)[0] + b"\0"
        bt[e + 1], bt[e + 2], bt[e + 3] = len(new), len(raw), len(raw)
        new += raw
    res.set("bucket_table", P_INT32, bt)
    res.set("strings", P_BYTE, bytes(new))
    return n


def locale(res: Resource) -> str:
    return res.get("locale") or ""


# ---- Writing new resources (tests; a translation Muarrib makes itself) -------------------------

def build(rtype: str, props: list[tuple[str, int, object]]) -> bytes:
    """A Godot 4 binary resource (format 5) with one resource of type rtype."""
    names = [n for n, _k, _v in props]
    out = bytearray(MAGIC + struct.pack("<5I", 0, 0, 4, 1, 5))
    out += _ustr_bytes(rtype) + struct.pack("<QIQ", 0, 0, 0) + b"\0" * 44
    out += struct.pack("<I", len(names)) + b"".join(_ustr_bytes(n) for n in names)
    out += struct.pack("<I", 0)  # external resources
    path = _ustr_bytes("local://1")
    offset = len(out) + 4 + len(path) + 8
    out += struct.pack("<I", 1) + path + struct.pack("<Q", offset)
    out += _ustr_bytes(rtype) + struct.pack("<I", len(props))
    for i, (_n, kind, value) in enumerate(props):
        out += struct.pack("<I", i) + encode(kind, value)
    return bytes(out + MAGIC)


def _hash(d: int, s: bytes) -> int:
    if d == 0:
        d = 0x1000193
    for c in s:
        d = ((d * 0x1000193) & 0xFFFFFFFF) ^ c
    return d


def optimized(loc: str, msgs: dict[str, str]) -> bytes:
    """An OptimizedTranslation as Godot's generate() makes it (strings stored plainly)."""
    keys = list(msgs)
    size = 1 << max(1, (len(keys) - 1).bit_length())
    buckets: list[list[tuple[int, bytes]]] = [[] for _ in range(size)]
    strings = bytearray()
    comp = []
    for i, k in enumerate(keys):
        kb = k.encode("utf-8")
        buckets[_hash(0, kb) % size].append((i, kb))
        raw = msgs[k].encode("utf-8") + b"\0"
        comp.append((len(strings), len(raw)))
        strings += raw
    ht, bt = [], []
    for b in buckets:
        if not b:
            ht.append(-1)
            continue
        d = 1
        while True:
            t = {}
            for i, kb in b:
                s = _hash(d, kb)
                if s in t:
                    break
                t[s] = i
            else:
                break
            d += 1
        ht.append(len(bt))
        bt += [len(t), d]
        for s, i in t.items():
            bt += [s, comp[i][0], comp[i][1], comp[i][1]]
    as_int = [struct.unpack("<i", struct.pack("<I", v & 0xFFFFFFFF))[0] for v in bt]
    return build("OptimizedTranslation", [("locale", STRING, loc), ("hash_table", P_INT32, ht),
                                          ("bucket_table", P_INT32, as_int), ("strings", P_BYTE, bytes(strings))])


def lookup(res: Resource, key: str) -> str | None:
    """What Godot shows for key (OptimizedTranslation::get_message)."""
    if res.main_type == "Translation":
        return (res.get("messages") or {}).get(key)
    ht = res.get("hash_table") or []
    bt = res.get("bucket_table") or []
    kb = key.encode("utf-8")
    h = _hash(0, kb)
    p = ht[h % len(ht)]
    if p == -1:
        return None
    size, func = bt[p], bt[p + 1] & 0xFFFFFFFF
    h = _hash(func, kb)
    strings = res.get("strings") or b""
    for i in range(size):
        e = p + 2 + 4 * i
        if bt[e] & 0xFFFFFFFF == h:
            raw = strings[bt[e + 1]:bt[e + 1] + bt[e + 2]]
            if bt[e + 2] != bt[e + 3]:
                raw = smaz_decompress(raw)
            return raw.split(b"\0", 1)[0].decode("utf-8")
    return None


# Godot's thirdparty/misc/smaz.c reverse codebook (BSD, Salvatore Sanfilippo)
_SMAZ_RCB = [
    ' ',
    'the',
    'e',
    't',
    'a',
    'of',
    'o',
    'and',
    'i',
    'n',
    's',
    'e ',
    'r',
    ' th',
    ' t',
    'in',
    'he',
    'th',
    'h',
    'he ',
    'to',
    '\r\n',
    'l',
    's ',
    'd',
    ' a',
    'an',
    'er',
    'c',
    ' o',
    'd ',
    'on',
    ' of',
    're',
    'of ',
    't ',
    ', ',
    'is',
    'u',
    'at',
    '   ',
    'n ',
    'or',
    'which',
    'f',
    'm',
    'as',
    'it',
    'that',
    '\n',
    'was',
    'en',
    '  ',
    ' w',
    'es',
    ' an',
    ' i',
    '\r',
    'f ',
    'g',
    'p',
    'nd',
    ' s',
    'nd ',
    'ed ',
    'w',
    'ed',
    'http://',
    'for',
    'te',
    'ing',
    'y ',
    'The',
    ' c',
    'ti',
    'r ',
    'his',
    'st',
    ' in',
    'ar',
    'nt',
    ',',
    ' to',
    'y',
    'ng',
    ' h',
    'with',
    'le',
    'al',
    'to ',
    'b',
    'ou',
    'be',
    'were',
    ' b',
    'se',
    'o ',
    'ent',
    'ha',
    'ng ',
    'their',
    '"',
    'hi',
    'from',
    ' f',
    'in ',
    'de',
    'ion',
    'me',
    'v',
    '.',
    've',
    'all',
    're ',
    'ri',
    'ro',
    'is ',
    'co',
    'f t',
    'are',
    'ea',
    '. ',
    'her',
    ' m',
    'er ',
    ' p',
    'es ',
    'by',
    'they',
    'di',
    'ra',
    'ic',
    'not',
    's, ',
    'd t',
    'at ',
    'ce',
    'la',
    'h ',
    'ne',
    'as ',
    'tio',
    'on ',
    'n t',
    'io',
    'we',
    ' a ',
    'om',
    ', a',
    's o',
    'ur',
    'li',
    'll',
    'ch',
    'had',
    'this',
    'e t',
    'g ',
    'e\r\n',
    ' wh',
    'ere',
    ' co',
    'e o',
    'a ',
    'us',
    ' d',
    'ss',
    '\n\r\n',
    '\r\n\r',
    '="',
    ' be',
    ' e',
    's a',
    'ma',
    'one',
    't t',
    'or ',
    'but',
    'el',
    'so',
    'l ',
    'e s',
    's,',
    'no',
    'ter',
    ' wa',
    'iv',
    'ho',
    'e a',
    ' r',
    'hat',
    's t',
    'ns',
    'ch ',
    'wh',
    'tr',
    'ut',
    '/',
    'have',
    'ly ',
    'ta',
    ' ha',
    ' on',
    'tha',
    '-',
    ' l',
    'ati',
    'en ',
    'pe',
    ' re',
    'there',
    'ass',
    'si',
    ' fo',
    'wa',
    'ec',
    'our',
    'who',
    'its',
    'z',
    'fo',
    'rs',
    '>',
    'ot',
    'un',
    '<',
    'im',
    'th ',
    'nc',
    'ate',
    '><',
    'ver',
    'ad',
    ' we',
    'ly',
    'ee',
    ' n',
    'id',
    ' cl',
    'ac',
    'il',
    '</',
    'rt',
    ' wi',
    'div',
    'e, ',
    ' it',
    'whi',
    ' ma',
    'ge',
    'x',
    'e c',
    'men',
    '.com',
]
