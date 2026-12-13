"""The translation editor's logic: filtering the project's lines, find and replace, undo/redo.

Every change goes through `Editor.change`, which records the lines before and after so the session
can undo it exactly (text and status).
"""
from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass
from dataclasses import field as dc_field

from .cache import TranslationCache

STATUSES = ("untranslated", "translated", "reviewed", "copied", "needs_review")
SORTS = ("order", "src", "ar", "status", "updated", "length")


@lru_cache(maxsize=400_000)  # a 50k-line game: the first search folds every line, the next ones are instant
def _norm(s: str) -> str:
    """Arabic-tolerant search: letter shapes, hamza seats, taa marbuta, tashkeel, case."""
    from .assistant import fold
    return fold(s).lower()


def matcher(query: str, regex: bool = False, case: bool = False):
    """A function text -> bool for the editor's search box (None when the query is empty)."""
    q = query or ""
    if not q.strip():
        return None
    if regex:
        try:
            rx = re.compile(q, 0 if case else re.IGNORECASE)
        except re.error as e:
            raise ValueError(f"تعبير Regex غير صالح: {e}") from e
        return lambda s: bool(rx.search(s or ""))
    if case:
        return lambda s: q in (s or "")
    nq = _norm(q)
    if not nq:  # punctuation only: plain search
        return lambda s: q.lower() in (s or "").lower()
    return lambda s: nq in _norm(s or "") or q.lower() in (s or "").lower()


@dataclass
class Query:
    text: str = ""
    field: str = "both"          # both | src | ar
    regex: bool = False
    case: bool = False
    status: list[str] = dc_field(default_factory=list)  # empty = every status
    speaker: str = ""
    has_note: bool = False
    sort: str = "order"
    desc: bool = False
    start: int = 0               # line numbers (the # column, the game's order), 0 = no bound
    end: int = 0


def filter_rows(lines, q: Query, speakers: dict[str, str] | None = None) -> list[dict]:
    """lines: TranslationCache.lines(). Returns matching rows as dicts, numbered in the game's order."""
    m = matcher(q.text, q.regex, q.case)
    statuses = set(q.status or [])
    out = []
    for i, (src, ar, st, note, updated, seq) in enumerate(lines):
        if (q.start and i + 1 < q.start) or (q.end and i + 1 > q.end):
            continue
        ar = ar or ""
        if statuses and st not in statuses:
            continue
        if q.has_note and not note:
            continue
        who = (speakers or {}).get(src, "")
        if q.speaker and who != q.speaker:
            continue
        if m:
            hit = (q.field in ("both", "src") and m(src)) or (q.field in ("both", "ar") and m(ar))
            if not hit:
                continue
        out.append({"n": i + 1, "src": src, "ar": ar, "status": st, "note": note, "updated": updated,
                    "speaker": who})
    key = {"src": lambda r: r["src"].lower(), "ar": lambda r: r["ar"], "status": lambda r: STATUSES.index(r["status"]),
           "updated": lambda r: r["updated"], "length": lambda r: len(r["src"])}.get(q.sort)
    if key:
        out.sort(key=key, reverse=q.desc)
    elif q.desc:
        out.reverse()
    return out


def replace_preview(lines, find: str, repl: str, regex: bool = False, case: bool = False,
                    include_reviewed: bool = False, only: set[str] | None = None) -> list[dict]:
    """What «find and replace» in the translations would change: [{src, before, after}]."""
    if not find:
        return []
    flags = 0 if case else re.IGNORECASE
    try:
        rx = re.compile(find if regex else re.escape(find), flags)
    except re.error as e:
        raise ValueError(f"تعبير Regex غير صالح: {e}") from e
    out = []
    for src, ar, st, *_ in lines:
        if not ar or (st == "reviewed" and not include_reviewed) or (only is not None and src not in only):
            continue
        try:
            new = rx.sub(repl if regex else repl.replace("\\", "\\\\"), ar)
        except re.error as e:
            raise ValueError(f"نص الاستبدال غير صالح: {e}") from e
        if new != ar:
            out.append({"src": src, "before": ar, "after": new})
    return out


class Editor:
    """Changes to one project's lines, with an undo history for the session."""

    def __init__(self, cache_factory, limit: int = 200):
        self._cache = cache_factory  # () -> TranslationCache (the open project's)
        self.undo_stack: list[dict] = []
        self.redo_stack: list[dict] = []
        self.limit = limit

    def change(self, label: str, srcs: list[str], fn) -> int:
        """Run fn(cache) on the lines `srcs`, recording them before and after for undo."""
        srcs = list(dict.fromkeys(srcs))
        tc: TranslationCache = self._cache()
        try:
            before = tc.snapshot(srcs)
            fn(tc)
            after = tc.snapshot(srcs)
        finally:
            tc.close()
        changed = {s for s in srcs if before[s] != after[s]}
        if changed:
            self.undo_stack.append({"label": label, "before": {s: before[s] for s in changed},
                                    "after": {s: after[s] for s in changed}})
            del self.undo_stack[:-self.limit]
            self.redo_stack.clear()
        return len(changed)

    def _swap(self, src_stack, dst_stack, side) -> dict | None:
        if not src_stack:
            return None
        op = src_stack.pop()
        tc = self._cache()
        try:
            tc.restore(op[side])
        finally:
            tc.close()
        dst_stack.append(op)
        return op

    def undo(self) -> dict | None:
        return self._swap(self.undo_stack, self.redo_stack, "before")

    def redo(self) -> dict | None:
        return self._swap(self.redo_stack, self.undo_stack, "after")

    def state(self) -> dict:
        return {"undo": self.undo_stack[-1]["label"] if self.undo_stack else "",
                "redo": self.redo_stack[-1]["label"] if self.redo_stack else ""}
