"""Assemble the npm packages for a release from prebuilt binaries.

    python release/build_npm_packages.py --version 0.1.18 \
        --binaries bins/ --archives artifacts/ --out npm-dist/

--binaries holds one folder per platform, named like the platform key
(darwin-arm64/, linux-x64/, ...), each containing the PyInstaller output:
depsly or depsly.exe plus its _internal/ folder. This is the layout the release
workflow unpacks its build artifacts into.

--archives holds the release archives, depsly-<platform>.tar.gz, one per
platform. They are attached to the GitHub Release, and their SHA-256 values go
into the launcher's bin/checksums.json, so the launcher can download and check
the binary for a platform that has no npm package.

Writes npm-dist/<platform>/ for the platforms in NPM_PLATFORMS (one package per
binary, e.g. @depsly/win32-x64) and npm-dist/depsly/ (the launcher package that
lists them as optionalDependencies at the same exact version).

--bootstrap writes binary-less 0.0.1 placeholders of the platform packages
instead. Publish those once by hand so the packages exist and npm trusted
publishing can be configured for them; see docs/npm_release.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "npm" / "depsly"
SCOPE = "@depsly"
REPOSITORY = {"type": "git", "url": "git+https://github.com/sshiraz/depsly.git"}
AUTHOR = "Sabri Shiraz"

# platform key -> (npm os, npm cpu, human label)
PLATFORMS: dict[str, tuple[str, str, str]] = {
    "darwin-arm64": ("darwin", "arm64", "macOS arm64"),
    "darwin-x64": ("darwin", "x64", "macOS x64"),
    "linux-arm64": ("linux", "arm64", "Linux arm64 (glibc)"),
    "linux-x64": ("linux", "x64", "Linux x64 (glibc)"),
    "win32-x64": ("win32", "x64", "Windows x64"),
}

# Platforms whose binary is published as an npm package. npm's publish-time
# malware scan blocked the macOS and Linux packages at 0.1.17 (PyInstaller
# builds), so those platforms are served from GitHub Releases instead; see
# docs/npm_release.md. Windows passed, and npm installs are faster and work
# offline, so it stays on npm.
NPM_PLATFORMS: tuple[str, ...] = ("win32-x64",)

SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")


def binary_name(key: str) -> str:
    return "depsly.exe" if key.startswith("win32") else "depsly"


def platform_manifest(key: str, version: str) -> dict:
    os_name, cpu, label = PLATFORMS[key]
    manifest = {
        "name": f"{SCOPE}/{key}",
        "version": version,
        "description": f"The depsly CLI binary for {label}. Install `depsly` instead of this package.",
        "homepage": "https://github.com/sshiraz/depsly",
        "repository": REPOSITORY,
        "license": "MIT",
        "author": AUTHOR,
        "os": [os_name],
        "cpu": [cpu],
        "files": ["bin", "LICENSE"],
        # Yarn PnP must unpack it to disk so the binary can be executed.
        "preferUnplugged": True,
    }
    if os_name == "linux":
        manifest["libc"] = ["glibc"]
    return manifest


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def build_platform_package(key: str, version: str, out: Path, binaries: Path | None) -> Path:
    pkg = out / key
    (pkg / "bin").mkdir(parents=True)
    write_json(pkg / "package.json", platform_manifest(key, version))
    shutil.copy2(ROOT / "LICENSE", pkg / "LICENSE")
    if binaries is None:
        (pkg / "README.md").write_text(
            f"# {SCOPE}/{key}\n\nPlaceholder. Install `depsly` from npm instead.\n", encoding="utf-8"
        )
        (pkg / "bin" / ".keep").write_text("", encoding="utf-8")
        return pkg
    source = binaries / key
    if not (source / binary_name(key)).is_file():
        raise SystemExit(f"missing binary for {key}: {source / binary_name(key)}")
    copy_build(source, pkg / "bin")
    target = pkg / "bin" / binary_name(key)
    target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return pkg


def copy_build(source: Path, dest: Path) -> None:
    """Copy a PyInstaller folder build into a package, with no symlinks left.

    npm leaves symlinks out of packages. The macOS build has a few, from the
    Python.framework bundle: _internal/Python points at the real library (the
    loader needs it, so copy the file), and the rest are framework conveniences
    such as Versions/Current (not used at runtime; copying them would duplicate
    the framework, so skip them).
    """
    for item in sorted(source.rglob("*")):
        rel = item.relative_to(source)
        target = dest / rel
        if item.is_symlink():
            if any(part.endswith(".framework") for part in rel.parts[:-1]):
                continue
            resolved = item.resolve()
            if not resolved.is_relative_to(source.resolve()):
                raise SystemExit(f"symlink points outside the build: {item} -> {resolved}")
            if resolved.is_dir():
                raise SystemExit(f"unexpected symlink to a folder: {item} -> {resolved}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(resolved, target)
        elif item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def archive_name(key: str) -> str:
    return f"depsly-{key}.tar.gz"


def archive_checksums(archives: Path, version: str) -> dict:
    """SHA-256 of each platform's release archive, as the launcher reads it."""
    assets = {}
    for key in PLATFORMS:
        archive = archives / archive_name(key)
        if not archive.is_file():
            raise SystemExit(f"missing release archive for {key}: {archive}")
        assets[key] = {"file": archive.name, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}
    return {"version": version, "assets": assets}


def build_launcher_package(version: str, out: Path, npm_keys: list[str], checksums: dict | None) -> Path:
    pkg = out / "depsly"
    shutil.copytree(TEMPLATE, pkg)
    shutil.copy2(ROOT / "LICENSE", pkg / "LICENSE")
    manifest = json.loads((TEMPLATE / "package.json").read_text(encoding="utf-8"))
    manifest["version"] = version
    manifest["optionalDependencies"] = {f"{SCOPE}/{key}": version for key in npm_keys}
    write_json(pkg / "package.json", manifest)
    if checksums is not None:
        write_json(pkg / "bin" / "checksums.json", checksums)
    return pkg


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", required=True, help="Release version, without a leading v.")
    parser.add_argument("--out", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--binaries", type=Path, help="Folder with one subfolder of binaries per platform.")
    group.add_argument("--bootstrap", action="store_true", help="Write binary-less placeholder platform packages.")
    parser.add_argument(
        "--archives",
        type=Path,
        help="Folder with the release archives (depsly-<platform>.tar.gz) to record checksums for.",
    )
    parser.add_argument(
        "--only",
        action="append",
        choices=sorted(PLATFORMS),
        help=f"Build these platform packages (repeatable). Default: {', '.join(NPM_PLATFORMS)}.",
    )
    args = parser.parse_args(argv)

    if not SEMVER.match(args.version):
        parser.error(f"not a semver version: {args.version!r}")
    if args.out.exists():
        if any(args.out.iterdir()):
            parser.error(f"output folder is not empty: {args.out}")
    args.out.mkdir(parents=True, exist_ok=True)

    if args.bootstrap:
        keys = args.only or list(PLATFORMS)
    else:
        keys = args.only or list(NPM_PLATFORMS)
        if args.archives is None:
            parser.error("--archives is required with --binaries")
    checksums = archive_checksums(args.archives, args.version) if args.archives else None
    built = [build_platform_package(key, args.version, args.out, args.binaries) for key in keys]
    if not args.bootstrap:
        built.append(build_launcher_package(args.version, args.out, keys, checksums))
    for pkg in built:
        print(pkg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
