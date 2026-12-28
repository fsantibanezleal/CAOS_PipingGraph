import math

import pytest

from pipinggraph.learning import Sample, baseline_checkpoint, fit_checkpoint, predict, validate_checkpoint


def test_training_lineage_and_splits():
    def sample(split, value, label):
        return Sample(split, split, ("a" if split == "train" else "b") * 64, (value,), label)

    rows = [sample("train", -1.0, "no"), sample("train", 1.0, "yes"), sample("test", 100.0, "yes")]
    model = fit_checkpoint("connector-pair", ("geometry",), rows, split_sha256="b" * 64, seed=7)
    assert model["training"]["groups"] == ["train"]
    assert model["training"]["source_sha256"] == ["a" * 64]
    assert model["mean"] == [0.0]
    assert predict(model, (-1.0,))["yes"] < predict(model, (1.0,))["yes"]
    assert math.isclose(sum(predict(model, (1.0,)).values()), 1.0)
    bad_rows = [*rows, Sample("test", "train", "c" * 64, (2.0,), "yes")]
    with pytest.raises(ValueError, match="multiple splits"):
        fit_checkpoint("connector-pair", ("geometry",), bad_rows, split_sha256="b" * 64, seed=7)


def test_missing_model_provider_is_explicit_and_rejects_bad_dimensions():
    model = baseline_checkpoint("connector-pair")
    assert model["kind"] == "deterministic-baseline"
    assert model["training"]["groups"] == []
    assert model["training"]["split_sha256"] is None
    with pytest.raises(ValueError, match="dimension"):
        predict(model, (1.0,))
    with pytest.raises(ValueError, match="scaling"):
        validate_checkpoint({**model, "mode": "sigmoid", "scale": [0.0]})
