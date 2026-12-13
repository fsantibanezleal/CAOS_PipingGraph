from copy import deepcopy
from itertools import combinations

import pytest

from pipinggraph.extraction import extract_documents
from pipinggraph import matching
from pipinggraph.matching import _pair_identity, candidate_pairs, compare_revisions, connectivity, reconstruct
from pipinggraph.schema import ContractError, stable_id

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


@pytest.mark.parametrize(("out_id", "in_id"), [
    ("port-a-012345", "port-b-abcdef"), ("port/á", "port:quote'"),
])
def test_fast_pair_identity_is_byte_equal_to_canonical_json_hash(out_id, in_id):
    assert _pair_identity(out_id, in_id) == stable_id("pair", out_id, in_id)


def test_symmetric_assignment_abstains_and_preserves_witnesses():
    sources, manifest = two_sheets(2)
    graph = extract_documents(sources, manifest)
    result = reconstruct(graph)
    assert not result["edges"]
    assert len(result["inference"]["witnesses"]) == 2
    assert all(row["status"] == "ambiguous" for row in result["candidates"])
    for witness in result["inference"]["witnesses"]:
        assert witness["excluded_id"] not in witness["selected_ids"]


def test_reconstruct_preserves_input_and_complete_candidate_set():
    graph = extract_documents(*two_sheets(2))
    original = deepcopy(graph)

    result = reconstruct(graph)

    assert graph == original
    assert len(result["candidates"]) == len(candidate_pairs(graph)) == 2 * 2


def test_complete_inferred_candidate_universe_is_reused_without_loss():
    graph = reconstruct(extract_documents(*two_sheets(3)))
    pairs = candidate_pairs(graph)

    result = reconstruct(graph)

    assert len(pairs) == 3 * 3
    assert {row["id"] for row in result["candidates"]} == {row["id"] for row in pairs}


def test_canonical_pair_cache_is_bounded_and_returns_mutation_isolated_rows(monkeypatch):
    graph = extract_documents(*two_sheets(2))
    matching._PAIR_CACHE.clear()
    monkeypatch.setattr(matching, "_PAIR_CACHE_MAXSIZE", 2)
    original_compute = matching._compute_pair
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original_compute(*args, **kwargs)

    monkeypatch.setattr(matching, "_compute_pair", counted)
    first = candidate_pairs(graph)
    assert calls == 4
    first[0]["features"]["label_similarity"] = -1
    first[0]["evidence_ids"].clear()
    second = candidate_pairs(graph)
    assert calls == 8  # the two-entry LRU evicted earlier pair inputs
    assert len(matching._PAIR_CACHE) == 2
    assert all(row["features"]["label_similarity"] >= 0 for row in second)
    assert all(row["evidence_ids"] for row in second)


def test_pair_cache_key_cannot_reuse_same_ids_after_semantic_mutation():
    graph = reconstruct(extract_documents(*two_sheets()))
    tampered = deepcopy(graph)
    tampered["connectors"][0]["medium"] = "signal"

    with pytest.raises(ContractError, match="Candidate does not agree"):
        reconstruct(tampered)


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



@pytest.mark.parametrize("method", ["greedy", "global", "selective"])
def test_floor_removes_bridge_before_partition_without_hiding_evidence(method):
    graph = extract_documents(*two_sheets(2))
    candidates = candidate_pairs(graph)
    out_a, out_b = sorted({row["out_id"] for row in candidates})
    in_a, in_b = sorted({row["in_id"] for row in candidates})
    by_ports = {(row["out_id"], row["in_id"]): row for row in candidates}
    utilities = {(out_a, in_a): 9, (out_b, in_b): 4, (out_a, in_b): 3, (out_b, in_a): 2}
    scores = {by_ports[endpoints]["id"]: score for endpoints, score in utilities.items()}
    unfloored = reconstruct(graph, method=method, scores=scores)
    assert len(unfloored["inference"]["components"]) == 1
    result = reconstruct(graph, method=method, scores=scores, minimum_utility=4)
    assert len(result["inference"]["components"]) == 2
    assert result["inference"]["minimum_utility_micro"] == 4_000_000
    assert result["inference"]["objective_micro"] == 13_000_000
    assert len(result["edges"]) == len(result["inference"]["matched_ids"]) == 2
    for row in result["candidates"]:
        id_pair = row["out_id"], row["in_id"]
        assert row["evidence_ids"] == by_ports[id_pair]["evidence_ids"]
        assert row["utility_micro"] == utilities[id_pair] * 1_000_000
        assert row["eligible"] and row["qualifies"]
        if utilities[id_pair] < 4:
            assert row["status"] == "rejected" and row["reasons"] == ["utility-floor"]
            assert not row["selected"] and row["component_id"] is None and row["margin_micro"] is None
        else:
            assert row["status"] == "proposed" and row["selected"] and row["component_id"]


