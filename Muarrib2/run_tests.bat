@echo off
rem Muarrib's checks: no model and no game needed. Run before applying to a game.
cd /d "%~dp0"
python -X utf8 -W error::ResourceWarning -m unittest discover -s tests -v
pause
