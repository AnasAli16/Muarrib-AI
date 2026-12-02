@echo off
rem Builds the installer template (tools\installer\MuarribSetup.exe) once. Muarrib appends each
rem game's Arabization to a copy of it. Needs: pip install pyinstaller bsdiff4
cd /d "%~dp0.."
python -m PyInstaller --noconfirm --onefile --windowed --name MuarribSetup ^
  --distpath tools\installer --workpath work\_pyinstaller --specpath work\_pyinstaller ^
  --hidden-import bsdiff4 installer\setup_app.py
