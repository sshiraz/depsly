"""Tests for core.recommend."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.graph import build_graph
from core.ingestion import parse_package_lock
from core.recommend import recommend_packages
import core.recommend as recommend_module


def recommendation_graph_data():
    return {
        "root": "app@1.0.0",
        "packages": {
            "app@1.0.0": {
                "name": "app",
                "version": "1.0.0",
                "dependencies": ["direct-a@1.0.0", "parent-a@1.0.0", "parent-b@1.0.0"],
            },
            "direct-a@1.0.0": {
                "name": "direct-a",
                "version": "1.0.0",
                "dependencies": ["direct-leaf@1.0.0"],
            },
            "direct-leaf@1.0.0": {
                "name": "direct-leaf",
                "version": "1.0.0",
                "dependencies": [],
            },
            "parent-a@1.0.0": {
                "name": "parent-a",
                "version": "1.0.0",
                "dependencies": ["shared@1.0.0"],
            },
            "parent-b@1.0.0": {
                "name": "parent-b",
                "version": "1.0.0",
                "dependencies": ["shared@1.0.0"],
            },
            "shared@1.0.0": {
                "name": "shared",
                "version": "1.0.0",
                "dependencies": ["leaf@1.0.0"],
            },
            "leaf@1.0.0": {
                "name": "leaf",
                "version": "1.0.0",
                "dependencies": [],
            },
        },
    }


DEV_LOCKFILE = json.dumps({
    "name": "my-app",
    "version": "1.0.0",
    "lockfileVersion": 3,
    "packages": {
        "": {
            "name": "my-app",
            "version": "1.0.0",
            "dependencies": {
                "react": "^18.2.0",
                "eslint": "^9.0.0"
            },
            "devDependencies": {
                "typescript": "^5.0.0"
            }
        },
        "node_modules/react": {"version": "18.2.0"},
        "node_modules/eslint": {"version": "9.39.4"},
        "node_modules/typescript": {"version": "5.3.3"},
    }
})


class TestRecommendPackages:
    def test_ranking_is_deterministic(self):
        graph = build_graph(recommendation_graph_data())
        r1 = recommend_packages(graph)
        r2 = recommend_packages(graph)
        assert [(r.package_key, r.final_score) for r in r1] == [
            (r.package_key, r.final_score) for r in r2
        ]

    def test_direct_high_impact_ranks_above_shared_transitive(self):
        graph = build_graph(recommendation_graph_data())
        recommendations = recommend_packages(graph)
        assert recommendations[0].package_key == "direct-a@1.0.0"
        shared = next(r for r in recommendations if r.package_key == "shared@1.0.0")
        assert recommendations[0].final_score > shared.final_score

    def test_empty_graph_handled(self):
        graph = build_graph({"root": "missing@1.0.0", "packages": {}})
        assert recommend_packages(graph) == []

    def test_limit_respected(self):
        graph = build_graph(recommendation_graph_data())
        recommendations = recommend_packages(graph, limit=2)
        assert len(recommendations) == 2

    def test_recommendation_types_are_believable(self):
        normalized = parse_package_lock(DEV_LOCKFILE)
        graph = build_graph(normalized)
        recommendations = recommend_packages(graph, normalized_data=normalized)
        by_key = {r.package_key: r for r in recommendations}
        assert by_key["react@18.2.0"].recommendation_type == "REVIEW"
        assert by_key["eslint@9.39.4"].recommendation_type == "REVIEW"
        assert by_key["typescript@5.3.3"].recommendation_type == "REVIEW"

    def test_remove_is_reserved_for_high_confidence_dev_direct_dependencies(self):
        graph = build_graph(
            {
                "root": "app@1.0.0",
                "packages": {
                    "app@1.0.0": {
                        "name": "app",
                        "version": "1.0.0",
                        "dependencies": ["unused-helper@1.0.0"],
                    },
                    "unused-helper@1.0.0": {
                        "name": "unused-helper",
                        "version": "1.0.0",
                        "dependencies": ["leaf-a@1.0.0", "leaf-b@1.0.0"],
                    },
                    "leaf-a@1.0.0": {"name": "leaf-a", "version": "1.0.0", "dependencies": []},
                    "leaf-b@1.0.0": {"name": "leaf-b", "version": "1.0.0", "dependencies": []},
                },
            }
        )
        normalized = {
            "root": "app@1.0.0",
            "root_dev_dependency_keys": ("unused-helper@1.0.0",),
            "packages": {
                "app@1.0.0": {"name": "app", "version": "1.0.0", "dependencies": ["unused-helper@1.0.0"]},
                "unused-helper@1.0.0": {
                    "name": "unused-helper",
                    "version": "1.0.0",
                    "dependencies": ["leaf-a@1.0.0", "leaf-b@1.0.0"],
                },
                "leaf-a@1.0.0": {"name": "leaf-a", "version": "1.0.0", "dependencies": []},
                "leaf-b@1.0.0": {"name": "leaf-b", "version": "1.0.0", "dependencies": []},
            },
        }

        recommendations = recommend_packages(graph, normalized_data=normalized)
        by_key = {r.package_key: r for r in recommendations}
        assert by_key["unused-helper@1.0.0"].recommendation_type == "REMOVE"

    def test_actionability_is_discretized(self):
        normalized = parse_package_lock(DEV_LOCKFILE)
        graph = build_graph(normalized)
        recommendations = recommend_packages(graph, normalized_data=normalized)
        labels = {r.package_key: r.actionability for r in recommendations}
        assert labels["react@18.2.0"] == "HIGH"
        assert labels["eslint@9.39.4"] == "MEDIUM"

    def test_reason_confidence_reflects_direct_vs_transitive(self):
        graph = build_graph(recommendation_graph_data())
        recommendations = recommend_packages(graph)
        by_key = {r.package_key: r for r in recommendations}
        assert by_key["direct-a@1.0.0"].reason_confidence == "HIGH"
        assert by_key["shared@1.0.0"].reason_confidence == "MEDIUM"

    def test_limit_negative_raises(self):
        graph = build_graph(recommendation_graph_data())
        with pytest.raises(ValueError, match="limit must be >= 0"):
            recommend_packages(graph, limit=-1)

    def test_recommendations_compute_subtree_sizes_once(self, monkeypatch):
        """Regression test: per-node structural impact must be computed in
        a single pass, not via per-node simulation. Guards against accidental
        reintroduction of O(V*(V+E)) work."""
        graph = build_graph(recommendation_graph_data())
        calls: list = []

        from core.graph import compute_dominator_subtree_sizes as real_fn

        def counting_compute(graph_obj):
            calls.append(id(graph_obj))
            return real_fn(graph_obj)

        monkeypatch.setattr(recommend_module, "compute_dominator_subtree_sizes", counting_compute)

        recommendations = recommend_packages(graph)
        assert len(calls) == 1
        assert recommendations

    def test_unreachable_nodes_do_not_dilute_impact_score(self):
        """Structural impact should be measured against the reachable graph,
        matching simulate-remove semantics, not all graph nodes."""
        data = {
            "root": "app@1",
            "packages": {
                "app@1": {
                    "name": "app",
                    "version": "1",
                    "dependencies": ["a@1", "x@1"],
                },
                "a@1": {
                    "name": "a",
                    "version": "1",
                    "dependencies": ["leaf@1"],
                },
                "x@1": {
                    "name": "x",
                    "version": "1",
                    "dependencies": ["leaf@1"],
                },
                "leaf@1": {
                    "name": "leaf",
                    "version": "1",
                    "dependencies": [],
                },
                "orphan-1@1": {
                    "name": "orphan-1",
                    "version": "1",
                    "dependencies": [],
                },
                "orphan-2@1": {
                    "name": "orphan-2",
                    "version": "1",
                    "dependencies": [],
                },
                "orphan-3@1": {
                    "name": "orphan-3",
                    "version": "1",
                    "dependencies": [],
                },
            },
        }

        recommendations = recommend_packages(build_graph(data), normalized_data=data)
        by_key = {r.package_key: r for r in recommendations}
        assert by_key["leaf@1"].impact_score == 0.25
        assert by_key["leaf@1"].recommendation_type == "TRACE_UPSTREAM"


def test_workspace_packages_are_not_recommended():
    data = {
        "root": "monorepo@1.0.0",
        "packages": {
            "monorepo@1.0.0": {"name": "monorepo", "version": "1.0.0", "dependencies": ["internal-tool@0.0.0"]},
            "internal-tool@0.0.0": {"name": "internal-tool", "version": "0.0.0", "dependencies": ["heavy@2.0.0"]},
            "heavy@2.0.0": {"name": "heavy", "version": "2.0.0", "dependencies": ["leaf@1.0.0"]},
            "leaf@1.0.0": {"name": "leaf", "version": "1.0.0", "dependencies": []},
        },
        "workspace_package_keys": ("internal-tool@0.0.0",),
    }

    keys = [r.package_key for r in recommend_packages(build_graph(data), normalized_data=data)]

    assert "internal-tool@0.0.0" not in keys
    assert keys[0] == "heavy@2.0.0"  # its third-party dependency is still ranked
