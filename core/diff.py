"""Structural diff between two lockfiles, down to individual packages.

`compare_scan_exports` compares aggregate counts from two saved scans. This
module works on the parsed lockfiles instead, so it can say which packages
changed and which direct dependency brought them in.
"""

from __future__ import annotations

import json
from pathlib import Path

from core.graph import build_graph, collect_transitive_deps, max_depth
from core.ingestion import IngestionError, parse_lockfile

# Synthetic node above the root and all workspace packages, so that a monorepo is
# walked in full. A NUL cannot occur in a package name, so it cannot collide.
_PROJECT_KEY = "\0project"
_MAX_LISTED = 10


def diff_lockfiles(before: Path, after: Path, *, include_dev: bool = True) -> dict:
    """Parse two lockfiles and return their structural diff."""
    notes = sorted({note for path in (before, after) for note in _lockfile_notes(path)})
    diff = diff_normalized(
        parse_lockfile(before, include_dev=include_dev),
        parse_lockfile(after, include_dev=include_dev),
        include_dev=include_dev,
    )
    diff["notes"] = notes
    return diff


def diff_normalized(before: dict, after: dict, *, include_dev: bool = True) -> dict:
    """Return the structural diff between two normalized lockfiles."""
    old = _project_facts(before, include_dev=include_dev)
    new = _project_facts(after, include_dev=include_dev)
    new_keys = new["keys"] - old["keys"]

    def brings_in(direct_keys: set[str]) -> int:
        reachable: set[str] = set()
        for key in direct_keys:
            reachable |= collect_transitive_deps(new["graph"], key)
        return len((reachable - direct_keys) & new_keys)

    direct_added, direct_updated = [], []
    for name, versions in new["direct"].items():
        previous = old["direct"].get(name)
        if previous == versions:
            continue
        introduced = {f"{name}@{version}" for version in versions - (previous or set())}
        entry = {"name": name, "after": sorted(versions), "brings_in": brings_in(introduced)}
        if previous is None:
            direct_added.append(entry)
        else:
            direct_updated.append({**entry, "before": sorted(previous)})

    def by_weight(entry: dict) -> tuple[int, str]:
        return (-entry["brings_in"], entry["name"])

    old_versions, new_versions = old["versions"], new["versions"]
    return {
        "summary": {
            metric: {
                "before": old["counts"][metric],
                "after": new["counts"][metric],
                "delta": new["counts"][metric] - old["counts"][metric],
            }
            for metric in old["counts"]
        },
        "direct": {
            "added": sorted(direct_added, key=by_weight),
            "removed": [
                {"name": name, "before": sorted(old["direct"][name])}
                for name in sorted(old["direct"].keys() - new["direct"].keys())
            ],
            "updated": sorted(direct_updated, key=by_weight),
        },
        "packages": {
            "added": _version_entries(new_versions, new_versions.keys() - old_versions.keys(), "after"),
            "removed": _version_entries(old_versions, old_versions.keys() - new_versions.keys(), "before"),
            "changed": [
                {
                    "name": name,
                    "before": sorted(old_versions[name]),
                    "after": sorted(new_versions[name]),
                }
                for name in sorted(old_versions.keys() & new_versions.keys())
                if old_versions[name] != new_versions[name]
            ],
        },
        "new_duplicates": [
            {
                "name": name,
                "before": sorted(old_versions.get(name, ())),
                "after": sorted(versions),
            }
            for name, versions in sorted(new_versions.items())
            if len(versions) > 1 and len(versions) > len(old_versions.get(name, ()))
        ],
    }


def _version_entries(versions: dict[str, set[str]], names: set[str], side: str) -> list[dict]:
    return [{"name": name, side: sorted(versions[name])} for name in sorted(names)]


def _project_facts(normalized: dict, *, include_dev: bool) -> dict:
    """Collect the third-party packages, direct dependencies and depth of one side."""
    packages = normalized["packages"]
    own = _own_package_keys(normalized)
    graph = build_graph(
        {
            "root": _PROJECT_KEY,
            "packages": {
                **packages,
                _PROJECT_KEY: {"name": _PROJECT_KEY, "version": "", "dependencies": sorted(own)},
            },
        }
    )

    # A lockfile lists dev packages whatever the flag, so only reachability can
    # exclude them. With dev included, every entry counts, even ones the graph
    # does not link (such as npm optional dependencies).
    keys = (set(packages) if include_dev else collect_transitive_deps(graph)) - own

    direct: dict[str, set[str]] = {}
    for own_key in own:
        for node in graph.nodes[own_key].dependencies:
            if node.key not in own:
                direct.setdefault(node.name, set()).add(node.version)

    versions: dict[str, set[str]] = {}
    for key in keys:
        versions.setdefault(packages[key]["name"], set()).add(packages[key]["version"])

    direct_count = sum(len(found) for found in direct.values())
    return {
        "graph": graph,
        "keys": keys,
        "direct": direct,
        "versions": versions,
        "counts": {
            "total": len(keys),
            "direct": direct_count,
            "transitive": len(keys) - direct_count,
            "max_depth": max_depth(graph) - 1,
            "duplicated": sum(1 for found in versions.values() if len(found) > 1),
        },
    }


