"""Build the standalone depsly binary for the current platform with PyInstaller.

Usage (from the repo root, inside an env that has pyinstaller, click and PyYAML):

    python release/build_binary.py     # writes dist-bin/depsly/ (depsly[.exe] + _internal/)

It builds a folder (PyInstaller --onedir), not a single file. A single-file
build unpacks itself to a new temp folder on every run, and macOS then
re-checks those fresh files each time: about 3 seconds per command instead of
0.05.

The npm packages ship this binary; see docs/npm_release.md.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist-bin"
WORK = ROOT / "build" / "pyinstaller"
ENTRY = Path(__file__).resolve().parent / "entry.py"


def main() -> int:
    data_src = ROOT / "core" / "data"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--clean",
        "--noconfirm",
        "--name",
        "depsly",
        "--distpath",
        str(DIST),
        "--workpath",
        str(WORK),
        "--specpath",
        str(WORK),
        "--paths",
        str(ROOT),
        # core/scoring.py reads core/data/*.json relative to its own file.
        "--add-data",
        f"{data_src}{os.pathsep}core/data",
        "--collect-submodules",
        "core",
        # Imported lazily inside parse_pnpm_lock.
        "--hidden-import",
        "yaml",
        str(ENTRY),
    ]
    # Run outside the repo root so nothing there can shadow PyInstaller's own imports.
    WORK.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(cmd, cwd=WORK)
    if completed.returncode != 0:
        return completed.returncode
    binary = DIST / "depsly" / ("depsly.exe" if sys.platform == "win32" else "depsly")
    if not binary.is_file():
        print(f"expected binary not found: {binary}", file=sys.stderr)
        return 1
    size = sum(f.stat().st_size for f in binary.parent.rglob("*") if f.is_file() and not f.is_symlink())
    print(f"built {binary} (folder {size / 1_000_000:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
