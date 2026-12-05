import pytest

from pipinggraph.benchmark import score_edges, validate_cells


def test_empty_prediction_is_explicit_abstention():
    result = score_edges({("a", "b"), ("c", "d")}, set(), 5)
    assert result["false_negative"] == 2
    assert result["precision"] is None
    assert result["recall"] == 0.0
    assert result["coverage"] == 0.0


def test_matrix_complete_without_combined_score():
    rows = [{"case_id": "a", "method": "literal"}, {"case_id": "a", "method": "selective"}]
    validate_cells(rows, ["a"], ["literal", "selective"])
    with pytest.raises(ValueError, match="incomplete"):
        validate_cells(rows[:-1], ["a"], ["literal", "selective"])
    with pytest.raises(ValueError, match="duplicate"):
        validate_cells([*rows, rows[0]], ["a"], ["literal", "selective"])
