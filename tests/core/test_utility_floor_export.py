from copy import deepcopy
from hashlib import sha256

import pytest
from jsonschema import Draft202012Validator

from pipinggraph.exports import export_dexpi, export_graphml, export_json, import_graphml, validate_dexpi_xml
from pipinggraph.extraction import extract_documents
from pipinggraph.matching import candidate_pairs, connectivity, reconstruct
from pipinggraph.review import ReviewSession, apply_review, review_status
from pipinggraph.schema import ContractError, contract_schema, fingerprint, validate_bundle, validate_contract

from fixtures import drawing, source_case, two_sheets


# Export byte digests independently measured on pre-floor commit 7e20c12f.
@pytest.mark.parametrize(("method", "expected"), [
    ("greedy", "c15546ea03c3213f786dd6b2035e659ff08365b737ff7629dcb9255389a7a81f"),
    ("global", "01e5275c582b17c4e9721dfbd2ab46dd91a4f2de3dcf41e2d56e9659feb26d75"),
    ("selective", "97aa3b4d865840177e1ad67470f732868b906f61fc9e004296e9edc3dedddefa"),
])
def test_no_floor_keeps_pre_feature_json_bytes(method, expected):
    source = extract_documents(*two_sheets(2))
    for graph in (reconstruct(source, method=method),
                  reconstruct(reconstruct(source, minimum_utility=0), method=method, minimum_utility=None)):
        assert graph["schema_version"] == "1.0.0"
        assert "minimum_utility_micro" not in graph["inference"]
        assert sha256(export_json(graph)).hexdigest() == expected


def test_versioned_schemas_are_strict_and_offline():
    source = extract_documents(*two_sheets())
    legacy = reconstruct(source)
    floor = reconstruct(source, minimum_utility=0)
    old = Draft202012Validator(contract_schema("evidence-graph"))
    new = Draft202012Validator(contract_schema("evidence-graph", version="1.1.0"))
    for validator in (old, new):
        validator.check_schema(validator.schema)
    with pytest.raises(ContractError):
        contract_schema("evidence-graph", version="../drawing-manifest")
    assert old.is_valid(legacy) and not old.is_valid(floor)
    assert new.is_valid(floor) and not new.is_valid(legacy)
    assert new.schema["$id"].endswith("/evidence-graph/1.1.0")
    assert floor["manifest"]["schema_version"] == floor["review"]["schema_version"] == "1.0.0"
    validate_contract("evidence-graph", legacy)
    validate_contract("evidence-graph", floor)
    for version, inference in (
        ("1.0.0", floor["inference"]), ("1.1.0", legacy["inference"]),
        ("1.1.0", None), ("9.1.0", floor["inference"]), (["1.1.0"], floor["inference"]),
        ("1.1.0", {**floor["inference"], "minimum_utility_micro": 1_000_000_001}),
        ("1.1.0", {**floor["inference"], "minimum_utility_micro": -1_000_000_001}),
        ("1.1.0", {**floor["inference"], "minimum_utility_micro": True}),
        ("1.1.0", {**floor["inference"], "minimum_utility_micro": 0.5}),
        ("1.1.0", {**floor["inference"], "minimum_utility_micro": 0.0}),
    ):
        with pytest.raises(ContractError):
            validate_bundle({**floor, "schema_version": version, "inference": inference})


def _review(graph, claim_id, sources, session, decision="accepted"):
    return apply_review(
        graph, claim_id=claim_id, decision=decision, actor="Synthetic fixture reviewer",
        reason="Inspected the reciprocal labels and original witness locations",
        source_pdfs=sources, session=session, timestamp="2026-01-01T00:00:00Z",
    )


