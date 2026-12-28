# 🚀 Depsly

**Depsly is a local-first dependency decision CLI for JavaScript/TypeScript projects.**

It helps you answer:

- What dependencies actually matter?
- What should I review first?
- Why is this transitive package even here?
- What happens if I remove something?

---

## 🧠 Why Depsly

Most dependency tools focus on:
- vulnerabilities
- compliance
- audit reports

Depsly focuses on:

> **Decision-making**

It combines:
- dependency graph analysis  
- structural impact simulation  
- feasibility-aware recommendations  
- saved scan history and comparison  

So you can decide **where to spend your time**.

---

## ✨ What Depsly Does

- Builds a full dependency graph from `package-lock.json`, `yarn.lock`, or `pnpm-lock.yaml`
- Shows what a branch or pull request changes in your dependencies
- Analyzes structural risk (depth, fanout, transitive exposure)
- Ranks dependencies by **impact × actionability**
- Explains why transitive dependencies exist
- Simulates structural impact of removing packages
- Exports normalized recommendation scans as JSON
- Saves scans locally for history and comparison
- Generates an interactive HTML dependency explorer with tree, path, and graph views
- Runs entirely **locally** (no code upload required)

---

## ⚡ Install

### npm, no Python needed

```bash
npx depsly analyze package-lock.json
```

Or install it into a project with `npm install --save-dev depsly`.

The npm package runs a standalone build of the same CLI on macOS (arm64,
x64), Linux with glibc (arm64, x64) and Windows (x64). On macOS and Linux it
downloads that build from this repo's GitHub Releases on first run, checks its
SHA-256 against the value recorded at release time, and caches it; on Windows
npm installs it directly. It has no install scripts and is published from
GitHub Actions with npm provenance. On other platforms, such as Alpine Linux,
use the Python package below.

---

### pipx

```bash
pipx install depsly
```

If needed:

```bash
pipx install --python python3.11 depsly
```

---

### Alternative (pip)

```bash
pip install depsly
```

Python 3.11 or newer is required.

---

### Supported lockfiles

| Lockfile | Versions |
| --- | --- |
| `package-lock.json` | npm lockfileVersion 1, 2 and 3 |
| `yarn.lock` | Yarn Classic (v1). Reads `package.json` next to it |
| `pnpm-lock.yaml` | pnpm, including workspaces |

Every command reads the lockfile locally. Nothing is installed and no network
calls are made.

---

## 🚀 Quick Start

Replace `package-lock.json` in the examples below with `yarn.lock` or
`pnpm-lock.yaml` if your project uses those lockfiles. With npm, put `npx`
in front of each command, for example `npx depsly analyze package-lock.json`.

### Analyze your dependency graph

```bash
depsly analyze package-lock.json
```

JSON export:

```bash
depsly analyze package-lock.json --json
```

---

### Get prioritized recommendations

```bash
depsly recommend package-lock.json
```

JSON export:

```bash
depsly recommend package-lock.json --json
```

---

### Trace why a package exists

```bash
depsly trace package-lock.json @babel/core@7.29.0
```

JSON export:

```bash
depsly trace package-lock.json @babel/core@7.29.0 --json
```

---

### Preview structural impact of removal

```bash
depsly simulate-remove package-lock.json eslint@9.39.4
```

JSON export:

```bash
depsly simulate-remove package-lock.json eslint@9.39.4 --json
```

---

### Save and compare scans over time

```bash
depsly save-scan package-lock.json
depsly list-scans --project frontend
depsly compare-scans ~/.depsly/scans/frontend-2026-04-11T10-15-43Z.json ~/.depsly/scans/frontend-2026-04-12T09-20-00Z.json
```

---

### See what a branch changes

```bash
mkdir -p /tmp/base
git show main:package-lock.json > /tmp/base/package-lock.json
depsly diff /tmp/base/package-lock.json package-lock.json
```

Lists added, removed and updated packages, new duplicate versions, and how many
new packages each direct dependency brings in. Use `--format markdown` for a pull
request or CI summary, or `--format json` for scripts.

Keep the lockfile's own filename (`package-lock.json`, `yarn.lock` or
`pnpm-lock.yaml`) for the base copy, because Depsly picks the parser from the
filename. For `yarn.lock`, copy `package.json` next to it as well:

```bash
git show main:package.json > /tmp/base/package.json
```

`diff` exits with status 0 whatever changed, so it reports and does not block a
merge.

---

### Add a dependency summary to pull requests (GitHub Actions)

```yaml
name: Dependency diff
on: pull_request

jobs:
  depsly:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-node@v4
        with:
          node-version: 22
      - name: Summarize dependency changes
        run: |
          mkdir -p /tmp/base
          git show "origin/${{ github.base_ref }}:package-lock.json" > /tmp/base/package-lock.json
          npx --yes depsly diff /tmp/base/package-lock.json package-lock.json --format markdown >> "$GITHUB_STEP_SUMMARY"
```

The summary appears on the workflow run page. Change `package-lock.json` to your
lockfile's path if it lives in a subfolder.

---

### Open the dependency graph in your browser

```bash
depsly graph-html package-lock.json
```

The HTML report now opens in an Explorer-first surface:

- `Explorer` view for a readable collapsible dependency tree
- `Graph` view for neighborhood or full-graph relationship inspection
- `Path from root` in the sidebar to explain why a package exists
- Search, keyboard pan/zoom, and box-zoom controls for graph inspection

---

## 🧪 Example Output

