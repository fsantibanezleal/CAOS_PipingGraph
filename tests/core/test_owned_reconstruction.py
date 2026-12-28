from copy import deepcopy

import pytest

from pipinggraph.extraction import extract_documents
from pipinggraph.matching import reconstruct, reconstruct_owned
from pipinggraph.schema import ContractError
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
