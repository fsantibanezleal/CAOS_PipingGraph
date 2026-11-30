"""Fit small observed-feature classifiers and run auditable numeric checkpoints."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from hashlib import sha256
import json
from math import exp, isfinite
from typing import Any

from .synthetic import CORPUS_LICENSE, SPLITS


TOKEN_FEATURES = (
    "text_length", "digit_fraction", "hyphen_count", "word_count", "uppercase_fraction",
    "continuation_prefix", "bbox_x", "bbox_y", "bbox_width", "bbox_height",
)
PAIR_FEATURES = ("reciprocal", "line_exact", "label_similarity", "source_same", "same_medium", "direction_compatible")
FEATURES = {"token-role": TOKEN_FEATURES, "connector-pair": PAIR_FEATURES}


@dataclass(frozen=True)
class Sample:
    split: str
    group: str
    source_sha256: str | tuple[str, ...]
    vector: tuple[float, ...]
    label: str


def token_features(raw_text: str, bbox: Sequence[float], width: float, height: float) -> tuple[float, ...]:
    """Observe content and relative page geometry without source or truth identifiers."""
    if len(bbox) != 4 or not all(isfinite(n) for n in (*bbox, width, height)) or min(width, height) <= 0:
        raise ValueError("token features require finite bbox and positive sheet dimensions")
    text = raw_text.strip()
    x0, y0, x1, y1 = bbox
    if x1 < x0 or y1 < y0:
        raise ValueError("token features require ordered bbox coordinates")
    length = max(len(text), 1)
    return (
        float(len(text)), sum(char.isdigit() for char in text) / length, float(text.count("-")),
        float(len(text.split())), sum(char.isupper() for char in text) / length,
        float(text.upper().startswith("CONT ")), x0 / width, y0 / height,
        (x1 - x0) / width, (y1 - y0) / height,
    )


def pair_features(candidate: dict[str, Any]) -> tuple[float, ...]:
    """Use only the U1 candidate's observable features in the fixed checkpoint order."""
    values = tuple(float(candidate["features"][key]) for key in PAIR_FEATURES)
    if not all(isfinite(value) for value in values):
        raise ValueError("pair features require finite observations")
    return values


