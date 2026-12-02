"""Per-game SQLite translation cache (compatible with FLTAH's schema: original_text -> translated_text)."""
from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parents[2] / "cache"


def _safe_name(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_") or "default"


class TranslationCache:
    def __init__(self, game_name: str, cache_dir: Path = CACHE_DIR):
        cache_dir.mkdir(parents=True, exist_ok=True)
        self.path = cache_dir / f"{_safe_name(game_name)}_cache.db"
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS translations "
            "(original_text TEXT PRIMARY KEY, translated_text TEXT) WITHOUT ROWID"
        )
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
        if not pairs:
            return
        with self._lock:
            self._db.executemany(
                "INSERT OR REPLACE INTO translations VALUES (?, ?)", list(pairs.items())
            )
            self._db.commit()

    def all(self) -> list[tuple[str, str]]:
        with self._lock:
            return list(self._db.execute("SELECT original_text, translated_text FROM translations"))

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