def _own_package_keys(normalized: dict) -> set[str]:
    """Return keys of the project's own packages: its root and workspaces."""
    packages = normalized["packages"]
    own = {normalized["root"]}
    if "workspace_package_keys" in normalized:
        own.update(normalized["workspace_package_keys"])
        return own

    # package-lock.json lists a workspace under its source directory, plus a
    # version-less link to it under node_modules.
    own.update(
        key
        for key, info in packages.items()
        if any("node_modules" not in path.split("/") for path in info.get("install_paths", ()))
    )
    own_names = {packages[key]["name"] for key in own}
    own.update(
        key
        for key, info in packages.items()
        if info["version"] == "0.0.0" and info["name"] in own_names
    )
    return own


def _lockfile_notes(lockfile: Path) -> list[str]:
    """Return caveats for formats that do not record direct dependencies."""
    if lockfile.name == "yarn.lock":
        manifest_path = lockfile.with_name("package.json")
        if not manifest_path.exists():
            raise IngestionError(
                f"No package.json next to {lockfile}. yarn.lock does not record direct "
                "dependencies, so both lockfiles need their package.json beside them."
            )
        if json.loads(manifest_path.read_text(encoding="utf-8")).get("workspaces"):
            return [
                "yarn.lock does not record workspaces: only the root package.json "
                "is used to identify direct dependencies."
            ]
    elif lockfile.suffix == ".json":
        if json.loads(lockfile.read_text(encoding="utf-8")).get("lockfileVersion") == 1:
            return [
                "package-lock.json v1 does not record direct dependencies: "
                "hoisted packages are counted as direct."
            ]
    return []


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

_METRICS = (
    ("total", "Packages"),
    ("direct", "Direct"),
    ("transitive", "Transitive"),
    ("max_depth", "Max depth"),
    ("duplicated", "Packages with several versions"),
)


def render_diff_text(diff: dict) -> str:
    """Render a diff for the terminal."""
    lines = ["Dependency Diff", ""]
    for metric, label in _METRICS:
        row = diff["summary"][metric]
        lines.append(f"  {label}: {row['before']} -> {row['after']} ({row['delta']:+d})")
    for title, items in _sections(diff):
        lines += ["", f"{title}:"]
        lines += [f"  - {_clean(name)} {_clean(detail)}" for name, detail in items[:_MAX_LISTED]]
        if len(items) > _MAX_LISTED:
            lines.append(f"  ... and {len(items) - _MAX_LISTED} more (see --format json)")
    if not _has_changes(diff):
        lines += ["", "No dependency changes."]
    lines += [line for note in diff["notes"] for line in ("", f"Note: {note}")]
    return "\n".join(lines)


def render_diff_markdown(diff: dict) -> str:
    """Render a diff as Markdown for a pull request or CI job summary."""
    lines = ["## Depsly dependency diff", ""]
    if _has_changes(diff):
        lines += ["| Metric | Before | After | Change |", "| --- | ---: | ---: | ---: |"]
        for metric, label in _METRICS:
            row = diff["summary"][metric]
            lines.append(f"| {label} | {row['before']} | {row['after']} | {row['delta']:+d} |")
    else:
        lines.append("No dependency changes.")
    for title, items in _sections(diff):
        lines += ["", f"### {title}", ""]
        lines += [f"- {_code(name)} {_code(detail)}" for name, detail in items[:_MAX_LISTED]]
        if len(items) > _MAX_LISTED:
            lines.append(f"- ... and {len(items) - _MAX_LISTED} more")
    lines += [line for note in diff["notes"] for line in ("", f"> {note}")]
    lines += ["", "_Structural analysis only. Does not check vulnerabilities or runtime behavior._"]
    return "\n".join(lines)


def _has_changes(diff: dict) -> bool:
    return any(diff["direct"].values()) or any(diff["packages"].values())


def _sections(diff: dict) -> list[tuple[str, list[tuple[str, str]]]]:
    """Return non-empty (title, [(package, detail)]) sections in reading order."""
    direct = diff["direct"]

    def versions(entry: dict) -> str:
        return " -> ".join(", ".join(entry[side]) for side in ("before", "after") if entry.get(side))

    def weighted(entry: dict) -> str:
        count = entry["brings_in"]
        return f"{versions(entry)} (brings in {count} new package{'' if count == 1 else 's'})"

    sections = [
        ("New direct dependencies", [(e["name"], weighted(e)) for e in direct["added"]]),
        ("Updated direct dependencies", [(e["name"], weighted(e)) for e in direct["updated"]]),
        ("Removed direct dependencies", [(e["name"], versions(e)) for e in direct["removed"]]),
        ("New duplicate versions", [(e["name"], versions(e)) for e in diff["new_duplicates"]]),
        ("All added packages", [(e["name"], versions(e)) for e in diff["packages"]["added"]]),
        ("All removed packages", [(e["name"], versions(e)) for e in diff["packages"]["removed"]]),
        ("All version changes", [(e["name"], versions(e)) for e in diff["packages"]["changed"]]),
    ]
    return [(title, items) for title, items in sections if items]


def _clean(text: str) -> str:
    """Drop control characters: names come from a lockfile a stranger may have edited."""
    return "".join(char for char in text if char.isprintable())


def _code(text: str) -> str:
    """Quote untrusted text as inline code so it cannot inject Markdown."""
    return f"`{_clean(text).replace('`', '')}`"
