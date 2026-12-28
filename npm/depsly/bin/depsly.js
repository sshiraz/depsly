#!/usr/bin/env node
"use strict";

// Launcher for the depsly CLI. The CLI itself is a standalone binary built
// from the Python package. This file finds that binary and runs it with the
// user's arguments. It has no install script.
//
// Where the binary comes from, in order:
//   1. DEPSLY_BINARY, if set.
//   2. A platform package such as @depsly/win32-x64, if npm installed one (see
//      optionalDependencies in package.json).
//   3. The release archive for this platform on GitHub Releases, downloaded on
//      first run, checked against the SHA-256 recorded in checksums.json at
//      release time, unpacked into a cache folder and reused afterwards.
//      Set DEPSLY_NO_DOWNLOAD=1 to turn this off.

const { spawnSync } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const SUPPORTED = ["darwin-arm64", "darwin-x64", "linux-arm64", "linux-x64", "win32-x64"];
const PIP_HINT = "You can still install depsly with Python 3.11+:  pip install depsly";
const RELEASES = "https://github.com/sshiraz/depsly/releases/download";
const MAX_ARCHIVE_BYTES = 200 * 1024 * 1024;
const DOWNLOAD_TIMEOUT_MS = 5 * 60 * 1000;
const EXE = process.platform === "win32" ? "depsly.exe" : "depsly";

class LauncherError extends Error {}

function fail(message) {
  process.stderr.write(`depsly: ${message}\n${PIP_HINT}\n`);
  process.exit(1);
}

function isMusl() {
  if (process.platform !== "linux") return false;
  try {
    const report = process.report && process.report.getReport();
    return !(report && report.header && report.header.glibcVersionRuntime);
  } catch {
    return false;
  }
}

function platformKey() {
  const key = `${process.platform}-${process.arch}`;
  if (!SUPPORTED.includes(key)) {
    throw new LauncherError(`no prebuilt binary for ${key}. Supported: ${SUPPORTED.join(", ")}.`);
  }
  if (isMusl()) {
    throw new LauncherError(
      "prebuilt Linux binaries need glibc; musl systems such as Alpine are not supported yet."
    );
  }
  return key;
}

function installedPackageBinary(key) {
  try {
    const pkgDir = path.dirname(require.resolve(`@depsly/${key}/package.json`));
    return path.join(pkgDir, "bin", EXE);
  } catch {
    return null;
  }
}

function readChecksums() {
  try {
    return JSON.parse(fs.readFileSync(path.join(__dirname, "checksums.json"), "utf8"));
  } catch {
    return null;
  }
}

function cacheRoot() {
  if (process.env.DEPSLY_CACHE_DIR) return path.resolve(process.env.DEPSLY_CACHE_DIR);
  const home = os.homedir();
  if (process.platform === "win32") {
    return path.join(process.env.LOCALAPPDATA || path.join(home, "AppData", "Local"), "depsly", "Cache");
  }
  if (process.platform === "darwin") return path.join(home, "Library", "Caches", "depsly");
  return path.join(process.env.XDG_CACHE_HOME || path.join(home, ".cache"), "depsly");
}

async function download(url) {
  let response;
  try {
    response = await fetch(url, { redirect: "follow", signal: AbortSignal.timeout(DOWNLOAD_TIMEOUT_MS) });
  } catch (error) {
    const reason = error && error.cause ? error.cause.message || error.cause.code : error.message;
    throw new LauncherError(`could not download ${url}: ${reason}`);
  }
  if (!response.ok) {
    throw new LauncherError(`could not download ${url}: HTTP ${response.status}`);
  }
  const declared = Number(response.headers.get("content-length") || 0);
  if (declared > MAX_ARCHIVE_BYTES) {
    throw new LauncherError(`refusing to download ${url}: ${declared} bytes is larger than expected`);
  }
  const body = Buffer.from(await response.arrayBuffer());
  if (body.length > MAX_ARCHIVE_BYTES) {
    throw new LauncherError(`refusing ${url}: ${body.length} bytes is larger than expected`);
  }
  return body;
}

