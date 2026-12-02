"""PostToolUse hook: after Claude edits a .py/.js file of Muarrib, run the unit tests.
Failures go back to Claude (exit 2 + stderr); success stays silent."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "Muarrib"

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
inp = data.get("tool_input") or {}
resp = data.get("tool_response") or {}
path = inp.get("file_path") or (resp.get("filePath") if isinstance(resp, dict) else None) or ""
if not path:
    sys.exit(0)
p = Path(path)
if p.suffix.lower() not in (".py", ".js"):
    sys.exit(0)
try:
    p.resolve().relative_to(APP.resolve())
except ValueError:
    sys.exit(0)

r = subprocess.run([sys.executable, "-X", "utf8", "-m", "unittest", "discover", "-s", "tests"],
                   cwd=APP, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=300)
if r.returncode != 0:
    out = (r.stdout + r.stderr).strip().splitlines()
    sys.stderr.write("Muarrib tests FAILED after editing " + p.name + ":\n" + "\n".join(out[-80:]) + "\n")
    sys.exit(2)
sys.exit(0)
