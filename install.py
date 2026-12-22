"""Run this installer from your existing Relay project directory."""

from pathlib import Path
from datetime import datetime
import shutil

src = Path(__file__).resolve().parent
root = Path.cwd().resolve()
if root == src or not all(
    (root / p).is_file() for p in ("main.py", "agent.py", "static/index.html", "tms.py")
):
    raise SystemExit(
        r"Open PowerShell in the OLD project folder and run the extracted install.py from there."
    )
files = """ARCHITECTURE.md preflight.py docs/SETUP-HINDI.md voice.py agent.py main.py tms.py desk_auth.py evaluate.py model.py pilot.py run.py test_rescue.py official.py smoke.py mock_tms.py probe.py pilot_check.py requirements.txt brands.json README.md docs/WINDOWS.md docs/results.json docs/discovery.md docs/LOGIN.md docs/integration.md docs/walkthrough.md static/app.js static/style.css static/index.html ui.jsx .github/workflows/test.yml package.json package-lock.json .env.example .dockerignore Dockerfile .gitignore setup_windows.py start.bat""".split()
for name in files:
    if (
        not (src / name).is_file()
        or not (root / name).resolve().is_relative_to(root)
        or (root / name).is_symlink()
    ):
        raise SystemExit("Check archive and destination for " + name)
backup = root.parent / (
    "Relay-source-backup-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
)
backup.mkdir()
for name in files:
    if (root / name).exists():
        (backup / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, backup / name)
changed = []
try:
    for name in files:
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        changed.append(name)
        if name in (".gitignore", ".dockerignore") and dest.exists():
            with dest.open("ab") as f:
                f.write(b"\n" + (src / name).read_bytes())
        else:
            shutil.copy2(src / name, dest)
except BaseException:
    for name in reversed(changed):
        if (backup / name).exists():
            shutil.copy2(backup / name, root / name)
        else:
            (root / name).unlink(missing_ok=True)
    raise
print("Relay v4 installed. Previous source backup:", backup)
print("Private .env, keys, accounts, pilot data and databases were left in place.")
