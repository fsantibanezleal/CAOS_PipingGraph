from copy import deepcopy
import json

import pytest
from jsonschema import Draft202012Validator

from pipinggraph.extraction import extract_documents, extract_pdf
from pipinggraph.matching import reconstruct
from pipinggraph.schema import (
    ContractError, content_hash, content_hash_and_size, contract_schema, fingerprint, validate_bundle, validate_contract,
)

from fixtures import drawing, source_case, two_sheets


def test_authoritative_contracts_producer_consumer_and_order():
    sources, manifest = two_sheets()
    for name in ("drawing-manifest", "evidence-graph", "review-log", "exchange-receipt"):
        Draft202012Validator.check_schema(contract_schema(name))
    Draft202012Validator(contract_schema("drawing-manifest")).validate(manifest)
    graph = extract_documents(sources, manifest)
    Draft202012Validator(contract_schema("evidence-graph")).validate(graph)
    assert {item["revision"] for item in graph["sheets"]} == {"A", "B"}
    assert graph["source_verification"]["status"] == "verified"
    assert validate_bundle(graph)["source_verification"]["status"] == "unverified"
    shuffled = deepcopy(graph)
    shuffled["sheets"].reverse()
    shuffled["manifest"]["sheets"].reverse()
    shuffled["nodes"].reverse()
    shuffled["evidence"].reverse()
    assert fingerprint(shuffled) == fingerprint(graph)
    assert validate_bundle(shuffled, source_pdfs=sources)["source_verification"]["status"] == "verified"


@pytest.mark.parametrize("value", [
    {"ascii": ["line-101", 1, True, None, -0.0]},
    {"equipment": "Bomba ñandú 🧪", "場所": {"Étage": ["café", "𐀀"]}},
    {"control": "\t\n\r\b\f\\\"", "unicode": "\u007f\u0080\u07ff\u0800\uffff\U0001f9ea"},
])
def test_hash_and_size_share_canonical_bytes_and_match_ascii_json_length(value):
    expected_size = len(json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False))
    assert content_hash_and_size(value) == (content_hash(value), expected_size)


def test_ascii_hash_size_skips_duplicate_json_serialization(monkeypatch):
    import pipinggraph.schema as schema

    calls = []
    original = schema.json.dumps

    def observed(*args, **kwargs):
        calls.append(kwargs.get("ensure_ascii"))
        return original(*args, **kwargs)

    monkeypatch.setattr(schema.json, "dumps", observed)
    content_hash_and_size({"line": "P-101", "revision": "A"})
    assert calls and all(value is False for value in calls)


def test_missing_or_conflicting_active_identity_rejected():
    sources, manifest = two_sheets()
    manifest["sheets"].append({**manifest["sheets"][0], "revision": "B"})
    with pytest.raises(ContractError):
        extract_documents(sources, manifest)
    _, manifest = two_sheets()
    del manifest["sheets"][0]["revision"]
    with pytest.raises(ContractError):
        extract_documents(sources, manifest)


def test_pdf_hash_and_project_namespace():
    first = drawing(tags=("TK-101",))
    other = drawing(tags=("TK-102",))
    sources, manifest = source_case(("DWG-A", "S1", "A", first))
    with pytest.raises(ContractError):
        extract_pdf(other, manifest)
    graph = extract_documents(sources, manifest)
    identical_other_project = extract_pdf(first, {**manifest, "project": "other-project"})
    assert graph["sheets"][0]["id"] != identical_other_project["sheets"][0]["id"]
    assert fingerprint(graph) != fingerprint(identical_other_project)


def test_rejects_dangling_nonfinite_and_invalid_geometry():
    sources, manifest = two_sheets()
    graph = extract_documents(sources, manifest)
    altered = deepcopy(graph)
    altered["nodes"][0]["evidence_ids"] = ["absent"]
    with pytest.raises(ContractError):
        validate_bundle(altered)
    altered = deepcopy(graph)
    altered["evidence"][0]["bbox"][0] = float("nan")
    with pytest.raises(ContractError):
        validate_bundle(altered)
    altered = deepcopy(graph)
    altered["evidence"][0]["bbox"][2] = 1000
    with pytest.raises(ContractError):
        validate_bundle(altered)


def test_compiled_validator_keeps_datetime_format_enforcement():
    row = {
        "id": "review-1", "claim_id": "claim-1", "claim_sha256": "a" * 64,
        "graph_sha256": "b" * 64, "issue_sha256": "c" * 64, "profile": "local",
        "actor": "reviewer", "reason": "source inspected", "timestamp": "2026-02-28T12:30:00Z",
        "prior": "unreviewed", "decision": "accepted", "origin": "session",
    }
    validate_contract("review-log", {"schema_version": "1.0.0", "entries": [row]})
    row["timestamp"] = "2026-02-30T12:30:00Z"
    with pytest.raises(ContractError, match="review-log"):
        validate_contract("review-log", {"schema_version": "1.0.0", "entries": [row]})


def test_imported_inference_cannot_overstate_evidence_or_witness_utility():
    sources, manifest = two_sheets(2)
    graph = reconstruct(extract_documents(sources, manifest))
    altered = deepcopy(graph)
    altered["candidates"][0]["qualifies"] = False
    with pytest.raises(ContractError, match="does not agree"):
        validate_bundle(altered)
    altered = deepcopy(graph)
    altered["inference"]["witnesses"][0]["utility_micro"] += 1
    with pytest.raises(ContractError, match="component margin"):
        validate_bundle(altered)
