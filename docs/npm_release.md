# npm Release

Depsly is a Python CLI, but JavaScript teams can run it with `npx depsly`
without installing Python. This document covers how that works, the one-time
setup, and how to release.

## How it works

- `release/build_binary.py` uses PyInstaller to build a standalone folder
  (`depsly` or `depsly.exe` plus `_internal/`) that bundles Python, click and
  PyYAML.
- Every platform's build is attached to the GitHub Release for the tag as
  `depsly-<platform>.tar.gz`, with a `SHA256SUMS` file.
- The `depsly` npm package is a small launcher (`npm/depsly/bin/depsly.js`)
  that finds the binary and runs it with the user's arguments. It looks, in
  order, at `DEPSLY_BINARY`; an installed platform package; then the GitHub
  Release. It downloads the archive for its platform on first run, checks it
  against `bin/checksums.json` (the SHA-256 of every archive, written at
  release time and covered by npm provenance), unpacks it into a cache folder
  and reuses it afterwards. A file that does not match is never run.
- Windows is also published as an npm package, `@depsly/win32-x64`, which the
  launcher lists as an optional dependency, so Windows installs need no
  download at run time. `NPM_PLATFORMS` in `release/build_npm_packages.py`
  lists the platforms published this way.
- No package has an install script. Security scanners flag install scripts,
  and Depsly's buyers run them.
- `.github/workflows/release-npm.yml` builds all five platforms, smoke tests
  each binary, smoke tests the launcher's download path through `npx` on
  Linux against a local copy of the release, creates the GitHub Release, then
  publishes with npm trusted publishing. That needs no stored npm token and
  attaches provenance to every package.

### Why macOS and Linux come from GitHub Releases

At 0.1.17, npm's publish-time malware scan blocked `@depsly/darwin-arm64`,
`@depsly/darwin-x64`, `@depsly/linux-arm64` and `@depsly/linux-x64` (most
likely because they are PyInstaller bundles) and suspended their trusted
publishers. The Windows package and the launcher passed. A reinstatement
request is open with npm. Until npm restores those packages, those platforms
are served from GitHub Releases; if it does, they can go back on npm by adding
them to `NPM_PLATFORMS`, and the launcher will prefer the npm package again.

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
  because Python is bundled. `npx` caches the npm package, and the launcher
  caches a downloaded binary per version (`~/Library/Caches/depsly`,
  `~/.cache/depsly` or `%LOCALAPPDATA%\depsly\Cache`; `DEPSLY_CACHE_DIR`
  overrides it). Old versions' folders are not cleaned up automatically.
- **Run-time download, not install-time.** Downloading in an install script
  is what scanners flag. The launcher downloads only when it is first run,
  only from the release named in its own `checksums.json`, and only runs the
  file if its SHA-256 matches. `DEPSLY_NO_DOWNLOAD=1` turns it off; behind a
  proxy that Node does not pick up, set `DEPSLY_BINARY` or use pip.
  `DEPSLY_DOWNLOAD_BASE` points it at a mirror; the checksum still applies.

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

3. **Turn on trusted publishing for the published packages** (`depsly` and
   those in `NPM_PLATFORMS`). On npmjs.com, open each one, then Settings,
   then Trusted Publisher, and choose GitHub Actions:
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

3. The workflow builds and tests everything, creates the GitHub Release with
   the five archives, then publishes the npm packages. A version with a
   prerelease suffix such as `0.2.0-rc.1` is published under the `next` tag
   instead of `latest`, and its GitHub Release is marked as a prerelease.
   The publish job needs `contents: write` for the release; it runs only
   after the `npm` environment's approval.
4. Publish to PyPI as before (`python -m build`, then `twine upload`). That is
   still manual.

To check the pipeline without publishing, run the workflow by hand from the
Actions tab on any branch: it builds and smoke tests everything and runs
`npm publish --dry-run`. To retry a publish that failed partway, run it by hand
on the tag with "publish" ticked; versions already on npm are skipped, and an
existing GitHub Release is reused if its `SHA256SUMS` matches. If the builds
were redone (new artifacts) before the launcher reached npm, delete the
GitHub Release first, because the launcher pins the archives' checksums.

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

To test the launcher's download path with your own build, put an archive for
each platform in a folder (copies of yours will do for the others; only your
platform's is downloaded), build the packages, and serve the archives as a
stand-in for GitHub Releases:

```bash
mkdir -p bins/darwin-arm64 archives site/v0.1.18
cp -R dist-bin/depsly/ bins/darwin-arm64/
tar -czf archives/depsly-darwin-arm64.tar.gz -C dist-bin/depsly .
for k in darwin-x64 linux-arm64 linux-x64 win32-x64; do
  cp archives/depsly-darwin-arm64.tar.gz archives/depsly-$k.tar.gz
done
cp archives/*.tar.gz site/v0.1.18/
python release/build_npm_packages.py --version 0.1.18 --binaries bins \
  --archives archives --out npm-dist --only darwin-arm64
python -m http.server 8765 --directory site &
```

Then `npm pack npm-dist/depsly`, `npm install` the tarball into a scratch
project, and run `DEPSLY_DOWNLOAD_BASE=http://127.0.0.1:8765 npx depsly --help`.
Installing only the launcher tarball leaves the platform package out, so the
launcher takes the download path.
