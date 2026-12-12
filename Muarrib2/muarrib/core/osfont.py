"""Install Muarrib's Arabic font (Changa Bold + presentation forms) as a Windows font for the
current user, so games can use it by name (XUnity's OverrideFont for Unity UI.Text, which only
takes installed OS fonts). Per-user install needs no admin rights."""
from __future__ import annotations

import ctypes
import os
import shutil
import sys
from pathlib import Path

FAMILY = "Muarrib Arabic"
FILE_NAME = "MuarribArabic.ttf"
APP_DIR = Path(__file__).resolve().parents[2]
SOURCE = APP_DIR / "fonts" / "Changa_Bold.ttf"


def _build(dst: Path) -> None:
    from fontTools.ttLib import TTFont
    from . import fontmerge
    tmp = dst.with_suffix(".tmp.ttf")
    fontmerge.add_presentation_forms(SOURCE, tmp)
    f = TTFont(str(tmp))
    names = {1: FAMILY, 2: "Regular", 4: FAMILY, 6: FAMILY.replace(" ", "-"), 16: FAMILY, 17: "Regular"}
    name = f["name"]
    for rec in list(name.names):
        if rec.nameID in names:
            name.removeNames(nameID=rec.nameID)
    for nid, val in names.items():
        name.setName(val, nid, 3, 1, 0x409)
        name.setName(val, nid, 1, 0, 0)
    f.save(str(dst))
    tmp.unlink(missing_ok=True)


def ensure_installed(log=print) -> str:
    """Install (once) and return the font's family name."""
    if sys.platform != "win32":
        return FAMILY
    fonts_dir = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts"
    target = fonts_dir / FILE_NAME
    if not target.is_file():
        fonts_dir.mkdir(parents=True, exist_ok=True)
        built = APP_DIR / "work" / "_fonts" / FILE_NAME
        built.parent.mkdir(parents=True, exist_ok=True)
        _build(built)
        shutil.copy2(built, target)
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts",
                            0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, f"{FAMILY} (TrueType)", 0, winreg.REG_SZ, str(target))
        log(f"ثُبّت الخط «{FAMILY}» في ويندوز للمستخدم الحالي")
    # make it visible to programs started from now on, without signing out
    ctypes.windll.gdi32.AddFontResourceW(str(target))
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001D, 0, 0, 0x0002, 1000, None)  # WM_FONTCHANGE
    return FAMILY
