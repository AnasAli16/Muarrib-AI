"""Right-to-left message boxes.

Tk's messagebox on Windows is a native MessageBox laid out left-to-right, so an Arabic sentence
that contains English (``Unity:``) or ends in a full stop comes out scrambled. On Windows we call
MessageBoxW ourselves with the right-to-left reading flags; elsewhere we fall back to Tk.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import messagebox as _tk

_MB_YESNO = 0x04
_ICONS = {"error": 0x10, "question": 0x20, "warning": 0x30, "info": 0x40}
_MB_RTL = 0x80000 | 0x100000  # MB_RIGHT | MB_RTLREADING
_IDYES = 6


def _owner() -> int:
    root = tk._default_root  # type: ignore[attr-defined]
    if root is None:
        return 0
    try:
        import ctypes
        return ctypes.windll.user32.GetAncestor(root.winfo_id(), 2) or 0  # GA_ROOT
    except Exception:
        return 0


def _show(title: str, text: str, icon: str, yesno: bool = False) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        flags = _ICONS[icon] | _MB_RTL | (_MB_YESNO if yesno else 0)
        return ctypes.windll.user32.MessageBoxW(_owner(), str(text), str(title), flags)
    except Exception:
        return None


def showinfo(title: str, message: str) -> None:
    if _show(title, message, "info") is None:
        _tk.showinfo(title, message)


def showwarning(title: str, message: str) -> None:
    if _show(title, message, "warning") is None:
        _tk.showwarning(title, message)


def showerror(title: str, message: str) -> None:
    if _show(title, message, "error") is None:
        _tk.showerror(title, message)


def askyesno(title: str, message: str) -> bool:
    r = _show(title, message, "question", yesno=True)
    if r is None:
        return _tk.askyesno(title, message)
    return r == _IDYES
