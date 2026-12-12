@echo off
chcp 65001 >nul
title Muarrib - The Blood of Dawnwalker
cd /d "%~dp0"
echo Translating The Blood of Dawnwalker with the local LM Studio model.
echo Keep LM Studio open and the game closed. Safe to close this window: it resumes next time.
echo.
python -X utf8 translate_unreal.py "F:\SteamLibrary\steamapps\common\The Blood of Dawnwalker" --aes-key 0xE98095DA4BEA0C8C2B916AC25BBDAAB744A410BD409DB56CF6B5035E22489029 --provider local --glossary work\Dawnwalker\glossary.json
echo.
echo Done. You can close this window and launch the game.
pause
