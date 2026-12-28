"""Tests for the npm release tooling in release/ and the npm launcher."""

from __future__ import annotations

import functools
import hashlib
import http.server
import importlib.util
import io
import json
import os
import shutil
import socketserver
import subprocess
import tarfile
import threading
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


def _fake_archives(root: Path, keys=None) -> Path:
    """Write fake release archives, depsly-<platform>.tar.gz, one per platform."""
    root.mkdir(parents=True, exist_ok=True)
    for key in keys or build_npm.PLATFORMS:
        (root / build_npm.archive_name(key)).write_bytes(f"archive for {key}".encode())
    return root


def _build(tmp_path: Path, *extra: str, version: str = "1.2.3") -> Path:
    out = tmp_path / "out"
    args = ["--version", version, "--binaries", str(_fake_builds(tmp_path / "bins")), "--out", str(out)]
    assert build_npm.main([*args, "--archives", str(_fake_archives(tmp_path / "archives")), *extra]) == 0
    return out


def test_builds_npm_platform_packages_and_the_launcher(tmp_path):
    out = _build(tmp_path)

    launcher = json.loads((out / "depsly" / "package.json").read_text())
    assert launcher["name"] == "depsly"
    assert launcher["version"] == "1.2.3"
    assert launcher["license"] == "MIT"
    assert launcher["optionalDependencies"] == {f"@depsly/{key}": "1.2.3" for key in build_npm.NPM_PLATFORMS}
    assert "scripts" not in launcher  # no install scripts, ever
    assert (out / "depsly" / "bin" / "depsly.js").is_file()
    assert (out / "depsly" / "LICENSE").is_file()
    # Only the npm-hosted platforms get packages; the rest come from GitHub Releases.
    assert sorted(p.name for p in out.iterdir()) == sorted([*build_npm.NPM_PLATFORMS, "depsly"])


def test_launcher_records_every_release_archive_checksum(tmp_path):
    out = _build(tmp_path)
    checksums = json.loads((out / "depsly" / "bin" / "checksums.json").read_text())
    assert checksums["version"] == "1.2.3"
    assert sorted(checksums["assets"]) == sorted(build_npm.PLATFORMS)
    for key, asset in checksums["assets"].items():
        data = (tmp_path / "archives" / f"depsly-{key}.tar.gz").read_bytes()
        assert asset == {"file": f"depsly-{key}.tar.gz", "sha256": hashlib.sha256(data).hexdigest()}


def test_missing_release_archive_fails(tmp_path):
    archives = _fake_archives(tmp_path / "archives", ["win32-x64"])
    bins = _fake_builds(tmp_path / "bins")
    with pytest.raises(SystemExit, match="missing release archive for darwin-arm64"):
        build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--archives", str(archives), "--out", str(tmp_path / "out")])


def test_binaries_without_archives_is_an_error(tmp_path):
    with pytest.raises(SystemExit):
        build_npm.main(["--version", "1.0.0", "--binaries", str(_fake_builds(tmp_path / "bins")), "--out", str(tmp_path / "out")])


def test_every_platform_package_can_still_be_built(tmp_path):
    out = _build(tmp_path, *[arg for key in build_npm.PLATFORMS for arg in ("--only", key)])
    launcher = json.loads((out / "depsly" / "package.json").read_text())
    assert launcher["optionalDependencies"] == {f"@depsly/{key}": "1.2.3" for key in build_npm.PLATFORMS}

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
    archives = _fake_archives(tmp_path / "archives")
    build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--archives", str(archives), "--out", str(out), "--only", "darwin-arm64"])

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
    archives = _fake_archives(tmp_path / "archives")
    with pytest.raises(SystemExit, match="outside the build"):
        build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--archives", str(archives), "--out", str(tmp_path / "out"), "--only", "linux-x64"])


def test_missing_platform_binary_fails(tmp_path):
    bins = _fake_builds(tmp_path / "bins", ["linux-x64"])
    archives = _fake_archives(tmp_path / "archives")
    with pytest.raises(SystemExit, match="missing binary for win32-x64"):
        build_npm.main(["--version", "1.0.0", "--binaries", str(bins), "--archives", str(archives), "--out", str(tmp_path / "out")])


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


def _launcher_env(**extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DEPSLY_")}
    return {**env, **extra}


def _copy_launcher(root: Path, checksums: dict | None = None) -> Path:
    launcher = root / "node_modules" / "depsly" / "bin" / "depsly.js"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "npm" / "depsly" / "bin" / "depsly.js", launcher)
    if checksums is not None:
        (launcher.parent / "checksums.json").write_text(json.dumps(checksums), encoding="utf-8")
    return launcher


@pytest.mark.skipif(node is None, reason="needs node")
def test_launcher_explains_a_missing_binary_package(tmp_path):
    launcher = _copy_launcher(tmp_path)
    completed = subprocess.run([node, str(launcher), "--help"], capture_output=True, text=True, env=_launcher_env())
    assert completed.returncode == 1
    assert "pip install depsly" in completed.stderr
    assert completed.stderr.startswith("depsly: ")


