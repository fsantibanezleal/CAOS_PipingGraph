from copy import deepcopy

import pytest

from pipinggraph.extraction import extract_documents
from pipinggraph.matching import prepare_owned_reconstruction, reconstruct, reconstruct_owned, reconstruct_prepared_owned
from pipinggraph.schema import ContractError, validate_bundle
from fixtures import two_sheets


@pytest.mark.parametrize("method", ["greedy", "global", "selective"])
@pytest.mark.parametrize("epsilon,floor", [(0.0, None), (0.01, 0.0), (0.5, 0.9)])
def test_owned_reconstruction_matches_full_validation(method, epsilon, floor):
    graph = reconstruct(extract_documents(*two_sheets(3)))
    before = deepcopy(graph)
    options = dict(method=method, epsilon=epsilon, unmatched=0.025, minimum_utility=floor)
    assert reconstruct_owned(graph, **options) == reconstruct(graph, **options)
    assert graph == before


def test_owned_output_still_rejects_corrupted_evidence():
    graph = reconstruct(extract_documents(*two_sheets()))
    graph["nodes"][0]["sheet_id"] = "missing-sheet"
    with pytest.raises(ContractError):
        reconstruct_owned(graph)
    with pytest.raises(ContractError):
        reconstruct(graph)


@pytest.mark.parametrize("method", ["greedy", "global", "selective"])
@pytest.mark.parametrize("epsilon,floor", [(0.0, None), (0.01, 0.0), (0.5, 0.9)])
def test_prepared_reconstruction_matches_and_isolates_output(method, epsilon, floor):
    graph = reconstruct(extract_documents(*two_sheets(3)))
    before = deepcopy(graph)
    prepared = prepare_owned_reconstruction(graph)
    options = dict(method=method, epsilon=epsilon, unmatched=0.025, minimum_utility=floor)
    result = reconstruct_prepared_owned(graph, prepared, **options)
    assert result == reconstruct_owned(graph, **options)
    assert validate_bundle(result) == result
    assert graph == before
    if result["candidates"]:
        result["candidates"][0]["features"]["reciprocal"] = -1
        result["candidates"][0]["reasons"].append("foreign")
    assert reconstruct_prepared_owned(graph, prepared, **options) == reconstruct_owned(graph, **options)


def test_prepared_reconstruction_rejects_another_source_snapshot():
    graph = reconstruct(extract_documents(*two_sheets()))
    prepared = prepare_owned_reconstruction(graph)
    with pytest.raises(ContractError, match="same owned source"):
        reconstruct_prepared_owned(deepcopy(graph), prepared)
    corrupted = deepcopy(graph)
    corrupted["nodes"][0]["sheet_id"] = "missing-sheet"
    with pytest.raises(ContractError):
        prepare_owned_reconstruction(corrupted)


def test_prepared_reconstruction_still_checks_generated_structure():
    graph = reconstruct(extract_documents(*two_sheets()))
    prepared = prepare_owned_reconstruction(graph)
    graph["nodes"][0]["sheet_id"] = "missing-sheet"
    with pytest.raises(ContractError):
        reconstruct_prepared_owned(graph, prepared)


def test_prepared_reconstruction_rejects_in_place_source_change():
    graph = reconstruct(extract_documents(*two_sheets()))
    prepared = prepare_owned_reconstruction(graph)
    graph["connectors"][0]["label"] += " changed"
    with pytest.raises(ContractError, match="unchanged source"):
        reconstruct_prepared_owned(graph, prepared)


def test_prepared_default_utilities_do_not_override_explicit_scores():
    graph = reconstruct(extract_documents(*two_sheets(3)))
    prepared = prepare_owned_reconstruction(graph)
    candidate = graph["candidates"][0]["id"]
    for scores in ({}, {candidate: 0.0}, {candidate: -0.125}):
        options = dict(scores=scores, unmatched=0.025, minimum_utility=0)
        assert reconstruct_prepared_owned(graph, prepared, **options) == reconstruct_owned(graph, **options)
    with pytest.raises(ContractError, match="unknown candidate"):
        reconstruct_prepared_owned(graph, prepared, scores={"absent": 1.0})
