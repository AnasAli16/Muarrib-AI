"""Read Ren'Py's packed files without running any game code.

- RPA archives (RPA-3.0 / RPA-2.0): the index is a zlib-compressed pickle of
  {path: [(offset, length, prefix)]}, offsets XOR-ed with a key in RPA-3.0.
- Compiled scripts (.rpyc): "RENPY RPC2" + a slot table; slot 1 is a zlib-compressed pickle of
  (data, [statements]) made of Ren'Py's own classes.

Both are pickles, which can run code when loaded normally. Here every class is replaced by an
inert stand-in (`Node`) that only keeps its name and fields, so nothing from the game executes.
"""
from __future__ import annotations

import io
import pickle
import struct
import zlib
from pathlib import Path


class Node:
    """An inert stand-in for any Ren'Py class found in a pickle: its class name and its fields."""
    _cls = "?"

    def __init__(self, *args, **kw):
        self._args = args

    def __setstate__(self, state):
        if isinstance(state, tuple) and len(state) == 2:  # (dict, slots)
            d, slots = state
            state = {**(d or {}), **(slots or {})}
        if isinstance(state, dict):
            self.__dict__.update(state)
        else:
            self.__dict__["_state"] = state

    def get(self, name, default=None):
        return self.__dict__.get(name, default)

    def __repr__(self):
        return f"<{self._cls}>"

    # Ren'Py pickles some nodes as list/str subclasses: keep their content usable
    def __iter__(self):
        return iter(self.__dict__.get("_items", []))


class _ListNode(list):
    _cls = "?"

    def __setstate__(self, state):
        if isinstance(state, dict):
            self.__dict__.update(state)


class _DictNode(dict):
    _cls = "?"

    def __setstate__(self, state):
        if isinstance(state, dict):
            self.__dict__.update(state)


class _DefaultDict(dict):
    """collections.defaultdict without its factory (the factory would be game code)."""

    def __init__(self, *args, **kw):
        super().__init__()


class _SetNode(set):
    _cls = "?"

    def __setstate__(self, state):
        if isinstance(state, dict):
            self.__dict__.update(state)


class _StrNode(str):
    _cls = "?"

    def __new__(cls, s="", *extra, **kw):  # PyExpr(code, filename, linenumber, py, ...)
        obj = super().__new__(cls, s)
        obj.__dict__["_extra"] = extra
        return obj

    def __setstate__(self, state):
        if isinstance(state, dict):
            self.__dict__.update(state)


_LIST_LIKE = {"renpy.ast.ParameterInfo", "renpy.parameter.ParameterInfo", "renpy.ast.ArgumentInfo",
              "renpy.parameter.ArgumentInfo", "renpy.revertable.RevertableList", "renpy.python.RevertableList"}
_STR_LIKE = {"renpy.ast.PyExpr", "renpy.astsupport.PyExpr"}
_SAFE_BUILTINS = {"set", "frozenset", "list", "dict", "tuple", "str", "int", "float", "bool", "bytes",
                  "complex", "slice", "object", "bytearray"}
_classes: dict[str, type] = {}


def _stub(module: str, name: str) -> type:
    full = f"{module}.{name}"
    if full not in _classes:
        if full in _STR_LIKE:
            base = _StrNode
        elif full in _LIST_LIKE or name.startswith("Revertable") and "List" in name:
            base = _ListNode
        elif "Dict" in name:
            base = _DictNode
        elif name.endswith("Set"):
            base = _SetNode
        else:
            base = Node
        _classes[full] = type(name, (base,), {"_cls": full})
    return _classes[full]


class _Unpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if module in ("builtins", "__builtin__") and name in _SAFE_BUILTINS:
            return getattr(__import__("builtins"), name)
        if module == "collections" and name in ("OrderedDict", "defaultdict"):
            return dict if name == "OrderedDict" else _DefaultDict
        if module == "copy_reg" and name == "_reconstructor" or module == "copyreg" and name == "_reconstructor":
            return _reconstructor
        return _stub(module, name)