```text
Depsly Recommendations
Project: frontend
Packages analyzed: 204

1. eslint@9.39.4
   Action: REVIEW
   Actionability: MEDIUM
   Reason confidence: HIGH
   Impact: 35%
   Classification: Direct (root dev dependency)

   Why:
     - Direct dependency from root devDependencies
     - Structural impact: 35% (71 packages). Verify whether this dependency is still required
```

---

## 🧭 How to Read the Output

### Action
What Depsly suggests:

- REVIEW → investigate before changing  
- REMOVE → strong candidate to remove  
- TRACE_UPSTREAM → change parent dependency instead  
- DEFER → low priority  

---

### Actionability
How easy it is to change:

- HIGH → easy to modify  
- MEDIUM → moderate effort  
- LOW → difficult or risky  

---

### Impact
Percentage of your dependency graph affected.

---

### Reason confidence
How strong the structural signal is:

- HIGH → direct + clear signals  
- MEDIUM → inferred from structure  
- LOW → limited information  

---

## 🔁 Typical Workflow

```text
analyze → recommend → trace → simulate-remove
                 ↓
              save-scan → list-scans → compare-scans
                 ↓
              graph-html
```

When reviewing a branch or pull request, use `diff` on the base and new
lockfiles.

---

## 📖 Command Reference

| Command | What it does | Options |
| --- | --- | --- |
| `analyze LOCKFILE` | Package counts, depth, fanout, blast radius and a project risk score (0-100) | `--json`, `--fanout-limit N` (default 10) |
| `recommend LOCKFILE` | Ranks packages and suggests an action for each | `--json`, `--limit N` (default 10) |
| `trace LOCKFILE PACKAGE` | Shortest paths from your project to a package, to show why it is installed | `--json`, `--max-paths N` (default 3) |
| `simulate-remove LOCKFILE PACKAGE` | Packages that would no longer be needed if one were removed. Does not change any files | `--json` |
| `diff BEFORE AFTER` | Added, removed and updated packages between two lockfiles | `--format text\|json\|markdown` |
| `save-scan LOCKFILE` | Saves the `recommend --json` result to `~/.depsly/scans/` | `--limit N` (default 10) |
| `list-scans` | Lists saved scans by project and date | `--project NAME` |
| `compare-scans BEFORE AFTER` | Compares totals, depth and top recommendation between two saved scans | `--json` |
| `graph-html LOCKFILE` | Writes an interactive HTML explorer, by default next to the lockfile | `--output PATH`, `--open` |
| `telemetry status\|enable\|disable` | Shows or changes the opt-in usage telemetry setting | |
| `support` | Shows how to support development | |

`PACKAGE` is a name (`lodash`) or a name and version (`lodash@4.17.21`).

Every lockfile command includes devDependencies by default. Pass `--no-dev` to
leave them out.

Environment variables:

- `DEPSLY_HOME` sets where saved scans and settings are kept (default `~/.depsly`).
- `DEPSLY_TELEMETRY=0` turns telemetry off whatever the saved setting.

---

## ⚠️ Important

Structural analysis only.  
Does not guarantee install, build, or runtime correctness.

---

## 🔐 Why Local-First Matters

- No source code upload  
- No account required  
- No rate limits  
- Fully deterministic  

---

## 📊 Telemetry

Telemetry is off unless you turn it on with `depsly telemetry enable`. When on,
it sends anonymous command-level events, such as which command ran, whether it
succeeded and a rough project-size bucket. It never sends lockfile contents,
package names or file paths. Run `depsly telemetry show-sample` to see an
example event, and read [TELEMETRY.md](TELEMETRY.md) for the full list of fields.

---

## 🎯 Philosophy

Depsly is not a scanner.

It is a:

**Dependency decision support system**

---

## 📚 Docs

Run the CLI help to explore all commands and options:

```bash
depsly --help
```

For command-specific help:

```bash
depsly analyze --help
depsly recommend --help
depsly trace --help
depsly simulate-remove --help
depsly save-scan --help
depsly list-scans --help
depsly compare-scans --help
depsly diff --help
depsly graph-html --help
depsly telemetry --help
```

See also the [command reference](#-command-reference) above.

---

## 🚧 Status

Early release (v0.1.18)

Core features are stable:
- analyze
- analyze --json
- recommend
- recommend --json
- trace
- trace --json
- simulate-remove
- simulate-remove --json
- save-scan
- list-scans
- compare-scans
- diff, with text, JSON and Markdown output
- npm package (`npx depsly`) for macOS, Linux (glibc) and Windows
- package-lock.json v1, v2 and v3 support
- yarn.lock (Yarn Classic v1) support
- pnpm-lock.yaml support
- graph-html
  Explorer-first HTML report with collapsible tree, path view, and neighborhood graph
- telemetry
  Opt-in anonymous command-level usage telemetry with local queueing, batch flush, and reference ingest/reporting tooling
- scripts/scan_repos.py batch workflow

---

## ☕ Support Depsly

Find Depsly useful? [Buy me a coffee](https://buymeacoffee.com/depsly) to help
support ongoing development. The CLI remains free and open source.

You can also find the link with `depsly support` or `depsly --help`.

---

## 💬 Feedback

If you try Depsly on your project, I’d love to hear:
- what felt useful
- what felt off
- what you expected but didn’t see

Email: info+depsly@convologix.com
or open an issue on GitHub: https://github.com/sshiraz/depsly

Even a quick note or screenshot is incredibly helpful.

I read every message.

---

## 🏁 Summary

Depsly helps you move from:

“I have 200 dependencies…”

to:

“Here’s exactly what I should look at first.”

---

## License

MIT. Copyright (c) 2026 Convologix LLC. See [LICENSE](LICENSE).
