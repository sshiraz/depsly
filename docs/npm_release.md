# npm Release

Depsly is a Python CLI, but JavaScript teams can run it with `npx depsly`
without installing Python. This document covers how that works, the one-time
setup, and how to release.

## How it works

- `release/build_binary.py` uses PyInstaller to build a standalone folder
  (`depsly` or `depsly.exe` plus `_internal/`) that bundles Python, click and
  PyYAML.
- Each platform's build is published as its own npm package:
  `@depsly/darwin-arm64`, `@depsly/darwin-x64`, `@depsly/linux-arm64`,
  `@depsly/linux-x64` and `@depsly/win32-x64`. Each declares `os`, `cpu` and,
  on Linux, `libc`, so npm installs only the one that matches the machine.
- The `depsly` package is a small launcher (`npm/depsly/bin/depsly.js`). It
  lists the platform packages as `optionalDependencies` at the same exact
  version, finds the installed binary and runs it with the user's arguments.
- No package has an install script, and none downloads anything at install
  time. Security scanners flag install scripts, and Depsly's buyers run them.
- `.github/workflows/release-npm.yml` builds all five platforms, smoke tests
  each binary, smoke tests the packed packages through `npx` on Linux, then
  publishes with npm trusted publishing. That needs no stored npm token and
  attaches provenance to every package.

### Choices and their reasons

- **Folder build, not single file.** A single-file PyInstaller binary unpacks
  itself to a new temp folder on every run, and macOS re-checks those files
  each time: about 3 s per command. The folder build takes about 3 s once,
  on first run, then about 0.05 s.
- **Symlinks are resolved.** npm drops symlinks from packages. The macOS build
  has some inside `Python.framework`; `release/build_npm_packages.py` copies
  the file the loader needs and drops the rest.
- **Linux builds on Ubuntu 22.04**, so the binary needs glibc 2.35 or newer.
  Alpine and other musl systems are not supported; the launcher says so and
  points to `pip install depsly`.
- **The size:** about 10 MB to download and 26 MB on disk per platform,
  because Python is bundled. `npx` caches it after the first run.

### Known risks

- Windows Defender sometimes flags PyInstaller binaries as false positives.
  If users report it, submit the binary to Microsoft as a false positive.
- The macOS binaries are signed ad hoc, not notarized. Files that npm
  installs are not quarantined, so Gatekeeper does not block them; a binary
  downloaded in a browser would be.

## One-time setup

The `depsly` package already exists (placeholder 0.0.1). The `@depsly` org
exists, and the platform packages need to be created once before trusted
publishing can be turned on for them.

1. **Publish placeholder platform packages by hand.** From the repo root:

   ```bash
   python release/build_npm_packages.py --version 0.0.1 --bootstrap --out npm-dist
   for dir in npm-dist/*/; do (cd "$dir" && npm publish --access public); done
   rm -rf npm-dist
   ```

   Each publish asks you to approve it with your passkey in the browser.

2. **Create the GitHub environment.** In the depsly repo, go to Settings,
   then Environments, and create one named `npm`. Add yourself as a required
   reviewer if every npm release should wait for your approval.

3. **Turn on trusted publishing for all six packages.** On npmjs.com, open
   each of `depsly` and the five `@depsly/*` packages, then Settings, then
   Trusted Publisher, and choose GitHub Actions:
   - Organization or user: `sshiraz`
   - Repository: `depsly`
   - Workflow filename: `release-npm.yml`
   - Environment: `npm`

4. **Lock down token publishing.** On the same settings page, set publishing
   access to require 2FA and disallow tokens. Trusted publishing still works,
   and a leaked token cannot publish.

## Releasing

1. Bump the version in both `pyproject.toml` and `core/export.py`
   (`TOOL_VERSION`). The workflow refuses to run if they differ or if the tag
   does not match.
2. Commit, then tag and push:

   ```bash
   git tag v0.1.17
   git push origin v0.1.17
   ```

3. The workflow builds, tests and publishes all six npm packages. A version
   with a prerelease suffix such as `0.2.0-rc.1` is published under the `next`
   tag instead of `latest`.
4. Publish to PyPI as before (`python -m build`, then `twine upload`). That is
   still manual.

To check the pipeline without publishing, run the workflow by hand from the
Actions tab on any branch: it builds and smoke tests everything and runs
`npm publish --dry-run`. To retry a publish that failed partway, run it by hand
on the tag with "publish" ticked; versions already on npm are skipped.

After the first real release, mark the placeholder as superseded:

```bash
npm deprecate depsly@0.0.1 "Placeholder; install the latest version."
```

## Building locally

```bash
python -m venv .venv-release
.venv-release/bin/pip install -r release/requirements-build.txt
.venv-release/bin/python release/build_binary.py
.venv-release/bin/python release/smoke_test.py dist-bin/depsly/depsly
```

To test the npm packages for your own platform only:

```bash
mkdir -p bins/darwin-arm64 && cp -R dist-bin/depsly/ bins/darwin-arm64/
python release/build_npm_packages.py --version 0.1.17 --binaries bins \
  --out npm-dist --only darwin-arm64
```

Then `npm pack` each folder in `npm-dist/` and `npm install` both tarballs into
a scratch project.