function extract(archive, dest) {
  // tar ships with macOS, Linux and Windows 10 and later. On Windows, use the
  // system copy: a GNU tar from Git Bash earlier on PATH misreads C:\ paths.
  const tar =
    process.platform === "win32"
      ? path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe")
      : "tar";
  const result = spawnSync(tar, ["-xzf", archive, "-C", dest], { stdio: ["ignore", "ignore", "pipe"] });
  if (result.error || result.status !== 0) {
    const detail = result.error ? result.error.message : String(result.stderr).trim();
    throw new LauncherError(`could not unpack the downloaded binary: ${detail}`);
  }
}

async function downloadedBinary(key) {
  const checksums = readChecksums();
  const asset = checksums && checksums.assets && checksums.assets[key];
  if (!asset) {
    throw new LauncherError(
      `the binary package @depsly/${key} is not installed and this release has no download for ${key}. ` +
        "If you installed with --omit=optional or --no-optional, reinstall without that flag."
    );
  }

  const dir = path.join(cacheRoot(), checksums.version, key);
  const binary = path.join(dir, EXE);
  if (fs.existsSync(binary)) return binary;

  if (process.env.DEPSLY_NO_DOWNLOAD === "1") {
    throw new LauncherError(
      `the ${key} binary is not cached and DEPSLY_NO_DOWNLOAD=1 is set. Unset it, or point ` +
        "DEPSLY_BINARY at a depsly binary."
    );
  }

  const base = (process.env.DEPSLY_DOWNLOAD_BASE || RELEASES).replace(/\/+$/, "");
  const url = `${base}/v${checksums.version}/${asset.file}`;
  process.stderr.write(`depsly: first run of ${checksums.version} on this machine; downloading the ${key} binary...\n`);

  const body = await download(url);
  const actual = crypto.createHash("sha256").update(body).digest("hex");
  if (actual !== asset.sha256) {
    throw new LauncherError(
      `the downloaded file does not match its published checksum, so it was not used.\n` +
        `  url:      ${url}\n  expected: sha256 ${asset.sha256}\n  got:      sha256 ${actual}`
    );
  }

  // Unpack into a private folder beside the final one, then rename it into
  // place, so an interrupted or concurrent first run never leaves half a
  // binary where the next run would find it.
  fs.mkdirSync(path.dirname(dir), { recursive: true });
  const staging = fs.mkdtempSync(`${dir}.partial-`);
  try {
    const archive = path.join(staging, asset.file);
    fs.writeFileSync(archive, body);
    const unpacked = path.join(staging, "unpacked");
    fs.mkdirSync(unpacked);
    extract(archive, unpacked);
    if (!fs.existsSync(path.join(unpacked, EXE))) {
      throw new LauncherError(`the downloaded archive has no ${EXE}`);
    }
    try {
      fs.renameSync(unpacked, dir);
    } catch (error) {
      // Another run finished first; use its copy.
      if (!fs.existsSync(binary)) throw error;
    }
  } finally {
    fs.rmSync(staging, { recursive: true, force: true });
  }
  process.stderr.write(`depsly: checked sha256 and saved to ${dir}\n`);
  return binary;
}

async function findBinary() {
  if (process.env.DEPSLY_BINARY) return process.env.DEPSLY_BINARY;
  const key = platformKey();
  return installedPackageBinary(key) || (await downloadedBinary(key));
}

function ensureExecutable(binary) {
  if (process.platform === "win32") return;
  try {
    fs.accessSync(binary, fs.constants.X_OK);
  } catch {
    try {
      fs.chmodSync(binary, 0o755);
    } catch {
      // Fall through: spawnSync reports a clear error if it still cannot run.
    }
  }
}

async function main() {
  let binary;
  try {
    binary = await findBinary();
  } catch (error) {
    fail(error instanceof LauncherError ? error.message : `unexpected error: ${error.stack || error}`);
  }
  ensureExecutable(binary);

  const result = spawnSync(binary, process.argv.slice(2), { stdio: "inherit", windowsHide: true });
  if (result.error) {
    fail(`could not run ${binary}: ${result.error.message}`);
  }
  if (result.signal) {
    process.kill(process.pid, result.signal);
  }
  process.exit(result.status === null ? 1 : result.status);
}

main();
