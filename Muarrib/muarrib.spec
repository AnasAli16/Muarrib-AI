# PyInstaller spec for the portable Muarrib folder (build_exe.bat).
# contents_directory="." puts the libraries next to Muarrib.exe, so the code's
# Path(__file__).parents[...] is the program folder: settings.json, cache/, work/, fonts/ and
# tools/ live beside the exe, as when running from source.
from PyInstaller.utils.hooks import collect_all

datas = [
    ("muarrib/web", "muarrib/web"),
    ("muarrib/adapters/rgss_rtl.rb", "muarrib/adapters"),
    ("fonts", "fonts"),
    ("tools/unity_tmp", "tools/unity_tmp"),
    ("tools/oni_font", "tools/oni_font"),
    ("tools/ror2_font", "tools/ror2_font"),
    ("tools/repak.exe", "tools"),
    ("tools/dl_repak/LICENSE-MIT", "tools/licenses/repak"),
    ("tools/dl_repak/LICENSE-APACHE", "tools/licenses/repak"),
    ("tools/dl_aesdumpster", "tools/dl_aesdumpster"),
    ("tools/ubol", "tools/ubol"),
    ("tools/installer/MuarribSetup.exe", "tools/installer"),
]
binaries = []
hiddenimports = []
for pkg in ("UnityPy", "webview", "playwright", "fontTools"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["muarrib.webapp", "muarrib.gui"],
    excludes=["pytest", "matplotlib", "IPython", "torch", "torchvision", "torchaudio", "transformers", "bitsandbytes", "pyarrow", "pandas", "sklearn", "tensorflow", "tensorboard", "datasets", "accelerate", "sympy", "cv2", "numba", "llvmlite", "jupyter", "notebook"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [("X utf8_mode=1", None, "OPTION")],
    exclude_binaries=True,
    name="Muarrib",
    console=False,
    contents_directory=".",
)
coll = COLLECT(exe, a.binaries, a.datas, name="Muarrib")