def _reconstructor(cls, base, state):
    obj = object.__new__(cls) if not issubclass(cls, (list, str)) else cls.__new__(cls)
    if state is not None and isinstance(obj, (str, list)) and not isinstance(obj, (_StrNode, _ListNode)):
        return cls(state)
    return obj


def safe_loads(data: bytes):
    up = _Unpickler(io.BytesIO(data), encoding="utf-8", errors="surrogateescape")
    return up.load()


# ---------------------------------------------------------------------------------------- RPA
class Archive:
    """A Ren'Py .rpa archive, read lazily (the files are often several GB)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            head = f.readline().decode("latin-1").split()
            if not head or head[0] not in ("RPA-3.0", "RPA-2.0"):
                raise ValueError(f"ليس أرشيف Ren'Py معروفاً: {self.path.name}")
            offset = int(head[1], 16)
            key = 0
            if head[0] == "RPA-3.0":
                for part in head[2:]:
                    key ^= int(part, 16)
            f.seek(offset)
            raw = safe_loads(zlib.decompress(f.read()))
        self.index: dict[str, tuple[int, int, bytes]] = {}
        for name, parts in raw.items():
            o, ln, *rest = parts[0]
            prefix = rest[0] if rest else b""
            if isinstance(prefix, str):
                prefix = prefix.encode("latin-1")
            self.index[str(name).replace("\\", "/")] = (o ^ key, ln ^ key, prefix or b"")

    def names(self) -> list[str]:
        return list(self.index)

    def read(self, name: str) -> bytes:
        o, ln, prefix = self.index[name]
        with open(self.path, "rb") as f:
            f.seek(o)
            return prefix + f.read(ln - len(prefix))


class GameFiles:
    """Every file of game/: loose files override archived ones (as in Ren'Py itself)."""

    def __init__(self, game_dir: Path):
        self.dir = Path(game_dir)
        self.archives = [Archive(p) for p in sorted(self.dir.glob("*.rpa"))]
        self._where: dict[str, Archive | None] = {}
        for a in self.archives:
            for n in a.names():
                self._where.setdefault(n, a)
        for p in self.dir.rglob("*"):
            if p.is_file() and p.suffix != ".rpa":
                self._where[p.relative_to(self.dir).as_posix()] = None

    def names(self) -> list[str]:
        return list(self._where)

    def read(self, name: str) -> bytes:
        a = self._where[name]
        return (self.dir / name).read_bytes() if a is None else a.read(name)


# ---------------------------------------------------------------------------------------- RPYC
def load_rpyc(data: bytes) -> list:
    """The top-level statements of a compiled script. Like Ren'Py, slot 2 first: the script after
    its static transforms, where every dialogue line sits in a `translate None <id>` block with
    the identifier translations use (English-original games have no other source for it)."""
    if data.startswith(b"RENPY RPC2"):
        pos, slots = 10, {}
        while True:
            slot, start, length = struct.unpack("<III", data[pos:pos + 12])
            if slot == 0:
                break
            slots[slot] = data[start:start + length]
            pos += 12
        for n in (2, 1):
            if n in slots:
                try:
                    _, stmts = safe_loads(zlib.decompress(slots[n]))
                    return stmts
                except Exception:  # noqa: BLE001 - a damaged slot 2: Ren'Py falls back to 1 too
                    if n == 1:
                        raise
        raise ValueError("compiled script without data")
    else:  # very old Ren'Py: the whole file is the compressed pickle
        payload = data
    _, stmts = safe_loads(zlib.decompress(payload))
    return stmts


def walk(stmts):
    """Every statement, depth first, including those inside blocks (labels, menus, ifs, translates)."""
    stack = list(reversed(list(stmts or [])))
    while stack:
        n = stack.pop()
        if not isinstance(n, Node):
            continue
        yield n
        kids = []
        block = n.get("block")
        if isinstance(block, list):
            kids += block
        if isinstance(n.get("code_block"), list):  # user statements with a block
            kids += n.get("code_block")
        for entry in list(n.get("entries") or []) + list(n.get("items") or []):  # if/elif/else, menu items
            if isinstance(entry, (tuple, list)):
                for part in entry:
                    if isinstance(part, list):
                        kids += part
        stack += reversed(kids)


# ---- translation ids for scripts compiled without them (Ren'Py 6 / 7) --------------------------
# Ren'Py 8 keeps each dialogue line's translation id in the .rpyc (slot 2). Older versions compute
# it while loading (renpy/translation.py, Restructurer): the md5 of the statement's code, after the
# name of the last label. This repeats that computation on the inert statements.

def _say_string(s: str) -> str:
    """renpy.translation.encode_say_string"""
    import re
    s = s.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
    s = re.sub(r"(?<= ) ", "\\\\ ", s)
    return '"' + s + '"'


def say_code(n: Node) -> str:
    """Say.get_code (Ren'Py 6.99 - 7)."""
    rv = []
    if n.get("who"):
        rv.append(str(n.get("who")))
    if n.get("attributes") is not None:
        rv += [str(a) for a in n.get("attributes")]
    if n.get("temporary_attributes"):
        rv.append("@")
        rv += [str(a) for a in n.get("temporary_attributes")]
    rv.append(_say_string(n.get("what") or ""))
    if n.get("interact", True) is False:
        rv.append("nointeract")
    if n.get("with_"):
        rv += ["with", str(n.get("with_"))]
    return " ".join(rv)


def _child_blocks(n: Node) -> list[list]:
    """The statement lists inside a node, as its restructure() visits them."""
    cls = n._cls
    if cls.endswith(".Translate"):
        return []
    if cls.endswith(".Menu"):
        return [e[2] for e in (n.get("items") or []) if isinstance(e, (tuple, list)) and len(e) > 2
                and isinstance(e[2], list)]
    if cls.endswith(".If"):
        return [e[1] for e in (n.get("entries") or []) if isinstance(e, (tuple, list)) and len(e) > 1
                and isinstance(e[1], list)]
    out = []
    if isinstance(n.get("block"), list):
        out.append(n.get("block"))
    if isinstance(n.get("code_block"), list):
        out.append(n.get("code_block"))
    return out


def compute_translates(stmts, taken: set[str] | None = None) -> list[tuple[str, list]]:
    """[(identifier, statements)] of a script's dialogue, as Ren'Py 6/7 names them at load time.
    taken: identifiers of scripts loaded before this one (Ren'Py adds _1, _2 on a clash)."""
    import hashlib
    taken = taken if taken is not None else set()
    out: list[tuple[str, list]] = []
    state = {"label": None}

    def make(group):
        md5 = hashlib.md5()
        for i in group:
            code = say_code(i) if i._cls.endswith(".Say") else str(i.get("line") or "")
            md5.update(code.encode("utf-8") + b"\r\n")
        base = (state["label"] + "_" if state["label"] else "") + md5.hexdigest()[:8]
        ident, k = base, 0
        while ident in taken:
            k += 1
            ident = f"{base}_{k}"
        taken.add(ident)
        out.append((ident, list(group)))

    def callback(children):
        group = []
        for i in children:
            if not isinstance(i, Node):
                continue
            if i._cls.endswith(".Label") and not i.get("hide") and isinstance(i.get("name"), str):
                state["label"] = i.get("name")
            for b in _child_blocks(i):
                callback(b)
            if i._cls.endswith(".Say"):
                group.append(i)
                make(group)
                group = []
            elif i.get("translatable"):
                group.append(i)
            elif group:
                make(group)
                group = []
        if group:
            make(group)

    callback(list(stmts or []))
    return out