def test_floor_export_candidate_exact_replay_and_stale_binding(tmp_path):
    supplied, manifest = two_sheets()
    sources = {}
    for key, data in supplied.items():
        path = tmp_path / f"{key}.pdf"
        path.write_bytes(data)
        sources[key] = path.read_bytes()
    source = extract_documents(sources, manifest)
    legacy = reconstruct(source)
    graph = reconstruct(source, minimum_utility=5)
    edge, = graph["edges"]
    session = ReviewSession()
    reviewed = _review(graph, edge["id"], sources, session)
    assert fingerprint(legacy) != fingerprint(reviewed)
    assert graph["candidates"] == legacy["candidates"]
    assert validate_bundle(reviewed, source_pdfs=sources)["source_verification"]["status"] == "verified"
    assert fingerprint(import_graphml(export_graphml(reviewed))) == fingerprint(reviewed)
    xml, receipt, sidecar = export_dexpi(reviewed, source_pdfs=sources, review_session=session)
    assert xml and receipt["status"] == "candidate", receipt["errors"]
    assert receipt["checks"] == {
        "source": "passed", "review": "passed", "profile": "passed",
        "xsd": "passed", "semantic": "passed", "consumer": "not-run",
    }
    assert len(validate_dexpi_xml(xml)["topology"]["continuations"]) == 1
    assert receipt["sidecar_sha256"] == sha256(sidecar).hexdigest()

    changed = reconstruct(reviewed, minimum_utility=6)
    assert changed["candidates"] == graph["candidates"]
    assert review_status(changed, edge["id"], session=session) == "stale"
    xml, stale, _ = export_dexpi(changed, source_pdfs=sources, review_session=session)
    assert xml is None and stale["status"] == "refused"
    assert stale["checks"]["source"] == stale["checks"]["profile"] == "passed"
    assert stale["checks"]["review"] == "failed"
    print("Two PDF files, source and GraphML replay, candidate XML and typed continuation, "
          "same-support floor change refused on stale review")


def test_floor_export_replays_candidate_support_even_after_new_source_bound_review():
    sources, manifest = two_sheets(2)
    base = extract_documents(sources, manifest)
    pair, other, *rest = candidate_pairs(base)
    scores = {pair["id"]: 9, other["id"]: 3, **{row["id"]: 1 for row in rest}}
    graph = reconstruct(base, scores=scores, minimum_utility=4)
    edge, = graph["edges"]

    # The altered record claims a lower threshold and erases the newly admitted bridge.
    # Remaining candidates, components, immutable local observations and chosen edge agree.
    forged = deepcopy(graph)
    forged["inference"]["minimum_utility_micro"] = 3_000_000
    forged["candidates"] = [row for row in forged["candidates"] if row["id"] != other["id"]]
    assert validate_bundle(forged, source_pdfs=sources)["source_verification"]["status"] == "verified"
    session = ReviewSession()
    reviewed = _review(forged, edge["id"], sources, session)
    xml, refused, _ = export_dexpi(
        reviewed, source_pdfs=sources, review_session=session, required_claim_ids=[edge["id"]],
    )
    assert xml is None and refused["status"] == "refused"
    assert refused["checks"]["source"] == refused["checks"]["review"] == "passed"
    assert refused["checks"]["profile"] == "failed"
    assert any("does not reproduce" in error for error in refused["errors"])
    print("Changed floor and omitted candidate refused after exact PDF replay and a current review")


def test_floor_cut_remains_visible_and_cannot_enter_reviewed_projection():
    sources, manifest = two_sheets()
    graph = reconstruct(extract_documents(sources, manifest), minimum_utility=8)
    pair, = graph["candidates"]
    outward = next(port for port in graph["connectors"] if port["direction"] == "out")
    session = ReviewSession()
    with pytest.raises(ContractError, match="utility floor"):
        _review(graph, pair["id"], sources, session)
    rejected = _review(graph, pair["id"], sources, session, "rejected")
    assert review_status(rejected, pair["id"], session=session) == "rejected"
    trace = connectivity(rejected, outward["node_id"], include_proposed=True, review_session=session)
    assert not trace["edge_ids"]
    assert any(item["claim_id"] == pair["id"] and item["reason"] == "utility-floor" for item in trace["frontier"])
    xml, receipt, _ = export_dexpi(
        rejected, source_pdfs=sources, review_session=session, required_claim_ids=[pair["id"]],
    )
    assert xml is None and receipt["status"] == "refused"



