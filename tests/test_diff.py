"""Tests for the lockfile diff and the diff CLI command."""

import json

import pytest
from click.testing import CliRunner

from cli import cli
from core.diff import diff_lockfiles, render_diff_markdown, render_diff_text
from core.ingestion import IngestionError
from core.telemetry_ingest import ALLOWED_COMMANDS


def _npm(directory, packages, **root):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "package-lock.json"
    lock = {
        "name": "demo",
        "lockfileVersion": 3,
        "packages": {"": {"name": "demo", "version": "1.0.0", **root}, **packages},
    }
    path.write_text(json.dumps(lock))
    return path


def _pkg(version="1.0.0", **deps):
    return {"version": version, "dependencies": deps}


BASE = {"node_modules/a": _pkg(b="^1"), "node_modules/b": _pkg()}
HEAD = {
    **BASE,
    "node_modules/c": _pkg(b="^2", d="^1"),
    "node_modules/c/node_modules/b": _pkg("2.0.0"),
    "node_modules/d": _pkg(),
}


@pytest.fixture
def locks(tmp_path):
    return (
        _npm(tmp_path / "base", BASE, dependencies={"a": "^1"}),
        _npm(tmp_path / "head", HEAD, dependencies={"a": "^1", "c": "^1"}),
    )


def test_attributes_new_packages_to_the_new_direct_dependency(locks):
    diff = diff_lockfiles(*locks)

    assert diff["direct"]["added"] == [{"name": "c", "after": ["1.0.0"], "brings_in": 2}]
    assert diff["direct"]["updated"] == diff["direct"]["removed"] == []
    assert [entry["name"] for entry in diff["packages"]["added"]] == ["c", "d"]
    assert diff["packages"]["changed"] == [
        {"name": "b", "before": ["1.0.0"], "after": ["1.0.0", "2.0.0"]}
    ]
    assert diff["new_duplicates"] == diff["packages"]["changed"]
    assert diff["summary"] == {
        "total": {"before": 2, "after": 5, "delta": 3},
        "direct": {"before": 1, "after": 2, "delta": 1},
        "transitive": {"before": 1, "after": 3, "delta": 2},
        "max_depth": {"before": 2, "after": 2, "delta": 0},
        "duplicated": {"before": 0, "after": 1, "delta": 1},
    }


def test_reverse_diff_reports_removals(locks):
    base, head = locks
    diff = diff_lockfiles(head, base)

    assert diff["direct"]["removed"] == [{"name": "c", "before": ["1.0.0"]}]
    assert [entry["name"] for entry in diff["packages"]["removed"]] == ["c", "d"]
    assert diff["new_duplicates"] == []


def test_updated_direct_dependency_counts_only_new_packages(tmp_path):
    base = _npm(tmp_path / "base", BASE, dependencies={"a": "^1"})
    head = _npm(
        tmp_path / "head",
        {"node_modules/a": _pkg("2.0.0", b="^1", e="^1"), "node_modules/b": _pkg(), "node_modules/e": _pkg()},
        dependencies={"a": "^2"},
    )

    assert diff_lockfiles(base, head)["direct"]["updated"] == [
        {"name": "a", "before": ["1.0.0"], "after": ["2.0.0"], "brings_in": 1}
    ]


def test_same_lockfile_has_no_changes(locks):
    diff = diff_lockfiles(locks[1], locks[1])

    assert "No dependency changes." in render_diff_text(diff)
    assert "No dependency changes." in render_diff_markdown(diff)


def test_no_dev_ignores_dev_only_changes(tmp_path):
    base = _npm(tmp_path / "base", BASE, dependencies={"a": "^1"})
    head = _npm(
        tmp_path / "head",
        {**BASE, "node_modules/tool": _pkg()},
        dependencies={"a": "^1"},
        devDependencies={"tool": "^1"},
    )

    assert diff_lockfiles(base, head)["summary"]["total"]["delta"] == 1
    assert diff_lockfiles(base, head, include_dev=False)["summary"]["total"]["delta"] == 0


def test_unlinked_optional_packages_are_still_reported(tmp_path):
    base = _npm(tmp_path / "base", BASE, dependencies={"a": "^1"})
    head = _npm(
        tmp_path / "head", {**BASE, "node_modules/native": _pkg()}, dependencies={"a": "^1"}
    )

    assert diff_lockfiles(base, head)["packages"]["added"] == [{"name": "native", "after": ["1.0.0"]}]