def checkpoint_digest(model: dict[str, Any]) -> str:
    validate_checkpoint(model)
    return sha256(json.dumps(model, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def baseline_checkpoint(task: str) -> dict[str, Any]:
    if task not in FEATURES:
        raise ValueError(f"unknown task: {task}")
    classes = ["annotation", "continuation", "tag"] if task == "token-role" else ["different", "match"]
    return {
        "schema_version": "1.0.0", "task": task, "kind": "deterministic-baseline", "mode": "rules",
        "feature_names": list(FEATURES[task]), "classes": classes,
        "mean": [], "scale": [], "coef": [], "intercept": [],
        "training": {"groups": [], "source_sha256": [], "split_sha256": None, "seed": None,
                     "license": CORPUS_LICENSE, "implementation": "pipinggraph literal evidence rules"},
    }


def _source_hashes(sample: Sample) -> tuple[str, ...]:
    return (sample.source_sha256,) if isinstance(sample.source_sha256, str) else sample.source_sha256


def fit_checkpoint(
    task: str,
    feature_names: Sequence[str],
    samples: Iterable[Sample],
    *,
    split_sha256: str,
    seed: int,
) -> dict[str, Any]:
    """Validate group isolation before fitting standardization and logistic coefficients on train."""
    import sklearn
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    if task not in FEATURES or not feature_names:
        raise ValueError("known classifier task and nonempty ordered features are required")
    ownership: dict[str, str] = {}
    source_ownership: dict[str, str] = {}
    train = []
    for sample in samples:
        if sample.split not in SPLITS:
            raise ValueError(f"unknown split {sample.split}")
        if ownership.setdefault(sample.group, sample.split) != sample.split:
            raise ValueError(f"group crosses multiple splits: {sample.group}")
        for source in _source_hashes(sample):
            if source_ownership.setdefault(source, sample.split) != sample.split:
                raise ValueError("source digest crosses multiple splits")
        if len(sample.vector) != len(feature_names) or not all(isfinite(value) for value in sample.vector):
            raise ValueError("nonfinite or wrong sample feature dimension")
        if sample.split == "train":
            train.append(sample)
    if len({sample.label for sample in train}) < 2:
        raise ValueError("training groups must expose at least two classes")
    train.sort(key=lambda row: (row.group, _source_hashes(row), row.vector, row.label))
    scaler = StandardScaler().fit([row.vector for row in train])
    estimator = LogisticRegression(solver="lbfgs", C=1.0, max_iter=900, random_state=seed)
    estimator.fit(scaler.transform([row.vector for row in train]), [row.label for row in train])
    model = {
        "schema_version": "1.0.0", "task": task, "kind": "trained-logistic",
        "mode": "sigmoid" if len(estimator.classes_) == 2 else "softmax",
        "feature_names": list(feature_names), "classes": estimator.classes_.tolist(),
        "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
        "coef": estimator.coef_.tolist(), "intercept": estimator.intercept_.tolist(),
        "training": {
            "groups": sorted({row.group for row in train}),
            "source_sha256": sorted({source for row in train for source in _source_hashes(row)}),
            "split_sha256": split_sha256, "seed": seed, "license": CORPUS_LICENSE,
            "implementation": f"scikit-learn {sklearn.__version__} StandardScaler and LogisticRegression lbfgs C=1",
        },
    }
    validate_checkpoint(model)
    return model


def validate_checkpoint(model: dict[str, Any]) -> None:
    if model.get("schema_version") != "1.0.0" or model.get("task") not in FEATURES:
        raise ValueError("unsupported checkpoint version or task")
    mode = model["mode"]
    names, classes = model["feature_names"], model["classes"]
    if len(names) == 0 or len(set(names)) != len(names) or len(classes) < 2 or len(set(classes)) != len(classes):
        raise ValueError("invalid checkpoint feature or class dimension")
    mean, scale, coef, intercept = (model[key] for key in ("mean", "scale", "coef", "intercept"))
    training = model["training"]
    if mode == "rules":
        if model["kind"] != "deterministic-baseline" or any((mean, scale, coef, intercept)):
            raise ValueError("baseline checkpoint contains numeric trained parameters")
        if len(training["groups"]) or len(training["source_sha256"]) or training["split_sha256"] is not None:
            raise ValueError("baseline checkpoint claims training provenance")
        if tuple(names) != FEATURES[model["task"]]:
            raise ValueError("unsupported baseline feature order")
        return
    width = len(names)
    if len(mean) != width or len(scale) != width or not all(isfinite(value) and value > 0 for value in scale):
        raise ValueError("invalid checkpoint scaling or dimension")
    rows = 1 if mode == "sigmoid" and len(classes) == 2 else len(classes) if mode == "softmax" else 0
    if mode not in {"sigmoid", "softmax"} or model["kind"] != "trained-logistic" or rows == 0:
        raise ValueError("unsupported trained checkpoint mode")
    if len(coef) != rows or len(intercept) != rows or any(len(row) != width for row in coef):
        raise ValueError("invalid checkpoint coefficient dimension")
    if not all(isfinite(value) for value in (*mean, *intercept, *(v for row in coef for v in row))):
        raise ValueError("nonfinite checkpoint parameters")
    if not training["groups"] or not training["source_sha256"] or not training["split_sha256"]:
        raise ValueError("trained checkpoint requires split and source lineage")


def _sigmoid(value: float) -> float:
    transient = exp(-abs(value))
    return 1.0 / (1.0 + transient) if value >= 0 else transient / (1.0 + transient)


def predict(model: dict[str, Any], vector: Sequence[float]) -> dict[str, float]:
    """Run standardization and logits without importing scikit-learn or deserializing code."""
    validate_checkpoint(model)
    if len(vector) != len(model["feature_names"]) or not all(isfinite(value) for value in vector):
        raise ValueError("nonfinite or wrong prediction feature dimension")
    classes = model["classes"]
    if model["mode"] == "rules":
        if model["task"] == "token-role":
            role = "continuation" if vector[5] else "tag" if vector[2] and vector[1] else "annotation"
        else:
            role = "match" if vector[0] == 2 and vector[1] == vector[4] == vector[5] == 1 else "different"
        return {name: float(name == role) for name in classes}
    normalized = [(value - mu) / stdev for value, mu, stdev in zip(vector, model["mean"], model["scale"], strict=True)]
    logits = [sum(x * w for x, w in zip(normalized, row, strict=True)) + bias
              for row, bias in zip(model["coef"], model["intercept"], strict=True)]
    if not all(isfinite(value) for value in logits):
        raise ValueError("nonfinite checkpoint output")
    if model["mode"] == "sigmoid":
        positive = _sigmoid(logits[0])
        return {classes[0]: 1.0 - positive, classes[1]: positive}
    maximum = max(logits)
    numerators = [exp(logit - maximum) for logit in logits]
    total = sum(numerators)
    return {label: numerator / total for label, numerator in zip(classes, numerators, strict=True)}
