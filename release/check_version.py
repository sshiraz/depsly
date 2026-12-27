"""Fail unless the release tag, pyproject.toml and core/export.py agree.

    python release/check_version.py v0.1.17     # prints 0.1.17
    python release/check_version.py             # just checks the two files

The version is written in two places today, so a release that bumps one and
not the other would publish npm and PyPI packages that report different
versions. This stops the release workflow before that happens.
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def file_versions() -> tuple[str, str]:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    match = re.search(r'^TOOL_VERSION = "([^"]+)"', (ROOT / "core" / "export.py").read_text(encoding="utf-8"), re.M)
    if not match:
        raise SystemExit("TOOL_VERSION not found in core/export.py")
    return pyproject, match.group(1)


def main(argv: list[str]) -> int:
    pyproject, tool = file_versions()
    if pyproject != tool:
        print(f"version mismatch: pyproject.toml={pyproject} core/export.py={tool}", file=sys.stderr)
        return 1
    if argv:
        tag = argv[0].removeprefix("refs/tags/")
        if tag != f"v{pyproject}":
            print(f"tag {tag} does not match version {pyproject} (expected v{pyproject})", file=sys.stderr)
            return 1
    print(pyproject)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
