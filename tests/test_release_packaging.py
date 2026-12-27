"""Tests for the npm release tooling in release/ and the npm launcher."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"release_{name}", ROOT / "release" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_npm = _load("build_npm_packages")
check_version = _load("check_version")


def _fake_builds(root: Path, keys=None) -> Path:
    """Lay out fake PyInstaller folder builds, one per platform."""
    for key in keys or build_npm.PLATFORMS:
        build = root / key
        internal = build / "_internal"
        internal.mkdir(parents=True)
        (build / build_npm.binary_name(key)).write_text("binary", encoding="utf-8")
        (internal / "lib.so").write_text("lib", encoding="utf-8")
        if key.startswith("darwin"):
            versions = internal / "Python.framework" / "Versions"
            (versions / "3.11").mkdir(parents=True)
            (versions / "3.11" / "Python").write_text("libpython", encoding="utf-8")
            (versions / "Current").symlink_to("3.11")
            (internal / "Python.framework" / "Python").symlink_to("Versions/Current/Python")
            (internal / "Python").symlink_to("Python.framework/Versions/3.11/Python")
    return root


def test_builds_every_platform_package_and_the_launcher(tmp_path):
    out = tmp_path / "out"
    assert build_npm.main(["--version", "1.2.3", "--binaries", str(_fake_builds(tmp_path / "bins")), "--out", str(out)]) == 0

    launcher = json.loads((out / "depsly" / "package.json").read_text())
    assert launcher["name"] == "depsly"
    assert launcher["version"] == "1.2.3"
    assert launcher["license"] == "MIT"
    assert launcher["optionalDependencies"] == {f"@depsly/{key}": "1.2.3" for key in build_npm.PLATFORMS}
    assert "scripts" not in launcher  # no install scripts, ever
    assert (out / "depsly" / "bin" / "depsly.js").is_file()
    assert (out / "depsly" / "LICENSE").is_file()

    for key, (os_name, cpu, _) in build_npm.PLATFORMS.items():
        manifest = json.loads((out / key / "package.json").read_text())
        assert manifest["name"] == f"@depsly/{key}"
        assert manifest["version"] == "1.2.3"
        assert manifest["os"] == [os_name]
        assert manifest["cpu"] == [cpu]
        assert manifest.get("libc") == (["glibc"] if os_name == "linux" else None)
        assert "scripts" not in manifest
        binary = out / key / "bin" / build_npm.binary_name(key)
        assert binary.is_file()
        assert (out / key / "bin" / "_internal" / "lib.so").is_file()
        if os.name != "nt":
            assert os.access(binary, os.X_OK)


def test_macos_framework_symlinks_are_resolved_or_dropped(tmp_path):
    out = tmp_path / "out"
    bins = _fake_builds(tmp_path / "bins", ["darwin-arm64"])
    build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--out", str(out), "--only", "darwin-arm64"])

    internal = out / "darwin-arm64" / "bin" / "_internal"
    assert not [p for p in internal.rglob("*") if p.is_symlink()]
    # The loader's link becomes a real copy of the library...
    assert (internal / "Python").read_text() == "libpython"
    # ...the real library stays, and framework convenience links are dropped.
    assert (internal / "Python.framework" / "Versions" / "3.11" / "Python").is_file()
    assert not (internal / "Python.framework" / "Versions" / "Current").exists()
    assert not (internal / "Python.framework" / "Python").exists()


def test_symlink_outside_the_build_is_refused(tmp_path):
    bins = _fake_builds(tmp_path / "bins", ["linux-x64"])
    (tmp_path / "secret").write_text("x", encoding="utf-8")
    (bins / "linux-x64" / "_internal" / "leak").symlink_to(tmp_path / "secret")
    with pytest.raises(SystemExit, match="outside the build"):
        build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--out", str(tmp_path / "out"), "--only", "linux-x64"])


def test_missing_platform_binary_fails(tmp_path):
    bins = _fake_builds(tmp_path / "bins", ["linux-x64"])
    with pytest.raises(SystemExit, match="missing binary for darwin-arm64"):
        build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--out", str(tmp_path / "out")])


def test_bootstrap_writes_placeholder_platform_packages_only(tmp_path):
    out = tmp_path / "out"
    build_npm.main(["--version", "0.0.1", "--bootstrap", "--out", str(out)])
    assert sorted(p.name for p in out.iterdir()) == sorted(build_npm.PLATFORMS)
    manifest = json.loads((out / "linux-x64" / "package.json").read_text())
    assert manifest["name"] == "@depsly/linux-x64"
    assert manifest["version"] == "0.0.1"


@pytest.mark.parametrize("version", ["v1.0.0", "1.0", "latest", "1.0.0 "])
def test_rejects_non_semver_versions(tmp_path, version):
    with pytest.raises(SystemExit):
        build_npm.main(["--version", version, "--bootstrap", "--out", str(tmp_path / "out")])


def test_refuses_a_non_empty_output_folder(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "stale").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        build_npm.main(["--version", "1.0.0", "--bootstrap", "--out", str(out)])


def test_repo_versions_agree_and_tag_is_checked(capsys):
    pyproject, tool = check_version.file_versions()
    assert pyproject == tool
    assert check_version.main([f"v{pyproject}"]) == 0
    assert check_version.main([f"refs/tags/v{pyproject}"]) == 0
    assert check_version.main(["v0.0.0-not-this"]) == 1


node = shutil.which("node")


@pytest.mark.skipif(node is None or os.name == "nt", reason="needs node and a POSIX shell")
def test_launcher_passes_arguments_and_exit_code_through(tmp_path):
    fake = tmp_path / "fake-depsly"
    fake.write_text('#!/bin/sh\necho "args:$*"\nexit 3\n', encoding="utf-8")
    fake.chmod(0o755)
    completed = subprocess.run(
        [node, str(ROOT / "npm" / "depsly" / "bin" / "depsly.js"), "analyze", "a b.json", "--json"],
        capture_output=True,
        text=True,
        env={**os.environ, "DEPSLY_BINARY": str(fake)},
    )
    assert completed.returncode == 3
    assert completed.stdout.strip() == "args:analyze a b.json --json"


@pytest.mark.skipif(node is None, reason="needs node")
def test_launcher_explains_a_missing_binary_package(tmp_path):
    launcher = tmp_path / "node_modules" / "depsly" / "bin" / "depsly.js"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "npm" / "depsly" / "bin" / "depsly.js", launcher)
    env = {k: v for k, v in os.environ.items() if k != "DEPSLY_BINARY"}
    completed = subprocess.run([node, str(launcher), "--help"], capture_output=True, text=True, env=env)
    assert completed.returncode == 1
    assert "pip install depsly" in completed.stderr
    assert completed.stderr.startswith("depsly: ")
