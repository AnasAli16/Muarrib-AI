# أدوات المطوّر

Tools used while adding support for a new game: inspecting its code, finding how it draws text, and
checking the result. The app does not need them to run; they are for the next engine or game.

| Tool | Use |
|---|---|
| `fields.ps1` | Lists the fields and methods of the classes in a .NET game DLL (Unity Mono, XNA/FNA). Example: `powershell -ExecutionPolicy Bypass -File fields.ps1 "<game>\Cuphead_Data\Managed\Assembly-CSharp.dll" "^SpeechBubble$"` |
| `il.ps1` | Disassembles the IL of the methods in matching classes (finding how the game loads text or fonts). Run with 32-bit PowerShell (`SysWOW64`) for 32-bit games. |
| `ildump/` | The same for `netstandard` DLLs that Windows PowerShell can't load (Risk of Rain 2): `dotnet run --project ildump -- <dll> <typeRegex> [methodRegex]` |
| `shot.ps1` | Brings a window to the front and saves a screenshot of it: `shot.ps1 <out.png> <processId>` |

Other tools in `tools/`:

| Tool | Use |
|---|---|
| `build_installer.bat` | Builds `installer/MuarribSetup.exe`, the template of every Arabization installer (once, or after changing `installer/setup_app.py`). |
| `repak.exe`, `oo2core_9_win64.dll`, `dl_aesdumpster` | Unreal Engine pak files and AES keys. |
| `unity_tmp/` | The MuarribTMP plugin (source: `mods_src/MuarribTMP`) and the Arabic TextMeshPro font it loads. |
| `ror2_font/`, `oni_font/` | Font mods for Risk of Rain 2 and Oxygen Not Included. |

Building the plugins (needs the .NET SDK):

```
dotnet build mods_src\MuarribTMP -c Release -o mods_src\MuarribTMP\out
dotnet build mods_src\RoR2ArabicFont -c Release
```