def test_floor_uses_pair_score_and_keeps_strict_epsilon_boundary():
    graph = extract_documents(*two_sheets())
    pair, = candidate_pairs(graph)
    options = dict(scores={pair["id"]: 2.0000004}, unmatched=0.5, minimum_utility=2.00000049)
    tied = reconstruct(graph, **options, epsilon=1)
    assert tied["inference"]["minimum_utility_micro"] == 2_000_000
    assert tied["candidates"][0]["status"] == "ambiguous"
    assert tied["candidates"][0]["margin_micro"] == 1_000_000
    assert tied["inference"]["witnesses"][0]["selected_ids"] == []
    assert not tied["edges"]
    below_epsilon = reconstruct(graph, **options, epsilon=0.9999994)
    assert below_epsilon["candidates"][0]["status"] == "proposed"
    just_above = reconstruct(graph, scores=options["scores"], minimum_utility=2.00000051)
    assert just_above["inference"]["minimum_utility_micro"] == 2_000_001
    assert just_above["candidates"][0]["reasons"] == ["utility-floor"]


def test_intrinsic_failures_are_not_reclassified_by_floor():
    first = drawing(annotations=("CONT UNKNOWN PROCESS DWG-B/S1 L-002",
                                 "CONT OUT PROCESS ? L-001",
                                 "CONT OUT PROCESS WRONG/S1 L-003"))
    second = drawing(annotations=("CONT IN PROCESS DWG-A/S1 L-001",))
    graph = extract_documents(*source_case(("DWG-A", "S1", "A", first), ("DWG-B", "S1", "B", second)))
    legacy = reconstruct(graph)
    with_floor = reconstruct(graph, minimum_utility=1000)
    assert with_floor["candidates"] == legacy["candidates"]
    reasons = {reason for row in with_floor["candidates"] for reason in row["reasons"]}
    assert {"direction-unresolved", "reciprocal-reference-missing", "target-conflict"} <= reasons
    assert "utility-floor" not in reasons


@pytest.mark.parametrize(("floor", "micro"), [
    (-1000, -1_000_000_000), (-0.0000005, 0), (0, 0), (0.0000005, 1), (1000, 1_000_000_000),
])
def test_valid_floor_bounds_and_signed_half_step(floor, micro):
    graph = reconstruct(extract_documents(*two_sheets()), minimum_utility=floor)
    assert graph["inference"]["minimum_utility_micro"] == micro


@pytest.mark.parametrize("floor", [True, False, "1", float("nan"), float("inf"), -float("inf"),
                                  1000.000001, -1000.000001, 10**400])
def test_invalid_floor_refused_as_utility(floor):
    with pytest.raises(ContractError) as error:
        reconstruct(extract_documents(*two_sheets()), minimum_utility=floor)
    assert error.value.code == "utility"



def test_floor_partition_keeps_selected_first_certificate_solve_budget():
    graph = extract_documents(*two_sheets(17))
    candidates = candidate_pairs(graph)
    outgoing = sorted({row["out_id"] for row in candidates})
    incoming = sorted({row["in_id"] for row in candidates})
    diagonal = set(zip(outgoing, incoming, strict=True))
    scores = {
        row["id"]: 8 if (row["out_id"], row["in_id"]) in diagonal else 1 for row in candidates
    }
    legacy = reconstruct(graph, scores=scores)
    component, = legacy["inference"]["components"]
    selected = set(legacy["inference"]["matched_ids"])
    assert len(candidates) == 17 * 17 and len(selected) == 17
    assert component["status"] == "undecided"
    unselected = sorted(scores.keys() - selected)
    assert {
        row["id"] for row in legacy["candidates"] if "certificate-budget" in row["reasons"]
    } == set(unselected[256 - len(selected):])
    assert len(legacy["edges"]) == 17

    partitioned = reconstruct(graph, scores=scores, minimum_utility=2)
    assert len(partitioned["inference"]["components"]) == 17
    assert all(row["status"] == "exact" for row in partitioned["inference"]["components"])
    assert set(partitioned["inference"]["matched_ids"]) == selected
    assert len(partitioned["edges"]) == 17
    assert not any("certificate-budget" in row["reasons"] for row in partitioned["candidates"])