def test_tampered_floor_refuses_even_a_local_only_dexpi_projection():
    outgoing = drawing(
        tags=("TANK TK-101", "CENTRIFUGAL-PUMP P-101"),
        annotations=("CONT OUT PROCESS DWG-B/S1 L-001",),
        lines=((60, 297, 60, 267, False), (60, 267, 56, 275, False), (60, 267, 64, 275, False)),
    )
    incoming = drawing(annotations=("CONT IN PROCESS DWG-A/S1 L-001",))
    sources, manifest = source_case(("DWG-A", "S1", "A", outgoing), ("DWG-B", "S1", "B", incoming))
    graph = reconstruct(extract_documents(sources, manifest), minimum_utility=8)
    local, = graph["edges"]
    assert local["scope"] == "local"
    session = ReviewSession()
    graph = _review(graph, local["id"], sources, session)
    options = dict(source_pdfs=sources, review_session=session, required_claim_ids=[local["id"]])
    assert export_dexpi(graph, **options)[1]["status"] == "candidate"

    forged = deepcopy(graph)
    forged["candidates"] = []
    forged = _review(forged, local["id"], sources, session)
    xml, receipt, _ = export_dexpi(forged, **options)
    assert xml is None and receipt["status"] == "refused"
    assert receipt["checks"]["source"] == receipt["checks"]["review"] == "passed"
    assert receipt["checks"]["profile"] == "failed"



def _signed_floor_case():
    sources, manifest = two_sheets()
    base = extract_documents(sources, manifest)
    candidate, = candidate_pairs(base)
    options = {"scores": {candidate["id"]: -2.0000005}, "unmatched": -2}
    outward = next(port["node_id"] for port in base["connectors"] if port["direction"] == "out")
    return sources, base, candidate["id"], outward, options


@pytest.mark.parametrize("operation", ["validation", "review", "traversal"])
def test_floor_cut_cannot_be_downgraded_to_legacy(operation):
    sources, base, candidate_id, outward, options = _signed_floor_case()
    cut = reconstruct(base, **options, minimum_utility=0)
    candidate, = cut["candidates"]
    assert candidate["reasons"] == ["utility-floor"]
    assert candidate["status"] == "rejected" and candidate["component_id"] is None
    downgraded = deepcopy(cut)
    downgraded["schema_version"] = "1.0.0"
    del downgraded["inference"]["minimum_utility_micro"]

    session = ReviewSession()
    operations = {
        "validation": lambda: validate_bundle(downgraded, source_pdfs=sources),
        "review": lambda: _review(downgraded, candidate_id, sources, session),
        "traversal": lambda: connectivity(downgraded, outward, review_session=session),
    }
    with pytest.raises(ContractError, match="utility-floor reason requires") as error:
        operations[operation]()
    assert error.value.code == "candidate-floor"


def test_coherent_no_floor_and_human_review_reason_remain_valid():
    sources, base, candidate_id, outward, options = _signed_floor_case()
    legacy = reconstruct(base, **options)
    assert legacy["schema_version"] == "1.0.0"
    candidate, = legacy["candidates"]
    assert candidate["status"] == "proposed"
    assert "utility-floor" not in candidate["reasons"]
    session = ReviewSession()
    reviewed = apply_review(
        legacy, claim_id=candidate_id, decision="accepted", actor="Synthetic fixture reviewer",
        reason="utility-floor", source_pdfs=sources, session=session, timestamp="2026-01-01T00:00:00Z",
    )
    assert review_status(reviewed, candidate_id, session=session) == "accepted"
    assert reviewed["review"]["entries"][0]["reason"] == "utility-floor"
    assert connectivity(reviewed, outward, review_session=session)["edge_ids"]
