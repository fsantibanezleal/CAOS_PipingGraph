from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from pipinggraph.extraction import extract_documents, extract_pdf
from pipinggraph.matching import reconstruct
from pipinggraph.schema import ContractError, contract_schema, fingerprint, validate_bundle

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
