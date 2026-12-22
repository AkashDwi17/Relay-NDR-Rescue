"""Use the interpreter PowerShell actually resolves. Fall back to a managed 3.12."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
venv = root / ".venv"
exe = venv / "Scripts" / "python.exe"


def run(*args):
    return subprocess.run([str(x) for x in args]).returncode == 0


def install():
    if (
        not exe.exists()
        and not venv.exists()
        and (3, 11) <= sys.version_info[:2] <= (3, 13)
    ):
        run(sys.executable, "-m", "venv", venv)
    if exe.is_file() and run(exe, "-m", "pip", "install", "-r", "requirements.txt"):
        return exe
    # Keep an existing environment intact. Use a separate managed Python.
    alt = root / ".relay312"
    python = alt / "Scripts" / "python.exe"

    def installed_uv():
        paths = [
            root / ".tools" / folder / "uv.exe" for folder in ("bin", "Scripts", "")
        ]
        return next((path for path in paths if path.is_file()), paths[0])

    uv = installed_uv()
    if python.is_file() and run(
        python, "-m", "pip", "install", "-r", "requirements.txt"
    ):
        return python
    print(
        "Preparing a separate Python 3.12 environment using uv. Your installed Python stays unchanged.",
        flush=True,
    )
    if not uv.exists() and not run(
        sys.executable, "-m", "pip", "install", "--target", root / ".tools", "uv"
    ):
        raise SystemExit(
            "Could not install uv. Check pip and internet or install Python 3.12."
        )
    uv = installed_uv()
    if not uv.exists():
        raise SystemExit("uv.exe missing. See README.")
    if not alt.exists() and not run(uv, "venv", "--python", "3.12", "--seed", alt):
        raise SystemExit(
            "Python download failed. Install Python 3.12 and use README manual setup."
        )
    if not python.exists() or not run(
        python, "-m", "pip", "install", "-r", "requirements.txt"
    ):
        raise SystemExit("Dependency installation failed. Check the first error above.")
    return python


if __name__ == "__main__":
    selected = install()
    print("Using", selected, flush=True)
    raise SystemExit(subprocess.call([str(selected), "run.py", *sys.argv[1:]]))
