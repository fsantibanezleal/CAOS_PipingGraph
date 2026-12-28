"""Run the sealed synthetic benchmark against actual vector PDF extraction."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
from random import Random
from time import perf_counter
from typing import Any
from uuid import uuid4

from .learning import (PAIR_FEATURES, TOKEN_FEATURES, Sample, checkpoint_digest, fit_checkpoint,
                       pair_features, predict, token_features)
from .synthetic import CORPUS_VERSION, REGIMES, SPLITS, CaseSpec, Fixture, plan_corpus, render_case, split_digest


METHODS = ("literal-reciprocal", "learned-independent", "learned-greedy", "learned-global", "selective")
ABLATIONS = ("without-reciprocity", "without-unmatched-utility", "without-witness-qualification",
             "without-destination-revision-check")
EPSILONS = (0.0, 0.01, 0.04, 0.08, 0.15, 0.30)
THRESHOLDS = (0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95)
GROUP_BOOTSTRAP_SAMPLES = 400
UNMATCHED_UTILITY = 0.025
Pair = tuple[str, str]


class RunInterrupted(RuntimeError):
    """The run stopped after saving a requested number of atomic captures."""


def _encoded(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value: Any) -> str:
    return sha256(_encoded(value)).hexdigest()


def _atomic_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(value)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_json(path: Path, value: Any) -> None:
    _atomic_bytes(path, _encoded(value) + b"\n")


def _verified_read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def _pair(a: str, b: str) -> Pair:
    return (a, b) if a < b else (b, a)


def _fraction(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def score_edges(truth: set[Pair], predicted: set[Pair], endpoint_count: int, missing_truth: int = 0) -> dict[str, Any]:
    """Score typed continuation claims and retain explicit undefined denominators."""
    correct = len(truth & predicted)
    false = len(predicted - truth)
    expected = len(truth) + missing_truth
    endpoints = len({end for pair in predicted for end in pair})
    return {
        "truth": expected, "total_endpoints": endpoint_count, "accepted_endpoints": endpoints,
        "accepted": len(predicted), "true_positive": correct, "false_positive": false,
        "false_negative": expected - correct, "precision": _fraction(correct, len(predicted)),
        "recall": _fraction(correct, expected), "false_link_rate": _fraction(false, len(predicted)),
        "coverage": _fraction(endpoints, endpoint_count),
    }


def validate_cells(rows: Iterable[dict[str, Any]], cases: Iterable[str], methods: Iterable[str]) -> None:
    wanted = {(case, method) for case in cases for method in methods}
    actual = Counter((row["case_id"], row["method"]) for row in rows)
    if any(count != 1 for count in actual.values()):
        raise ValueError("duplicate evaluation cell")
    if set(actual) != wanted:
        raise ValueError(f"incomplete evaluation matrix: {len(wanted - actual.keys())} missing, "
                         f"{len(actual.keys() - wanted)} extra")


def _norm(text: str) -> str:
    return " ".join(text.upper().split())


def _center(box: list[float]) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def _distance(a: list[float], b: list[float]) -> float:
    xa, ya = _center(a)
    xb, yb = _center(b)
    return hypot(xa - xb, ya - yb)


def _matches_text(mark: dict[str, Any], observed: dict[str, Any], exact: bool) -> bool:
    expected, actual = _norm(mark["raw_text"]), _norm(observed["raw_text"] or "")
    if not actual:
        return False
    if expected == actual:
        return _distance(mark["pdf_bbox"], observed["pdf_bbox"]) <= 8.0
    if exact or mark["role"] != "annotation" or actual not in expected.split():
        return False
    x0, y0, x1, y1 = mark["pdf_bbox"]
    x, y = _center(observed["pdf_bbox"])
    return x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2


def _fixture_capture(fixture: Fixture, extract_documents: Any, candidate_pairs: Any) -> dict[str, Any]:
    truth = fixture.truth
    marks_by_sheet: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for mark in truth["text"]:
        marks_by_sheet[(mark["drawing_id"], mark["sheet_label"])].append(mark)
    true_count = len(truth["continuations"])
    expected = Counter(mark["role"] for mark in truth["text"])
    local_truth = {(*_pair(a, b), kind) for a, b, kind in truth["local_links"]}
    try:
        bundle = extract_documents(fixture.source_pdfs, fixture.manifest)
    except ValueError as exc:
        return {"parse_error": str(exc), "bundle": None, "marks": [], "pairs": [], "truth_pairs": [],
                "truth_count": true_count, "truth_endpoints": expected["continuation"],
                "expected": dict(expected), "matched": {}, "observed_text": 0,
                "local": {"expected": len(local_truth), "grounded_candidates": 0, "true_proposals": 0, "false_proposals": 0},
                "source_sheets": len(fixture.manifest["sheets"])}
    sheets = {sheet["id"]: sheet for sheet in bundle["sheets"]}
    evidence = {item["id"]: item for item in bundle["evidence"]}
    matches: dict[str, dict[str, Any]] = {}
    token_rows = []
    seen: dict[str, str] = {}
    for item in evidence.values():
        if item["primitive"] != "text":
            continue
        sheet = sheets[item["sheet_id"]]
        authored = marks_by_sheet[(sheet["drawing_id"], sheet["sheet_label"])]
        near = [mark for mark in authored if _matches_text(mark, item, exact=False)]
        if not near:
            continue
        closest = min(near, key=lambda mark: (_distance(mark["pdf_bbox"], item["pdf_bbox"]), mark["id"]))
        matches[item["id"]] = closest
        seen[closest["id"]] = closest["role"]
        token_rows.append({"vector": token_features(item["raw_text"] or "", item["bbox"], sheet["width"], sheet["height"]),
                           "source_sha256": [item["source_sha256"]], "label": closest["role"]})
    connector_truth: dict[str, str] = {}
    for connector in bundle["connectors"]:
        for evidence_id in connector["evidence_ids"]:
            mark = matches.get(evidence_id)
            if mark and mark["role"] == "continuation" and _matches_text(mark, evidence[evidence_id], exact=True):
                if mark["id"] not in connector_truth:
                    connector_truth[mark["id"]] = connector["id"]
                break
    reverse = {value: key for key, value in connector_truth.items()}
    nodes = {node["id"]: node for node in bundle["nodes"]}
    marks_by_node = {node_id: next((matches[evidence_id]["id"] for evidence_id in node["evidence_ids"]
                                   if evidence_id in matches), None) for node_id, node in nodes.items()}
    local_candidates = set()
    local_proposals = set()
    for edge in bundle["edges"]:
        if edge["scope"] != "local":
            continue
        a = marks_by_node[edge["source"]] or edge["source"]
        b = marks_by_node[edge["target"]] or edge["target"]
        relation = (*_pair(a, b), edge["kind"])
        local_candidates.add(relation)
        if edge["status"] == "proposed":
            local_proposals.add(relation)
    local = {"expected": len(local_truth), "grounded_candidates": len(local_truth & local_candidates),
             "true_proposals": len(local_truth & local_proposals), "false_proposals": len(local_proposals - local_truth)}
    true_pairs = {_pair(a, b) for a, b in truth["continuations"]}
    recognized_true = {_pair(connector_truth[a], connector_truth[b]) for a, b in true_pairs
                       if a in connector_truth and b in connector_truth}
    connectors = {connector["id"]: connector for connector in bundle["connectors"]}
    pre = []
    for candidate in candidate_pairs(bundle):
        a, b = candidate["out_id"], candidate["in_id"]
        left, right = connectors[a], connectors[b]
        left_truth, right_truth = reverse.get(a), reverse.get(b)
        labelled = left_truth is not None and right_truth is not None
        label = "match" if labelled and _pair(left_truth, right_truth) in true_pairs else "different" if labelled else None
        pre.append({"id": candidate["id"], "pair": _pair(a, b), "label": label,
                    "features": candidate["features"], "eligible": candidate["eligible"],
                    "source_sha256": sorted({sheets[left["sheet_id"]]["source_sha256"], sheets[right["sheet_id"]]["source_sha256"]})})
    return {"parse_error": None, "bundle": bundle, "marks": token_rows, "pairs": pre,
            "truth_pairs": sorted(recognized_true), "truth_count": true_count,
            "truth_endpoints": expected["continuation"], "expected": dict(expected),
            "matched": dict(Counter(seen.values())), "recognized_connectors": len(connector_truth),
            "local": local,
            "observed_text": sum(item["primitive"] == "text" for item in evidence.values()),
            "source_sheets": len(fixture.manifest["sheets"])}


def _write_fixture(output: Path, spec: CaseSpec, fixture: Fixture) -> None:
    manifests = {"active": fixture.manifest, "prior": fixture.prior.manifest if fixture.prior else None}
    answers = {"active": fixture.truth, "prior": fixture.prior.truth if fixture.prior else None}
    _atomic_json(output / "corpus" / f"{spec.case_id}.json", manifests)
    _atomic_json(output / "answer-key" / f"{spec.case_id}.json", answers)
    for sha, raw in {**fixture.source_pdfs, **(fixture.prior.source_pdfs if fixture.prior else {})}.items():
        path = output / "sources" / f"{sha}.pdf"
        if not path.exists():
            _atomic_bytes(path, raw)


def _capture_cases(output: Path, specs: tuple[CaseSpec, ...], seal: str, stop_after: int | None) -> list[dict[str, Any]]:
    from .extraction import extract_documents
    from .matching import candidate_pairs

    captures = []
    completed = 0
    for spec in specs:
        path = output / "observed" / f"{spec.case_id}.json"
        if path.exists():
            capture = _verified_read(path)
            payload = capture["payload"]
            if (capture["split_sha256"] != seal or payload["spec"] != asdict(spec)
                    or capture["corpus_version"] != CORPUS_VERSION or _digest(payload) != capture["payload_sha256"]):
                raise ValueError(f"capture checkpoint checksum or scope changed: {spec.case_id}")
            captures.append(payload)
            continue
        fixture = render_case(spec)
        current = _fixture_capture(fixture, extract_documents, candidate_pairs)
        prior = _fixture_capture(fixture.prior, extract_documents, candidate_pairs) if fixture.prior else None
        _write_fixture(output, spec, fixture)
        payload = {"spec": asdict(spec), "current": current, "prior": prior}
        capture = {"split_sha256": seal, "corpus_version": CORPUS_VERSION, "payload_sha256": _digest(payload), "payload": payload}
        _atomic_json(path, capture)
        captures.append(payload)
        completed += 1
        if stop_after is not None and completed >= stop_after:
            raise RunInterrupted(f"stopped after {completed} new capture checkpoints")
    sources: dict[str, str] = {}
    for entry in captures:
        split = entry["spec"]["split"]
        for capture in (entry["current"], entry["prior"]):
            if capture and capture["bundle"]:
                for document in capture["bundle"]["documents"]:
                    digest = document["source_sha256"]
                    if sources.setdefault(digest, split) != split:
                        raise ValueError("captured PDF digest crosses multiple splits")
    return captures


def _learners(captures: list[dict[str, Any]], seal: str, seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    token_rows: list[Sample] = []
    pair_rows: list[Sample] = []
    for entry in captures:
        spec = entry["spec"]
        current = entry["current"]
        for mark in current["marks"]:
            token_rows.append(Sample(spec["split"], spec["family_id"], tuple(mark["source_sha256"]), tuple(mark["vector"]), mark["label"]))
        for pair in current["pairs"]:
            if pair["label"] is not None:
                pair_rows.append(Sample(spec["split"], spec["family_id"], tuple(pair["source_sha256"]), pair_features(pair), pair["label"]))
    return (fit_checkpoint("token-role", TOKEN_FEATURES, token_rows, split_sha256=seal, seed=seed),
            fit_checkpoint("connector-pair", PAIR_FEATURES, pair_rows, split_sha256=seal, seed=seed))


def _threshold(captures: list[dict[str, Any]], model: dict[str, Any]) -> float:
    labels = [(predict(model, pair_features(pair))["match"], pair["label"] == "match")
              for row in captures if row["spec"]["split"] == "validation"
              for pair in row["current"]["pairs"] if pair["label"] is not None]
    if not labels or not any(label for _, label in labels):
        raise ValueError("threshold requires a validation split with observed positive pairs")

    def criterion(value: float) -> tuple[float, float]:
        tp = sum(score >= value and label for score, label in labels)
        error = sum((score >= value) != label for score, label in labels)
        return (2 * tp / (2 * tp + error) if tp else 0.0, value)

    return max(THRESHOLDS[:-2], key=criterion)


def _literal(candidates: list[dict[str, Any]]) -> set[Pair]:
    viable = [tuple(candidate["pair"]) for candidate in candidates if candidate["eligible"]
              and candidate["features"]["reciprocal"] == 2 and candidate["features"]["line_exact"] == 1]
    endpoint_count = Counter(endpoint for pair in viable for endpoint in pair)
    return {pair for pair in viable if all(endpoint_count[endpoint] == 1 for endpoint in pair)}


def _candidate_scores(candidates: list[dict[str, Any]], model: dict[str, Any], threshold: float) -> dict[str, float]:
    return {row["id"]: predict(model, pair_features(row))["match"] - threshold for row in candidates}


def _matching_scores(candidates: list[dict[str, Any]], model: dict[str, Any], threshold: float) -> dict[str, float]:
    # Both matched endpoints give up their unmatched utility. Add it before
    # passing scores to the solver so the threshold stays the effective cutoff.
    return _candidate_scores(candidates, model, threshold - 2 * UNMATCHED_UTILITY)


def _proposed_pairs(bundle: dict[str, Any]) -> set[Pair]:
    return {_pair(c["out_id"], c["in_id"]) for c in bundle["candidates"] if c["status"] == "proposed"}


def _methods(current: dict[str, Any], model: dict[str, Any], threshold: float, epsilon: float,
             strict_pairs: set[Pair]) -> dict[str, set[Pair]]:
    from .matching import candidate_pairs, reconstruct

    bundle = current["bundle"]
    if bundle is None or not current["pairs"]:
        return {method: set() for method in (*METHODS, *ABLATIONS)}
    scores = _matching_scores(current["pairs"], model, threshold)
    kwargs = {"scores": scores, "unmatched": UNMATCHED_UTILITY, "epsilon": epsilon}
    greedy = reconstruct(bundle, method="greedy", **kwargs)
    global_ = reconstruct(bundle, method="global", **kwargs)
    no_reciprocity = reconstruct(bundle, method="selective", require_reciprocity=False, **kwargs)
    no_unmatched = reconstruct(bundle, method="selective", scores=scores, unmatched=0.0, epsilon=epsilon)
    qualified_scores = {row["id"]: scores[row["id"]] if row["features"]["reciprocal"] == 2 else -1.0
                        for row in current["pairs"]}
    no_witness = reconstruct(bundle, method="global", scores=qualified_scores, unmatched=UNMATCHED_UTILITY, epsilon=epsilon)
    relaxed = deepcopy(bundle)
    for connector in relaxed["connectors"]:
        if connector["target"] is not None:
            connector["target"]["revision"] = None
    relaxed_candidates = candidate_pairs(relaxed)
    revision_scores = _matching_scores(relaxed_candidates, model, threshold)
    no_revision_check = reconstruct(relaxed, method="selective", scores=revision_scores, unmatched=UNMATCHED_UTILITY, epsilon=epsilon)
    return {
        "literal-reciprocal": _literal(current["pairs"]),
        "learned-independent": {tuple(c["pair"]) for c in current["pairs"] if c["eligible"]
                                and scores[c["id"]] > 2 * UNMATCHED_UTILITY},
        "learned-greedy": _proposed_pairs(greedy), "learned-global": _proposed_pairs(global_),
        "selective": strict_pairs, "without-reciprocity": _proposed_pairs(no_reciprocity),
        "without-unmatched-utility": _proposed_pairs(no_unmatched),
        "without-witness-qualification": _proposed_pairs(no_witness),
        "without-destination-revision-check": _proposed_pairs(no_revision_check),
    }


_COUNTS = ("truth", "total_endpoints", "accepted_endpoints", "accepted", "true_positive", "false_positive", "false_negative")


def _aggregate(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    totals = {key: sum(row[key] for row in rows) for key in _COUNTS}
    return {**totals, "case_count": len(rows), "precision": _fraction(totals["true_positive"], totals["accepted"]),
            "recall": _fraction(totals["true_positive"], totals["truth"]),
            "false_link_rate": _fraction(totals["false_positive"], totals["accepted"]),
            "coverage": _fraction(totals["accepted_endpoints"], totals["total_endpoints"])}


def _extra_endpoints(row: dict[str, Any]) -> int:
    actual = len(row["bundle"]["connectors"]) if row["bundle"] is not None else 0
    return max(0, actual - row.get("recognized_connectors", 0))


def _evaluate_row(entry: dict[str, Any], method: str, predictions: set[Pair], conditioned: bool) -> dict[str, Any]:
    current = entry["current"]
    truth = {tuple(pair) for pair in current["truth_pairs"]}
    if conditioned:
        endpoints = len(current["bundle"]["connectors"]) if current["bundle"] is not None else 0
        missing = 0
    else:
        endpoints = current["truth_endpoints"] + _extra_endpoints(current)
        missing = current["truth_count"] - len(truth)
    return {**entry["spec"], "method": method, "parse_error": current["parse_error"],
            **score_edges(truth, predictions, endpoints, missing)}


def _certificates(captures: list[dict[str, Any]], model: dict[str, Any], threshold: float) -> list[dict[Pair, int]]:
    from .matching import reconstruct

    output = []
    for entry in captures:
        current = entry["current"]
        bundle = current["bundle"]
        scores = _matching_scores(current["pairs"], model, threshold)
        if not scores or bundle is None:
            output.append({})
            continue
        result = reconstruct(bundle, method="selective", scores=scores, unmatched=UNMATCHED_UTILITY, epsilon=0.0)
        output.append({_pair(row["out_id"], row["in_id"]): row["margin_micro"]
                       for row in result["candidates"] if row["status"] == "proposed"})
    return output


def _at_margin(certificate: dict[Pair, int], epsilon: float) -> set[Pair]:
    from .schema import micro_utility

    # The optimum and exclusion margins do not depend on epsilon. One certified
    # solve supplies the entire nonnegative margin curve for this frozen utility.
    threshold = micro_utility(epsilon)
    return {pair for pair, margin in certificate.items() if margin > threshold}


def _risk_curve(captures: list[dict[str, Any]], certificates: list[dict[Pair, int]], conditioned: bool) -> list[dict[str, Any]]:
    return [{"method": "selective", "epsilon": epsilon, **_aggregate(
        _evaluate_row(entry, "selective", _at_margin(cert, epsilon), conditioned)
        for entry, cert in zip(captures, certificates, strict=True))} for epsilon in EPSILONS]


def _epsilon(captures: list[dict[str, Any]], model: dict[str, Any], threshold: float) -> tuple[float, bool]:
    calibration = [row for row in captures if row["spec"]["split"] == "calibration"]
    curve = _risk_curve(calibration, _certificates(calibration, model, threshold), conditioned=False)
    accepted = [row for row in curve if row["accepted"] and (row["recall"] or 0) >= 0.35]
    if not accepted:
        return EPSILONS[0], False
    value = min(accepted, key=lambda row: (row["false_link_rate"], -row["recall"], row["epsilon"]))["epsilon"]
    return value, True


def _global_curve_predictions(heldout: list[dict[str, Any]], model: dict[str, Any]) -> list[tuple[float, list[set[Pair]]]]:
    from .matching import reconstruct

    points = []
    probabilities = [_candidate_scores(entry["current"]["pairs"], model, 0.0) for entry in heldout]
    for threshold in THRESHOLDS:
        guesses: list[set[Pair]] = []
        for entry, scores in zip(heldout, probabilities, strict=True):
            current = entry["current"]
            active = {row["id"] for row in current["pairs"] if row["eligible"]}
            if not any(scores[candidate] > threshold for candidate in active):
                guesses.append(set())
                continue
            values = {candidate: value - threshold + 2 * UNMATCHED_UTILITY for candidate, value in scores.items()}
            guesses.append(_proposed_pairs(reconstruct(current["bundle"], method="global", scores=values,
                                                         unmatched=UNMATCHED_UTILITY)))
        points.append((threshold, guesses))
    return points


def _covered_comparison(heldout: list[dict[str, Any]], predictions: list[tuple[float, list[set[Pair]]]],
                        target: dict[str, Any], conditioned: bool) -> dict[str, Any]:
    curve = [{"threshold": threshold, **_aggregate(_evaluate_row(entry, "learned-global", guesses, conditioned)
              for entry, guesses in zip(heldout, point, strict=True))} for threshold, point in predictions]
    feasible = [point for point in curve if point["accepted"] and target["accepted"]]
    nearest = min(feasible, key=lambda x: abs(x["coverage"] - target["coverage"])) if feasible else None
    distance = abs(nearest["coverage"] - target["coverage"]) if nearest else None
    return {"operating_coverage": target["coverage"], "baseline": "learned-global", "baseline_curve": curve,
            "closest_coverage_gap": distance, "coverage_tolerance": 0.05,
            "status": "descriptive-overlap" if distance is not None and distance <= 0.05 else "no-common-coverage"}


def _interval(values: list[float]) -> list[float] | None:
    if len(values) < GROUP_BOOTSTRAP_SAMPLES // 2:
        return None
    ordered = sorted(values)
    return [ordered[int(0.025 * (len(ordered) - 1))], ordered[int(0.975 * (len(ordered) - 1))]]


def _paired_interval(rows: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    per_group = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["method"] in {"learned-global", "selective"}:
            per_group[row["family_id"]][row["method"]].append(row)
    groups = sorted(per_group)
    random = Random(seed)
    deltas: dict[str, list[float]] = defaultdict(list)
    alternatives = {group: {method: _aggregate(cells) for method, cells in data.items()}
                    for group, data in per_group.items()}
    for _ in range(GROUP_BOOTSTRAP_SAMPLES):
        sample = random.choices(groups, k=len(groups))
        a = _aggregate(alternatives[group]["selective"] for group in sample)
        b = _aggregate(alternatives[group]["learned-global"] for group in sample)
        for metric in ("false_link_rate", "coverage", "recall"):
            if a[metric] is not None and b[metric] is not None:
                deltas[metric].append(a[metric] - b[metric])
    return {"baseline": "learned-global", "proposed": "selective", "resample_unit": "authored-family",
            "groups": len(groups), "replicates": GROUP_BOOTSTRAP_SAMPLES,
            "interval_95": {metric: _interval(deltas[metric]) for metric in ("false_link_rate", "coverage", "recall")}}


def _classifier_metrics(heldout: list[dict[str, Any]], token: dict[str, Any], pair: dict[str, Any]) -> dict[str, Any]:
    outputs = {}
    for task, model, key in (("token_role", token, "marks"), ("connector_pair", pair, "pairs")):
        confusions: Counter = Counter()
        brier_error = 0.0
        for entry in heldout:
            for row in entry["current"][key]:
                if row["label"] is None:
                    continue
                vector = row["vector"] if key == "marks" else pair_features(row)
                probabilities = predict(model, vector)
                choice = max(model["classes"], key=probabilities.__getitem__)
                confusions[(row["label"], choice)] += 1
                brier_error += sum((value - float(label == row["label"])) ** 2 for label, value in probabilities.items())
        total = sum(confusions.values())
        outputs[task] = {"observation_count": total, "accuracy": _fraction(sum(n for (a, b), n in confusions.items() if a == b), total),
                         "raw_score_brier": brier_error / total if total else None,
                         "confusion": [{"truth": a, "predicted": b, "count": n} for (a, b), n in sorted(confusions.items())]}
    return outputs


def _live_example(heldout: list[dict[str, Any]], model: dict[str, Any]) -> dict[str, Any] | None:
    """Select a stable real held-out feature vector for the browser replay scorer."""
    for entry in heldout:
        for row in entry["current"]["pairs"]:
            if row["label"] == "match" and row["eligible"]:
                vector = pair_features(row)
                return {"case_id": entry["spec"]["case_id"], "family_id": entry["spec"]["family_id"],
                        "candidate_id": row["id"], "synthetic": True, "split": "test", "model": "connector-pair",
                        "checkpoint_sha256": checkpoint_digest(model), "feature_names": list(PAIR_FEATURES),
                        "vector": vector, "truth": row["label"], "offline_scores": predict(model, vector),
                        "source_sha256": row["source_sha256"]}
    return None


def _extraction_summary(heldout: list[dict[str, Any]]) -> dict[str, Any]:
    expected: Counter = Counter()
    matched: Counter = Counter()
    local: Counter = Counter()
    generated_pairs = true_pairs = eligible_pairs = 0
    for entry in heldout:
        capture = entry["current"]
        expected.update(capture["expected"])
        matched.update(capture["matched"])
        local.update(capture["local"])
        true_pairs += capture["truth_count"]
        true_observed = {tuple(pair) for pair in capture["truth_pairs"]}
        generated_pairs += len(true_observed & {tuple(row["pair"]) for row in capture["pairs"]})
        eligible_pairs += len(true_observed & {tuple(row["pair"]) for row in capture["pairs"] if row["eligible"]})
    return {"issues": len(heldout), "sheets": sum(entry["current"]["source_sheets"] for entry in heldout),
            "parse_errors": sum(entry["current"]["parse_error"] is not None for entry in heldout),
            "expected_text": dict(expected), "grounded_text": dict(matched),
            "local_topology": dict(local),
            "recognized_connectors": sum(entry["current"].get("recognized_connectors", 0) for entry in heldout),
            "expected_true_pairs": true_pairs, "generated_true_pair_candidates": generated_pairs,
            "eligible_true_pair_candidates": eligible_pairs, "candidate_recall": _fraction(generated_pairs, true_pairs),
            "eligible_candidate_recall": _fraction(eligible_pairs, true_pairs)}


def _replay(output: Path, heldout: list[dict[str, Any]], models: tuple[dict[str, Any], dict[str, Any]], policy: dict[str, Any]) -> None:
    from .matching import reconstruct

    chosen = {regime: min(row["spec"]["family_id"] for row in heldout if row["spec"]["regime"] == regime) for regime in REGIMES}
    index = []
    for row in heldout:
        spec = row["spec"]
        if spec["family_id"] != chosen[spec["regime"]]:
            continue
        current = row["current"]
        case_id = spec["case_id"]
        case = {"case_id": case_id, "regime": spec["regime"], "variant": spec["variant"], "bundle": None,
                "parse_error": current["parse_error"]}
        for side, capture in (("bundle", current), ("previous", row["prior"])):
            if capture and capture["bundle"] is not None:
                scores = _matching_scores(capture["pairs"], models[1], policy["threshold"])
                reconstructed = reconstruct(capture["bundle"], method="selective", scores=scores,
                                            unmatched=policy["unmatched"], epsilon=policy["epsilon"])
                reconstructed["models"] = [{"id": model["task"], "version": model["schema_version"],
                                            "digest": checkpoint_digest(model)} for model in models]
                relative = f"{case_id}-{side}.json"
                _atomic_json(output / "replay" / relative, reconstructed)
                case[side] = relative
        index.append(case)
    _atomic_json(output / "replay" / "index.json", {"schema_version": "1.0.0", "cases": index})


def _evaluate_heldout(heldout: list[dict[str, Any]], models: tuple[dict[str, Any], dict[str, Any]],
                      policy: dict[str, Any], seed: int) -> dict[str, Any]:
    threshold, epsilon = policy["threshold"], policy["epsilon"]
    certificates = _certificates(heldout, models[1], threshold)
    predictions = [_methods(row["current"], models[1], threshold, epsilon, _at_margin(cert, epsilon))
                   for row, cert in zip(heldout, certificates, strict=True)]
    global_curve_predictions = _global_curve_predictions(heldout, models[1])
    layers = {"source_extraction": {**_extraction_summary(heldout), "classifiers": _classifier_metrics(heldout, *models)}}
    for name, conditioned in (("observation_conditioned", True), ("source_to_graph", False)):
        all_methods = (*METHODS, *ABLATIONS)
        rows = [_evaluate_row(entry, method, guess[method], conditioned) for entry, guess in zip(heldout, predictions, strict=True)
                for method in all_methods]
        validate_cells(rows, (row["spec"]["case_id"] for row in heldout), all_methods)
        summaries = [{"method": method, **_aggregate(row for row in rows if row["method"] == method)} for method in all_methods]
        proposed = next(summary for summary in summaries if summary["method"] == "selective")
        layers[name] = {"methods": summaries, "cells": rows,
                        "risk_coverage": _risk_curve(heldout, certificates, conditioned),
                        "matched_coverage": _covered_comparison(heldout, global_curve_predictions, proposed, conditioned),
                        "paired_bootstrap": _paired_interval(rows, seed),
                        "failure_strata": [{"regime": regime, **_aggregate(row for row in rows if row["regime"] == regime
                                            and row["method"] == "selective")} for regime in REGIMES]}
    return layers


def _run_source_digests() -> dict[str, str]:
    package = Path(__file__).resolve().parent
    files = [package / name for name in ("benchmark.py", "learning.py", "synthetic.py", "extraction.py", "matching.py", "schema.py")]
    files.extend(sorted((package / "schemas").glob("*.schema.json")))
    return {path.relative_to(package).as_posix(): sha256(path.read_bytes()).hexdigest() for path in files}


def run_benchmark(output_root: Path, *, seed: int = 271828, variants: int = 6,
                  groups_per_split: dict[str, int] | None = None, stop_after: int | None = None) -> dict[str, Any]:
    """Capture and checkpoint PDF inputs; fit, measure and export a complete sealed benchmark."""
    output = Path(output_root).resolve()
    if output.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("benchmark output requires an external data directory")
    sources_at_start = _run_source_digests()
    specs = plan_corpus(seed, variants, groups_per_split)
    seal = split_digest(specs)
    lock = output / "split.json"
    capture_files = ("synthetic.py", "extraction.py", "matching.py", "schema.py")
    capture_source = {name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in capture_files}
    protocol = {"corpus_version": CORPUS_VERSION, "split_sha256": seal, "seed": seed,
                "capture_source_sha256": capture_source, "cases": [asdict(spec) for spec in specs]}
    if lock.exists() and _verified_read(lock) != protocol:
        raise ValueError("existing output belongs to a different sealed split; choose a separate data directory")
    _atomic_json(lock, protocol)
    captures = _capture_cases(output, specs, seal, stop_after)
    models = _learners(captures, seal, seed)
    threshold = _threshold(captures, models[1])
    epsilon, calibrated = _epsilon(captures, models[1], threshold)
    policy = {"epsilon": epsilon, "unmatched": UNMATCHED_UTILITY, "threshold": threshold,
              "group_bootstrap_samples": GROUP_BOOTSTRAP_SAMPLES}
    heldout = [row for row in captures if row["spec"]["split"] == "test"]
    layers = _evaluate_heldout(heldout, models, policy, seed)
    summary = {"schema_version": "1.0.0", "synthetic": True, "seed": seed, "split_sha256": seal,
               "split_counts": {name: sum(spec.split == name for spec in specs) for name in SPLITS},
               "checkpoint_sha256": {key: checkpoint_digest(model) for key, model in zip(("token_role", "connector_pair"), models, strict=True)},
               "policy": policy, "layers": layers, "live_example": _live_example(heldout, models[1]),
               "comparison_gap": "No current published visual graph transformer has been reproduced on this protocol.",
               "limitations": ["Original vector fixtures have authored label and symbol conventions.",
                               "All numeric model outputs are uncalibrated ranking scores.",
                               "Interval estimates resample authored families and do not measure industrial drawings.",
                               "Observation-conditioned results exclude unobserved pairs; source-to-graph counts them as misses."]}
    if not calibrated:
        summary["limitations"].append("The calibration minimum recall rule had no qualifying point. The zero-margin fallback was used.")
    for model in models:
        _atomic_json(output / "models" / f"{model['task']}.json", model)
    _replay(output, heldout, models, policy)
    if sources_at_start != _run_source_digests():
        raise ValueError("benchmark code or schema changed during the run; no summary was admitted")
    _atomic_json(output / "run-source.json", {"split_sha256": seal, "source_sha256": sources_at_start,
                                              "benchmark_content_sha256": _digest(summary)})
    _atomic_json(output / "benchmark.json", summary)
    return summary


def verify_heldout(output_root: Path) -> dict[str, Any]:
    """Reparse all sealed held-out PDFs and exercise the current evaluator against the frozen checkpoint."""
    from .extraction import extract_documents
    from .matching import candidate_pairs
    from .schema import validate_manifest

    output = Path(output_root).resolve()
    sources_at_start = _run_source_digests()
    summary = _verified_read(output / "benchmark.json")
    seal = _verified_read(output / "split.json")
    specs = tuple(CaseSpec(**spec) for spec in seal["cases"])
    if split_digest(specs) != summary["split_sha256"] or seal["split_sha256"] != summary["split_sha256"]:
        raise ValueError("frozen split differs from benchmark identity")
    models = tuple(_verified_read(output / "models" / name) for name in ("token-role.json", "connector-pair.json"))
    for name, model in zip(("token_role", "connector_pair"), models, strict=True):
        if checkpoint_digest(model) != summary["checkpoint_sha256"][name]:
            raise ValueError("frozen checkpoint differs from measured benchmark identity")
    heldout = []
    for spec in specs:
        if spec.split != "test":
            continue
        case_id = spec.case_id
        if Path(case_id).name != case_id or case_id in {"", ".", ".."}:
            raise ValueError("invalid held-out case filename")
        manifest = validate_manifest(_verified_read(output / "corpus" / f"{case_id}.json")["active"])
        truth = _verified_read(output / "answer-key" / f"{case_id}.json")["active"]
        sources = {sheet["source_sha256"]: (output / "sources" / f"{sheet['source_sha256']}.pdf").read_bytes()
                   for sheet in manifest["sheets"]}
        current = _fixture_capture(Fixture(manifest, sources, truth), extract_documents, candidate_pairs)
        stored = _verified_read(output / "observed" / f"{case_id}.json")
        if (_digest(stored["payload"]) != stored["payload_sha256"] or stored["payload"]["spec"] != asdict(spec)
                or stored["split_sha256"] != summary["split_sha256"]):
            raise ValueError(f"frozen held-out capture integrity failed for {case_id}")
        if _digest(current) != _digest(stored["payload"]["current"]):
            raise ValueError(f"re-extraction changed captured evidence/features for {case_id}")
        heldout.append({"current": current, "spec": asdict(spec)})
    layers = _evaluate_heldout(heldout, models, summary["policy"], summary["seed"])
    if _digest(layers) != _digest(summary["layers"]):
        raise ValueError("latest validator and evaluator changed held-out metrics or curves")
    if sources_at_start != _run_source_digests():
        raise ValueError("validation code changed during held-out verification")
    receipt = {"split_sha256": summary["split_sha256"], "checkpoint_sha256": summary["checkpoint_sha256"],
               "verified_capture_count": len(heldout), "layers_sha256": _digest(layers),
               "same_captures_and_layers": True, "verified_source_sha256": sources_at_start,
               "bake_capture_source_sha256": seal["capture_source_sha256"]}
    _atomic_json(output / "heldout-verification.json", receipt)
    return receipt


def verify_replay(output_root: Path) -> dict[str, Any]:
    """Revalidate every replay bundle against actual source and export numeric parity vectors."""
    from .schema import micro_utility, validate_bundle

    output = Path(output_root).resolve()
    summary = _verified_read(output / "benchmark.json")
    policy = summary["policy"]
    model = _verified_read(output / "models" / "connector-pair.json")
    digest = checkpoint_digest(model)
    if digest != summary["checkpoint_sha256"]["connector_pair"]:
        raise ValueError("replay checkpoint differs from the benchmark")
    index = _verified_read(output / "replay" / "index.json")["cases"]
    verified = []
    examples = []
    regimes = {"reciprocal", "symmetric", "missing-reference", "revision-change", "contradictory-reference", "unknown-flow"}
    for case in index:
        for lane in ("bundle", "previous"):
            relative = case.get(lane)
            if relative is None:
                continue
            if Path(relative).name != relative:
                raise ValueError("replay bundle path must name an indexed file in place")
            path = output / "replay" / relative
            bundle = validate_bundle(_verified_read(path))
            sources = {doc["source_sha256"]: (output / "sources" / f"{doc['source_sha256']}.pdf").read_bytes()
                       for doc in bundle["documents"]}
            validated = validate_bundle(bundle, source_pdfs=sources)
            verified.append({"case_id": case["case_id"], "lane": lane, "bundle_sha256": sha256(path.read_bytes()).hexdigest(),
                             "source_verification": validated["source_verification"]})
            if lane != "bundle" or case["regime"] not in regimes or case["variant"] not in {0, 2}:
                continue
            candidates = []
            for row in bundle["candidates"]:
                vector = pair_features(row)
                score = predict(model, vector)["match"]
                expected_micro = micro_utility(score - (policy["threshold"] - 2 * policy["unmatched"]))
                if row["utility_micro"] != expected_micro:
                    raise ValueError("recorded replay utility disagrees with frozen checkpoint and policy")
                candidates.append({"id": row["id"], "out_id": row["out_id"], "in_id": row["in_id"], "vector": vector,
                                   "raw_model_match_score": score, "utility_micro": expected_micro, "eligible": row["eligible"],
                                   "qualifies": row["qualifies"], "status": row["status"], "margin_micro": row["margin_micro"]})
            inference = bundle["inference"]
            examples.append({"case_id": case["case_id"], "regime": case["regime"], "bundle": relative,
                             "synthetic": True, "split": "test", "candidates": candidates,
                             "optimum_micro": inference["optimum_micro"], "matched_ids": inference["matched_ids"],
                             "forced_ids": sorted(row["id"] for row in candidates if row["status"] == "proposed")})
    result = {"schema_version": "1.0.0", "checkpoint_sha256": digest, "split_sha256": summary["split_sha256"],
              "policy": policy, "feature_names": list(PAIR_FEATURES), "verified_replay": verified, "examples": examples}
    _atomic_json(output / "parity-fixtures.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=271828)
    parser.add_argument("--variants", type=int, default=6)
    parser.add_argument("--one-group-per-split", action="store_true", help="use the bounded preflight corpus")
    parser.add_argument("--stop-after", type=int, help="stop after saving this many new capture checkpoints")
    verify = parser.add_mutually_exclusive_group()
    verify.add_argument("--verify-replay", action="store_true", help="verify an existing bake and export numeric parity vectors")
    verify.add_argument("--verify-heldout", action="store_true", help="reparse and evaluate every held-out case with frozen checkpoints")
    args = parser.parse_args()
    if args.stop_after is not None and args.stop_after < 1:
        parser.error("--stop-after must be positive")
    clock = perf_counter()
    if args.verify_replay:
        result = verify_replay(args.output)
        print(f"Verified {len(result['verified_replay'])} replay bundles against PDF sources in {perf_counter() - clock:.2f} s")
        print(f"Exported {len(result['examples'])} numeric parity examples")
        return 0
    if args.verify_heldout:
        result = verify_heldout(args.output)
        print(f"Reproduced all captures and metrics for {result['verified_capture_count']} held-out issues in {perf_counter() - clock:.2f} s")
        return 0
    groups = {split: 1 for split in SPLITS} if args.one_group_per_split else None
    try:
        summary = run_benchmark(args.output, seed=args.seed, variants=args.variants, groups_per_split=groups,
                                stop_after=args.stop_after)
    except RunInterrupted as exc:
        print(exc)
        return 75
    print(f"Evaluated {summary['split_counts']['test']} held-out issues in {perf_counter() - clock:.2f} s")
    print(f"Sealed split {summary['split_sha256']}")
    print(f"Summary {args.output / 'benchmark.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
