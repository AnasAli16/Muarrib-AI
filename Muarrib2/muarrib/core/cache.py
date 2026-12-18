"""Per-game SQLite translation cache (compatible with FLTAH's schema: original_text -> translated_text)."""
from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parents[2] / "cache"


def _safe_name(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_") or "default"


# While a project is open, every TranslationCache(name) opens that project's database
# (service.open_project sets this), so engines, the translator and the assistant need no change.
_RESOLVER = None


def set_resolver(fn) -> None:
    global _RESOLVER
    _RESOLVER = fn


# A quality check for every translation written (service sets it with the open project's glossary):
# checker(src, ar, source) -> True when the line has a warning; such a line is written as
# «needs_review» instead of «translated» / «copied».
_CHECKER = None  # (database path, fn): only that project's database is checked


def set_checker(fn, path=None) -> None:
    global _CHECKER
    _CHECKER = (Path(path).resolve(), fn) if fn and path else None


class TranslationCache:
    def __init__(self, game_name: str = "", cache_dir: Path = CACHE_DIR, path: Path | str | None = None):
        if path is None and _RESOLVER is not None:
            path = _RESOLVER(game_name)
        if path is not None:  # a project's own database (projects/<id>/translations.db)
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
        else:
            cache_dir.mkdir(parents=True, exist_ok=True)
            self.path = cache_dir / f"{_safe_name(game_name)}_cache.db"
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS translations "
            "(original_text TEXT PRIMARY KEY, translated_text TEXT) WITHOUT ROWID"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS line_status (original_text TEXT PRIMARY KEY, status TEXT, "
            "note TEXT DEFAULT '', updated TEXT DEFAULT '', by TEXT DEFAULT '') WITHOUT ROWID")
        self._db.execute("CREATE TABLE IF NOT EXISTS line_order (original_text TEXT PRIMARY KEY, seq INTEGER)"
                         " WITHOUT ROWID")
        # every change of a translation: what it was, what it became, who made it (user, a provider,
        # a tool, the shared sheet...) and when; the line panel shows it and can put a version back
        self._db.execute("CREATE TABLE IF NOT EXISTS line_history (original_text TEXT, old_text TEXT, new_text TEXT, "
                         "by TEXT DEFAULT '', at TEXT DEFAULT '')")
        self._db.execute("CREATE INDEX IF NOT EXISTS line_history_src ON line_history (original_text)")
        self._db.commit()

    def get(self, text: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT translated_text FROM translations WHERE original_text=?", (text,)
            ).fetchone()
        return row[0] if row else None

    def get_many(self, texts: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        with self._lock:
            for i in range(0, len(texts), 500):
                chunk = texts[i:i + 500]
                q = ",".join("?" * len(chunk))
                for o, t in self._db.execute(
                    f"SELECT original_text, translated_text FROM translations WHERE original_text IN ({q})", chunk
                ):
                    out[o] = t
        return out

    def put_many(self, pairs: dict[str, str]) -> None:
        """The old write (engines, translator): always writes; the status follows the text."""
        self.set_lines(pairs, source="", force=True)

    # ------------------------------------------------------------------ line statuses
    # untranslated / translated / reviewed (locked) / copied (translation == original) / needs_review.
    # A line with no row here gets its status from its text (old caches keep working).
    def set_lines(self, pairs: dict[str, str], source: str = "", force: bool = False,
                  status: str | None = None) -> dict[str, str]:
        """Every write of translations goes here. A reviewed line is left as it is unless `force`
        (a reviewed line that keeps its text stays reviewed even then). Returns what was written."""
        if not pairs:
            return {}
        import datetime
        now = datetime.datetime.now().isoformat(timespec="seconds")
        written: dict[str, str] = {}
        with self._lock:
            old = {}
            items = list(pairs.items())
            for i in range(0, len(items), 500):
                chunk = [k for k, _ in items[i:i + 500]]
                q = ",".join("?" * len(chunk))
                for o, t, st in self._db.execute(
                        f"SELECT s.original_text, t.translated_text, s.status FROM line_status s "
                        f"LEFT JOIN translations t ON t.original_text = s.original_text "
                        f"WHERE s.original_text IN ({q})", chunk):
                    old[o] = (t, st)
            rows, stat, hist = [], [], []
            check = _CHECKER[1] if _CHECKER is not None and _CHECKER[0] == self.path.resolve() else None
            for src, ar in items:
                ar = "" if ar is None else str(ar)
                prev_text, prev_status = old.get(src, (None, None))
                if prev_status == "reviewed" and not force:
                    continue
                if status:
                    st = status
                elif prev_status == "reviewed" and prev_text == ar:
                    st = "reviewed"
                elif not ar.strip():
                    st = "untranslated"
                elif ar.strip() == src.strip():
                    st = "copied"
                else:
                    st = "translated"
                if st in ("translated", "copied") and not status and check is not None:
                    try:
                        if check(src, ar, source):
                            st = "needs_review"
                    except Exception:  # noqa: BLE001 - a check that fails never blocks writing
                        pass
                rows.append((src, ar))
                stat.append((src, st, now, source))
                written[src] = ar
                if (prev_text or "") != ar:
                    hist.append((src, prev_text or "", ar, source or "", now))
            self._db.executemany("INSERT OR REPLACE INTO translations VALUES (?, ?)", rows)
            self._db.executemany("INSERT INTO line_history VALUES (?, ?, ?, ?, ?)", hist)
            self._db.executemany(
                "INSERT INTO line_status (original_text, status, updated, by) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(original_text) DO UPDATE SET status=excluded.status, updated=excluded.updated, "
                "by=excluded.by", stat)
            self._db.commit()
        return written

    def has_order(self) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM line_order LIMIT 1").fetchone() is not None

    def with_status(self, texts: list[str], status: str) -> set[str]:
        """Which of `texts` have this explicit status (e.g. the reviewed, locked ones)."""
        out: set[str] = set()
        with self._lock:
            for i in range(0, len(texts), 500):
                chunk = texts[i:i + 500]
                q = ",".join("?" * len(chunk))
                out.update(r[0] for r in self._db.execute(
                    f"SELECT original_text FROM line_status WHERE status=? AND original_text IN ({q})",
                    [status, *chunk]))
        return out

    def snapshot(self, texts: list[str]) -> dict[str, tuple[str | None, str | None]]:
        """{text: (translation or None, explicit status or None)}, to undo a change exactly."""
        out = {t: (None, None) for t in texts}
        with self._lock:
            for i in range(0, len(texts), 500):
                chunk = texts[i:i + 500]
                q = ",".join("?" * len(chunk))
                for o, a in self._db.execute(
                        f"SELECT original_text, translated_text FROM translations WHERE original_text IN ({q})", chunk):
                    out[o] = (a, out[o][1])
                for o, st in self._db.execute(
                        f"SELECT original_text, status FROM line_status WHERE original_text IN ({q})", chunk):
                    out[o] = (out[o][0], st)
        return out

    def history(self, text: str, limit: int = 30) -> list[dict]:
        """The line's changes, newest first: {old, new, by, at}."""
        with self._lock:
            return [{"old": o, "new": n, "by": b, "at": a} for o, n, b, a in self._db.execute(
                "SELECT old_text, new_text, by, at FROM line_history WHERE original_text=? ORDER BY rowid DESC LIMIT ?",
                (text, limit))]

    def restore(self, snap: dict[str, tuple[str | None, str | None]]) -> None:
        import datetime
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            cur = {}
            for t in snap:
                r = self._db.execute("SELECT translated_text FROM translations WHERE original_text=?", (t,)).fetchone()
                cur[t] = r[0] if r else ""
            self._db.executemany("INSERT INTO line_history VALUES (?, ?, ?, ?, ?)",
                                 [(t, cur[t] or "", a or "", "undo", now) for t, (a, _st) in snap.items() if (cur[t] or "") != (a or "")])
            for t, (a, st) in snap.items():
                if a is None:
                    self._db.execute("DELETE FROM translations WHERE original_text=?", (t,))
                else:
                    self._db.execute("INSERT OR REPLACE INTO translations VALUES (?, ?)", (t, a))
                self._db.execute(
                    "INSERT INTO line_status (original_text, status) VALUES (?, ?) "
                    "ON CONFLICT(original_text) DO UPDATE SET status=excluded.status", (t, st))
            self._db.commit()

    def lines(self) -> list[tuple[str, str | None, str, str, str, int | None]]:
        """Every line: (original, translation, status, note, updated, seq) in the game's order."""
        with self._lock:
            return list(self._db.execute(
                f"SELECT a.original_text, t.translated_text, {self._STATUS_SQL}, COALESCE(s.note, ''), "
                f"COALESCE(s.updated, ''), o.seq FROM {self._ALL_SQL} "
                "LEFT JOIN line_order o ON o.original_text = a.original_text "
                "ORDER BY o.seq IS NULL, o.seq, a.original_text"))

    def register(self, texts: list[str]) -> None:
        """The game's lines in its order (after extraction): new lines show as untranslated."""
        self.set_order(texts)

    def set_status(self, texts: list[str], status: str, source: str = "") -> None:
        import datetime
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._db.executemany(
                "INSERT INTO line_status (original_text, status, updated, by) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(original_text) DO UPDATE SET status=excluded.status, updated=excluded.updated, "
                "by=excluded.by", [(t, status, now, source) for t in texts])
            self._db.commit()

    def set_note(self, text: str, note: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO line_status (original_text, status, note) VALUES (?, NULL, ?) "
                "ON CONFLICT(original_text) DO UPDATE SET note=excluded.note", (text, note))
            self._db.commit()

    _STATUS_SQL = ("COALESCE(s.status, CASE WHEN t.translated_text IS NULL OR TRIM(t.translated_text)='' "
                   "THEN 'untranslated' WHEN TRIM(t.translated_text)=TRIM(a.original_text) THEN 'copied' "
                   "ELSE 'translated' END)")
    # every known line: the game's order, plus translations whose line is not (or no longer) in it
    _ALL_SQL = ("(SELECT original_text FROM line_order UNION SELECT original_text FROM translations) a "
                "LEFT JOIN translations t ON t.original_text = a.original_text "
                "LEFT JOIN line_status s ON s.original_text = a.original_text")

    def by_author(self) -> dict[str, dict[str, int]]:
        """{who last wrote a line: {status: lines}} (who: "user", "sheets:<name>", "translator"...)."""
        out: dict[str, dict[str, int]] = {}
        with self._lock:
            for by, st, n in self._db.execute(
                    f"SELECT COALESCE(s.by, ''), {self._STATUS_SQL}, COUNT(*) FROM {self._ALL_SQL} GROUP BY 1, 2"):
                out.setdefault(by or "", {})[st] = n
        return out

    def confirmed(self) -> set[str]:
        """Lines the user set to «translated» or «copied» themself: their warnings are dismissed."""
        with self._lock:
            return {r[0] for r in self._db.execute(
                "SELECT original_text FROM line_status WHERE by='user' AND status IN ('translated', 'copied')")}

    def status(self, text: str) -> str:
        with self._lock:
            row = self._db.execute(
                f"SELECT {self._STATUS_SQL} FROM {self._ALL_SQL} WHERE a.original_text=?", (text,)).fetchone()
        return row[0] if row else "untranslated"

    def counts(self) -> dict[str, int]:
        with self._lock:
            return dict(self._db.execute(
                f"SELECT {self._STATUS_SQL} AS st, COUNT(*) FROM {self._ALL_SQL} GROUP BY st"))

    def all(self) -> list[tuple[str, str]]:
        with self._lock:
            return list(self._db.execute("SELECT original_text, translated_text FROM translations"))

    # The game's order of its lines, in a table of its own (the translations table keeps FLTAH's
    # schema). Used to show the reviewer the lines that come before a line.
    def set_order(self, texts: list[str]) -> None:
        with self._lock:
            self._db.execute("DELETE FROM line_order")
            self._db.executemany("INSERT OR REPLACE INTO line_order VALUES (?, ?)",
                                 [(t, i) for i, t in enumerate(texts)])
            self._db.commit()

    def append_order(self, texts: list[str]) -> int:
        """Add lines at the end of the game's order (texts found in the game but not extracted);
        lines already there stay where they are. Returns how many were added."""
        with self._lock:
            have = {r[0] for r in self._db.execute("SELECT original_text FROM line_order")}
            top = self._db.execute("SELECT COALESCE(MAX(seq), -1) FROM line_order").fetchone()[0]
            new = [t for t in dict.fromkeys(texts) if t not in have]
            self._db.executemany("INSERT INTO line_order VALUES (?, ?)", [(t, top + 1 + i) for i, t in enumerate(new)])
            self._db.commit()
            return len(new)

    def ordered(self) -> list[tuple[str, str]]:
        """Every translation in the game's order where it is known (the rest after, by text)."""
        with self._lock:
            has = self._db.execute("SELECT 1 FROM sqlite_master WHERE name='line_order'").fetchone()
            if not has:
                return list(self._db.execute("SELECT original_text, translated_text FROM translations"))
            return list(self._db.execute(
                "SELECT t.original_text, t.translated_text FROM translations t "
                "LEFT JOIN line_order o ON o.original_text = t.original_text "
                "ORDER BY o.seq IS NULL, o.seq, t.original_text"))

    def delete(self, text: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM translations WHERE original_text=?", (text,))
            self._db.commit()

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM translations").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._db.close()
