"""Check that a built depsly binary (or launcher command) actually works.

    python release/smoke_test.py dist-bin/depsly
    python release/smoke_test.py node path/to/depsly.js

Runs --help, `analyze --json` on the npm and pnpm fixtures in release/smoke,
and `diff` between two npm lockfiles. The pnpm run also proves that the bundled
data file and the lazily imported PyYAML made it into the build.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SMOKE = Path(__file__).resolve().parent / "smoke"

EXPECTED = {
    "package-lock.json": {"total": 7, "direct": 3, "transitive": 3, "max_depth": 3},
    "pnpm-lock.yaml": {"total": 5, "direct": 2, "transitive": 2, "max_depth": 3},
}


def run(command: list[str], *args: str) -> str:
    completed = subprocess.run(
        [*command, *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        # Never send telemetry from a smoke run. Output is captured through a
        # pipe, which on Windows is where a legacy code page breaks printing;
        # tests/test_cli_encoding.py covers that path on every platform.
        env={**os.environ, "DEPSLY_TELEMETRY": "0"},
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"FAILED: {' '.join(command + list(args))} exited {completed.returncode}\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    return completed.stdout


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    command = argv

    help_text = run(command, "--help")
    if "analyze" not in help_text:
        raise SystemExit(f"FAILED: --help output does not list commands:\n{help_text}")
    print("ok  --help")

    for name, expected in EXPECTED.items():
        output = run(command, "analyze", str(SMOKE / name), "--json")
        actual = json.loads(output)["dependencies"]
        if actual != expected:
            raise SystemExit(f"FAILED: analyze {name}: expected {expected}, got {actual}")
        print(f"ok  analyze {name}")

    output = run(
        command,
        "diff",
        str(SMOKE / "package-lock.json"),
        str(SMOKE / "package-lock.after.json"),
        "--format",
        "json",
    )
    diff = json.loads(output)
    added = [entry["name"] for entry in diff["direct"]["added"]]
    if diff["summary"]["total"] != {"before": 6, "after": 7, "delta": 1} or added != ["chalk"]:
        raise SystemExit(f"FAILED: diff: unexpected result {diff['summary']['total']}, added {added}")
    print("ok  diff package-lock.json package-lock.after.json")

    print("smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