class _ReleaseServer:
    """Serves a folder over HTTP on localhost and counts requests."""

    def __init__(self, root: Path):
        self.requests: list[str] = []
        server = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                server.requests.append(self.path)

        class Server(http.server.ThreadingHTTPServer):
            def server_bind(self):
                # Skip HTTPServer's reverse DNS lookup of the host, which can take seconds.
                socketserver.TCPServer.server_bind(self)
                self.server_name, self.server_port = self.server_address[:2]

        self.httpd = Server(("127.0.0.1", 0), functools.partial(Handler, directory=str(root)))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _node_platform_key() -> str:
    return subprocess.run([node, "-p", "process.platform + '-' + process.arch"], capture_output=True, text=True, check=True).stdout.strip()


def _release_archive(path: Path) -> bytes:
    """A tar.gz shaped like the release archive, with a shell script as the binary."""
    script = b'#!/bin/sh\necho "downloaded:$*"\nexit 4\n'
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data, mode in (("./depsly", script, 0o755), ("./_internal/lib.so", b"lib", 0o644)):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buffer.getvalue())
    return buffer.getvalue()


@pytest.fixture
def release(tmp_path):
    """A launcher with checksums.json, a local "GitHub Releases" server and a cache folder."""
    if node is None or os.name == "nt":
        pytest.skip("needs node and a POSIX shell")
    key = _node_platform_key()
    if key not in build_npm.PLATFORMS:
        pytest.skip(f"no release archive for {key}")
    data = _release_archive(tmp_path / "site" / "v9.9.9" / f"depsly-{key}.tar.gz")
    checksums = {"version": "9.9.9", "assets": {key: {"file": f"depsly-{key}.tar.gz", "sha256": hashlib.sha256(data).hexdigest()}}}
    server = _ReleaseServer(tmp_path / "site")
    launcher = _copy_launcher(tmp_path / "project", checksums)
    cache = tmp_path / "cache"

    def run(*args: str, **env: str):
        full_env = _launcher_env(DEPSLY_DOWNLOAD_BASE=server.base, DEPSLY_CACHE_DIR=str(cache), **env)
        return subprocess.run([node, str(launcher), *args], capture_output=True, text=True, env=full_env, timeout=60)

    yield type("Release", (), {"run": staticmethod(run), "server": server, "cache": cache, "key": key, "launcher": launcher})
    server.close()


def test_launcher_downloads_checks_and_caches_the_release_binary(release):
    first = release.run("analyze", "a b.json")
    assert first.returncode == 4, first.stderr
    assert first.stdout.strip() == "downloaded:analyze a b.json"
    assert "downloading" in first.stderr and "checked sha256" in first.stderr
    assert release.server.requests == [f"/v9.9.9/depsly-{release.key}.tar.gz"]
    assert (release.cache / "9.9.9" / release.key / "depsly").is_file()
    assert not [p for p in (release.cache / "9.9.9").iterdir() if ".partial-" in p.name]

    # Second run: served from the cache, no network, no messages.
    release.server.close()
    second = release.run("--help")
    assert second.returncode == 4
    assert second.stdout.strip() == "downloaded:--help"
    assert second.stderr == ""


def test_launcher_refuses_a_download_with_the_wrong_checksum(release):
    checksums_file = release.launcher.parent / "checksums.json"
    checksums = json.loads(checksums_file.read_text())
    checksums["assets"][release.key]["sha256"] = "0" * 64
    checksums_file.write_text(json.dumps(checksums))

    completed = release.run("--help")
    assert completed.returncode == 1
    assert "does not match its published checksum" in completed.stderr
    assert "pip install depsly" in completed.stderr
    # Rejected before anything is written to the cache.
    assert not (release.cache / "9.9.9").exists()


def test_launcher_reports_a_failed_download(release):
    for archive in (release.cache.parent / "site" / "v9.9.9").iterdir():
        archive.unlink()
    completed = release.run("--help")
    assert completed.returncode == 1
    assert "HTTP 404" in completed.stderr


def test_launcher_can_be_told_not_to_download(release):
    completed = release.run("--help", DEPSLY_NO_DOWNLOAD="1")
    assert completed.returncode == 1
    assert "DEPSLY_NO_DOWNLOAD=1" in completed.stderr
    assert release.server.requests == []


def test_launcher_prefers_an_installed_platform_package(release):
    pkg = release.launcher.parent.parent.parent / f"@depsly/{release.key}"
    (pkg / "bin").mkdir(parents=True)
    (pkg / "package.json").write_text(json.dumps({"name": f"@depsly/{release.key}", "version": "9.9.9"}))
    binary = pkg / "bin" / "depsly"
    binary.write_text('#!/bin/sh\necho "from-npm:$*"\n', encoding="utf-8")
    binary.chmod(0o755)

    completed = release.run("x")
    assert completed.returncode == 0
    assert completed.stdout.strip() == "from-npm:x"
    assert release.server.requests == []
