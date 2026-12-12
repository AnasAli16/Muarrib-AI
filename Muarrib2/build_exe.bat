@echo off
rem Builds the portable Muarrib folder (dist\Muarrib\Muarrib.exe). Needs: pip install pyinstaller -r requirements.txt
rem tools\repak.exe, tools\dl_aesdumpster, tools\ubol and tools\installer\MuarribSetup.exe must exist first.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --distpath dist --workpath work\_pyinstaller muarrib.spec
