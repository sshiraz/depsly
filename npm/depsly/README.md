# depsly

Local-first structural dependency analysis for npm, Yarn and pnpm lockfiles.
It shows which dependencies matter, why a package is installed, what removing
one would affect, and what a branch changes.

```bash
npx depsly analyze package-lock.json        # counts, depth, fanout, risk score
npx depsly recommend package-lock.json      # what to review first
npx depsly trace package-lock.json lodash   # why a package is installed
npx depsly graph-html package-lock.json --open
```

Every command reads `package-lock.json` (npm v1-v3), `yarn.lock` (Yarn
Classic) or `pnpm-lock.yaml` locally. Add `--json` for scripts, and run
`npx depsly --help` or `npx depsly <command> --help` for every option.

## See what a branch changes

```bash
mkdir -p /tmp/base
git show main:package-lock.json > /tmp/base/package-lock.json
npx depsly diff /tmp/base/package-lock.json package-lock.json --format markdown
```

Keep the lockfile's own filename for the base copy. For `yarn.lock`, copy
`package.json` next to it as well. In GitHub Actions, append the output to
`$GITHUB_STEP_SUMMARY` to show it on the run page. The full example is in the
[README](https://github.com/sshiraz/depsly#add-a-dependency-summary-to-pull-requests-github-actions).

## About this package

This package runs a standalone build of the depsly CLI, so you do not need
Python. It works on macOS (arm64, x64), Linux with glibc (arm64, x64) and
Windows (x64). On anything else, such as Alpine Linux, install the Python
package instead: `pip install depsly`.

Where the binary comes from:

- **Windows:** npm installs it as the optional dependency `@depsly/win32-x64`.
- **macOS and Linux:** on first run, the launcher downloads the binary for
  your platform from this version's
  [GitHub Release](https://github.com/sshiraz/depsly/releases), checks it
  against the SHA-256 recorded in the npm package at release time, and keeps
  it in a cache folder (`~/Library/Caches/depsly` on macOS, `~/.cache/depsly`
  on Linux). Later runs use the cached copy and need no network. A file that
  does not match its checksum is never run.

The package has no install scripts. Each release is built and published from
GitHub Actions with npm provenance, so you can check which commit and workflow
produced it.

Settings:

- `DEPSLY_BINARY=/path/to/depsly` runs that binary instead.
- `DEPSLY_CACHE_DIR` changes where downloaded binaries are kept.
- `DEPSLY_NO_DOWNLOAD=1` turns off downloading, for machines that must not
  fetch anything at run time.

Telemetry is off unless you run `depsly telemetry enable`, and it never sends
lockfile contents or package names.

Source, docs and issues: https://github.com/sshiraz/depsly

MIT licensed. Copyright (c) 2026 Convologix LLC.
