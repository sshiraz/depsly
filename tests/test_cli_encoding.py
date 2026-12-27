"""The CLI must not crash when the output encoding can't represent its characters.

On Windows, piped or redirected output defaults to cp1252, which has no arrow
(the text output uses them). PYTHONIOENCODING=cp1252 reproduces that anywhere.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCKFILE = ROOT / "release" / "smoke" / "package-lock.json"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", "import cli; cli.main()", *args],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "cp1252", "DEPSLY_TELEMETRY": "0"},
        timeout=60,
    )


def test_help_survives_a_legacy_output_encoding():
    completed = _run("--help")
    assert completed.returncode == 0, completed.stderr
    assert "analyze" in completed.stdout


def test_text_report_keeps_its_arrows_under_a_legacy_output_encoding():
    completed = _run("analyze", str(LOCKFILE))
    assert completed.returncode == 0, completed.stderr
    assert "\u2192" in completed.stdout or "->" in completed.stdout
