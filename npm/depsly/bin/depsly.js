#!/usr/bin/env node
"use strict";

// Launcher for the depsly CLI. The CLI itself is a standalone binary built
// from the Python package; npm installs only the binary package that matches
// this machine (see optionalDependencies in package.json). This file finds
// that binary and runs it with the user's arguments. It has no install script
// and makes no network calls.

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const SUPPORTED = ["darwin-arm64", "darwin-x64", "linux-arm64", "linux-x64", "win32-x64"];
const PIP_HINT = "You can still install depsly with Python 3.11+:  pip install depsly";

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

function findBinary() {
  if (process.env.DEPSLY_BINARY) return process.env.DEPSLY_BINARY;

  const key = `${process.platform}-${process.arch}`;
  if (!SUPPORTED.includes(key)) {
    fail(`no prebuilt binary for ${key}. Supported: ${SUPPORTED.join(", ")}.`);
  }
  if (isMusl()) {
    fail("prebuilt Linux binaries need glibc; musl systems such as Alpine are not supported yet.");
  }

  const pkg = `@depsly/${key}`;
  let pkgDir;
  try {
    pkgDir = path.dirname(require.resolve(`${pkg}/package.json`));
  } catch {
    fail(
      `the binary package ${pkg} is not installed. It is an optional dependency, so it is ` +
        "skipped by --omit=optional or --no-optional; reinstall without that flag."
    );
  }
  return path.join(pkgDir, "bin", process.platform === "win32" ? "depsly.exe" : "depsly");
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

const binary = findBinary();
ensureExecutable(binary);

const result = spawnSync(binary, process.argv.slice(2), { stdio: "inherit", windowsHide: true });

if (result.error) {
  fail(`could not run ${binary}: ${result.error.message}`);
}
if (result.signal) {
  process.kill(process.pid, result.signal);
}
process.exit(result.status === null ? 1 : result.status);
