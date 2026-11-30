from copy import deepcopy
from itertools import combinations

import pytest

from pipinggraph.extraction import extract_documents
from pipinggraph.matching import candidate_pairs, compare_revisions, connectivity, reconstruct

from fixtures import drawing, source_case, two_sheets


def oracle(candidates, endpoints, scores, no_link, excluded):
    best = -10**12
    for count in range(len(candidates) + 1):
        for group in combinations(candidates, count):
            ids = [key for row in group for key in (row["out_id"], row["in_id"])]
            if len(set(ids)) != len(ids) or any(row["id"] == excluded for row in group):
                continue
            score = sum(scores[row["id"]] for row in group)
            score += sum(no_link[key] for key in endpoints - set(ids))
            best = max(best, score)
    return best


def test_wrong_drawing_is_not_overridden():
    sources, manifest = two_sheets(target="WRONG/S1")
    graph = extract_documents(sources, manifest)
    candidate, = candidate_pairs(graph)
    assert not candidate["eligible"]
    assert "target-conflict" in candidate["reasons"]
    result = reconstruct(graph, scores={candidate["id"]: 999})
    assert not result["edges"]
    assert result["candidates"][0]["status"] == "rejected"


def test_symmetric_assignment_abstains_and_preserves_witnesses():
    sources, manifest = two_sheets(2)
    graph = extract_documents(sources, manifest)
    result = reconstruct(graph)
    assert not result["edges"]
    assert len(result["inference"]["witnesses"]) == 2
    assert all(row["status"] == "ambiguous" for row in result["candidates"])
    for witness in result["inference"]["witnesses"]:
        assert witness["excluded_id"] not in witness["selected_ids"]


def test_exact_objective_and_exclusion_against_independent_oracle():
    sources, manifest = two_sheets(2)
    graph = extract_documents(sources, manifest)
    eligible = sorted(candidate_pairs(graph), key=lambda row: row["id"])
    endpoints = {row["id"] for row in graph["connectors"]}
    ordered = sorted(endpoints)
    for scenario, fixed in enumerate(([8, 7, 6, 3], [0, 0, -3, -2], [2, 2, 2, 2], [3, 4, 6, 8])):
        scores = {row["id"]: fixed[index] for index, row in enumerate(eligible)}
        no_link = {key: (index * scenario % 3) for index, key in enumerate(ordered)}
        result = reconstruct(graph, scores=scores, unmatched=no_link, epsilon=1)
        best = oracle(eligible, endpoints, scores, no_link, None)
        assert result["inference"]["optimum_micro"] == best * 1_000_000
        for row in result["candidates"]:
            if row["selected"]:
                margin = best - oracle(eligible, endpoints, scores, no_link, row["id"])
                assert row["margin_micro"] == margin * 1_000_000
                assert (row["status"] == "proposed") == (margin > 1)


def test_order_invariance_and_exact_epsilon_boundary():
    sources, manifest = two_sheets()
    graph = extract_documents(sources, manifest)
    candidate, = candidate_pairs(graph)
    kwargs = dict(scores={candidate["id"]: 2}, unmatched=0.5, epsilon=1)
    result = reconstruct(graph, **kwargs)
    assert result["candidates"][0]["status"] == "ambiguous"
    assert result["candidates"][0]["margin_micro"] == 1_000_000
    reversed_graph = deepcopy(graph)
    for key in ("nodes", "evidence", "sheets", "connectors"):
        reversed_graph[key].reverse()
    same = reconstruct(reversed_graph, **kwargs)
    assert same["inference"] == result["inference"]
    assert same["candidates"] == result["candidates"]


def test_missing_reference_and_unknown_direction_have_distinct_failures():
    first = drawing(annotations=("CONT UNKNOWN PROCESS DWG-B/S1 L-002", "CONT OUT PROCESS ? L-001"))
    second = drawing(annotations=("CONT IN PROCESS DWG-A/S1 L-001",))
    inputs = source_case(("DWG-A", "S1", "A", first), ("DWG-B", "S1", "R2", second))
    result = reconstruct(extract_documents(*inputs))
    assert not result["edges"]
    assert {"direction-unresolved", "reciprocal-reference-missing"} <= {
        reason for row in result["candidates"] for reason in row["reasons"]
    }


def test_trace_filter_and_revision_correspondence():
    sources, manifest = two_sheets()
    graph = reconstruct(extract_documents(sources, manifest))
    node = next(row["node_id"] for row in graph["connectors"] if row["direction"] == "out")
    assert connectivity(graph, node)["frontier"]
    path = connectivity(graph, node, include_proposed=True)
    assert len(path["edge_ids"]) == 1
    first = source_case(("DWG-NATIVE", "S1", "A", drawing(tags=("TK-101",))), issue="former")
    second = source_case(("DWG-NATIVE", "S1", "B", drawing(tags=("TK-102",))), issue="current")
    comparison = compare_revisions(extract_documents(*first), extract_documents(*second), drawing_id="DWG-NATIVE")
    assert comparison["order"] == "unknown"
    assert comparison["alternatives"]