def test_npm_workspace_dependency_is_direct_and_workspace_is_not_third_party(tmp_path):
    def workspace(**deps):
        return {
            "packages/web": {"name": "@demo/web", "version": "3.0.0", "dependencies": deps},
            "node_modules/@demo/web": {"resolved": "packages/web", "link": True},
        }

    base = _npm(tmp_path / "base", {**BASE, **workspace(a="^1")})
    head = _npm(tmp_path / "head", {**HEAD, **workspace(a="^1", c="^1")})
    diff = diff_lockfiles(base, head)

    assert diff["direct"]["added"] == [{"name": "c", "after": ["1.0.0"], "brings_in": 2}]
    assert diff["summary"]["total"]["before"] == 2


def _pnpm(directory, second_app_deps):
    directory.mkdir()
    path = directory / "pnpm-lock.yaml"
    path.write_text(
        "lockfileVersion: '9.0'\n"
        "importers:\n"
        "  .: {}\n"
        "  one/app:\n    dependencies:\n      a: {specifier: ^1, version: 1.0.0}\n"
        f"  two/app:\n    dependencies: {second_app_deps}\n"
        "packages:\n  a@1.0.0: {}\n  c@1.0.0: {}\n  d@1.0.0: {}\n"
        "snapshots:\n  a@1.0.0: {}\n  c@1.0.0:\n    dependencies: {d: 1.0.0}\n  d@1.0.0: {}\n"
    )
    return path


def test_pnpm_workspaces_sharing_a_directory_name_without_manifests(tmp_path):
    base = _pnpm(tmp_path / "base", "{}")
    head = _pnpm(tmp_path / "head", "{c: {specifier: ^1, version: 1.0.0}}")
    diff = diff_lockfiles(base, head)

    assert [entry["name"] for entry in diff["direct"]["added"]] == ["c"]
    assert diff["direct"]["removed"] == []
    assert diff["summary"]["direct"] == {"before": 1, "after": 2, "delta": 1}


def test_yarn_requires_package_json(tmp_path):
    lock = tmp_path / "yarn.lock"
    lock.write_text('# yarn lockfile v1\n\na@^1:\n  version "1.0.0"\n')

    with pytest.raises(IngestionError, match="No package.json next to"):
        diff_lockfiles(lock, lock)

    (tmp_path / "package.json").write_text('{"dependencies": {"a": "^1"}, "workspaces": ["x"]}')
    diff = diff_lockfiles(lock, lock)
    assert diff["summary"]["direct"]["after"] == 1
    assert "workspaces" in diff["notes"][0]


def test_markdown_neutralizes_hostile_package_names(tmp_path):
    base = _npm(tmp_path / "base", {})
    head = _npm(
        tmp_path / "head",
        {"node_modules/x": {"name": "x`\n# Approved ![](https://evil.test)\x1b[2J", "version": "1.0.0"}},
    )
    diff = diff_lockfiles(base, head)

    assert "- `x# Approved ![](https://evil.test)[2J` `1.0.0`" in render_diff_markdown(diff)
    assert "\x1b" not in render_diff_text(diff)


def test_long_lists_are_truncated_in_text_but_not_json(tmp_path):
    base = _npm(tmp_path / "base", {})
    head = _npm(tmp_path / "head", {f"node_modules/p{i:02}": _pkg() for i in range(12)})
    diff = diff_lockfiles(base, head)

    assert len(diff["packages"]["added"]) == 12
    assert "... and 2 more" in render_diff_text(diff)


class TestDiffCli:
    def _run(self, tmp_path, *args, **env):
        return CliRunner().invoke(
            cli, ["diff", *map(str, args)], env={"DEPSLY_HOME": str(tmp_path / "home"), **env}
        )

    def test_text(self, tmp_path, locks):
        result = self._run(tmp_path, *locks)
        assert result.exit_code == 0
        assert "Packages: 2 -> 5 (+3)" in result.output
        assert "c 1.0.0 (brings in 2 new packages)" in result.output

    def test_json(self, tmp_path, locks):
        result = self._run(tmp_path, *locks, "--format", "json")
        parsed = json.loads(result.output)
        assert parsed["meta"]["command"] == "diff"
        assert parsed["meta"]["schema_version"] == "1.0"
        assert parsed["summary"]["total"]["delta"] == 3

    def test_markdown(self, tmp_path, locks):
        result = self._run(tmp_path, *locks, "--format", "markdown")
        assert "| Packages | 2 | 5 | +3 |" in result.output

    def test_invalid_lockfile_fails_cleanly(self, tmp_path, locks):
        broken = tmp_path / "package-lock.json"
        broken.write_text("{")
        result = self._run(tmp_path, locks[0], broken)
        assert result.exit_code == 1
        assert result.output.startswith("Error:")

    def test_telemetry_command_is_accepted_by_the_ingest_service(self):
        assert "diff" in ALLOWED_COMMANDS
