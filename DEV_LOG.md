# Dev Log

## 2026-04-05
- Initialized docs system
- Added initial FastAPI + Vite project scaffold
- Added core dependency graph engine
- Added package-lock ingestion
- Added structural graph analysis and CLI entry point
- Added headline project risk scoring to CLI output

## 2026-04-06
- Expanded CLI reporting with score breakdowns, concentration, and suggested actions
- Added blast radius analysis and ranking
- Added `simulate-remove` structural what-if analysis
- Extracted scoring to `core/scoring.py`
- Added JSON output for `depsly analyze`

## 2026-04-07
- Added implemented feature history document with commit IDs
- Updated feature inventory to match shipped functionality
- Tightened removal-impact analysis to reuse computed affected nodes instead of repeated per-dependent traversal
- Added shared simulation API and deterministic trace engine
- Added recommendation engine with package ranking based on impact and feasibility
- Added discrete actionability and reason-confidence labels for recommendation UX

## 2026-04-08
- Added shipped `depsly recommend` CLI output with project header, summary, priority cues, contextual next steps, and scoring-version display
- Added shipped `depsly trace` CLI command for deterministic shortest-path inspection
- Improved human-readable `depsly analyze` output with direct/transitive blast-radius labeling and guidance to `recommend` and `trace`
- Updated packaging metadata and README for `pipx`/PyPI release preparation
- Reduced duplicate simulation work during recommendation generation by reusing precomputed impact data

## 2026-12-18
- Fixed `pnpm-lock.yaml` parsing for lockfiles written by newer pnpm as two YAML documents (pnpm's own env lockfile, then the project lockfile). The env document is skipped; a file with more than one project document is rejected with a clear error. Previously these failed with "Invalid pnpm-lock.yaml". Verified against the public directus/directus and ckeditor/ckeditor5 lockfiles.
- pnpm peer-dependency variants (e.g. `foo@5.4.0(supports-color@7.2.0)`) now collapse into one `name@version` node with the union of their dependencies; the suffix no longer appears in output.
- pnpm ingestion now reports `workspace_package_keys`, and `recommend` skips the project's own workspace packages (previously a Directus workspace package was the top removal recommendation).
- Fixed double-counting of direct dependencies: `transitive_dependency_count` now counts packages reachable only through other packages (as documented in `docs/app_integration_contract.md`), so "Root-reachable total" = direct + transitive. Previously direct dependencies were counted in both, e.g. React's repo reported 1,142 reachable packages instead of 1,030. JSON `transitive` / `transitive_dependencies` values drop by the direct count; scans saved with 0.1.15 or earlier will show that drop in `compare-scans`.
