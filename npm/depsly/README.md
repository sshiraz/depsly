# depsly

Local-first structural dependency analysis for npm, Yarn and pnpm lockfiles.

```
npx depsly analyze package-lock.json
npx depsly recommend package-lock.json
npx depsly diff main.package-lock.json package-lock.json --format markdown
```

Run `npx depsly --help` for every command.

This package runs a standalone build of the depsly CLI, so you do not need
Python. npm installs only the binary for your platform: macOS (arm64, x64),
Linux with glibc (arm64, x64) and Windows (x64). On anything else, install the
Python package instead: `pip install depsly`.

The package has no install scripts. Each release is built and published from
GitHub Actions with npm provenance, so you can check which commit and workflow
produced it.

Source, docs and issues: https://github.com/sshiraz/depsly

MIT licensed. Copyright (c) 2026 Convologix LLC.
