from copy import deepcopy
import json

from lxml import etree
import pytest

from pipinggraph.extraction import extract_documents
from pipinggraph.exports import export_dexpi, export_graphml, export_json, import_graphml, validate_dexpi_xml
from pipinggraph.matching import reconstruct, connectivity
from pipinggraph.review import ReviewSession, apply_review, import_review_log, review_status
from pipinggraph.schema import ContractError, digest, fingerprint, validate_bundle

from fixtures import drawing, source_case, two_sheets


def _local_and_continuation():
    outgoing = drawing(
        tags=("TANK TK-101",),
        annotations=("CONT OUT PROCESS DWG-B/S1 LC-01",),
        lines=((118, 297, 218, 297, False),
               (118, 305, 218, 305, False),
               (218, 297, 209, 301, False),
               (218, 297, 209, 293, False),
               (218, 305, 209, 309, False),
               (218, 305, 209, 301, False)),
    )
    incoming = drawing(annotations=("CONT IN PROCESS DWG-A/S1 LC-01",))
    return source_case(("DWG-A", "S1", "A", outgoing), ("DWG-B", "S1", "B", incoming))


def _record(graph, claim_id, sources, session, decision="accepted"):
    return apply_review(
        graph, claim_id=claim_id, decision=decision, actor="Test reviewer",
        reason="Independent inspection of the two native witness regions",
        source_pdfs=sources, session=session,
    )


def test_source_bound_review_append_only_and_stale():
    sources, manifest = two_sheets()
    graph = reconstruct(extract_documents(sources, manifest))
    session = ReviewSession()
    claim_id = graph["edges"][0]["id"]
    kwargs = dict(claim_id=claim_id, actor="Reviewer", source_pdfs=sources, session=session)
    reviewed = apply_review(graph, decision="accepted", reason="Both continuation marks checked", **kwargs)
    assert review_status(reviewed, claim_id, session=session) == "accepted"
    assert review_status(reviewed, claim_id) == "imported"
    assert graph["review"]["entries"] == []
    updated = apply_review(reviewed, decision="rejected", reason="Superseded conclusion", **kwargs)
    assert [entry["prior"] for entry in updated["review"]["entries"]] == ["unreviewed", "accepted"]
    assert review_status(updated, claim_id, session=session) == "rejected"
    changed = reconstruct(reviewed, epsilon=1.0)
    assert review_status(changed, claim_id, session=session) == "stale"
    falsified = deepcopy(reviewed)
    falsified["review"]["entries"][0]["reason"] = "Overwritten"
    assert review_status(falsified, claim_id, session=session) != "accepted"


def test_graphml_roundtrip_retains_parallel_edge_and_json():
    sources, manifest = _local_and_continuation()
    graph = reconstruct(extract_documents(sources, manifest))
    local = [row for row in graph["edges"] if row["scope"] == "local"]
    assert len(local) == 2 and local[0]["id"] != local[1]["id"]
    assert (local[0]["source"], local[0]["target"]) == (local[1]["source"], local[1]["target"])
    assert json.loads(export_json(graph))["nodes"] == graph["nodes"]
    roundtrip = import_graphml(export_graphml(graph))
    assert fingerprint(roundtrip) == fingerprint(graph)
    assert roundtrip["source_verification"]["status"] == "unverified"
    assert roundtrip["inference"] == graph["inference"]
    assert roundtrip["edges"] == graph["edges"]


def test_export_fails_closed_and_native_candidate_when_reviewed():
    sources, manifest = two_sheets()
    graph = reconstruct(extract_documents(sources, manifest))
    empty, refused, sidecar = export_dexpi(graph)
    assert empty is None
    assert refused["status"] == "refused"
    assert refused["checks"]["source"] == "failed"
    assert sidecar
    session = ReviewSession()
    for edge in graph["edges"]:
        graph = apply_review(
            graph, claim_id=edge["id"], decision="accepted", actor="Reviewer",
            reason="Reciprocal connector labels and sheets checked", source_pdfs=sources, session=session,
        )
    xml, candidate, sidecar = export_dexpi(graph, source_pdfs=sources, review_session=session)
    assert candidate["status"] == "candidate"
    assert candidate["checks"]["xsd"] == candidate["checks"]["semantic"] == "passed"
    assert candidate["checks"]["consumer"] == "not-run"
    assert xml and b"PipeOffPageConnectorObjectReference" in xml
    assert sidecar
    assert validate_dexpi_xml(xml)["ok"]
    assert export_dexpi(graph, source_pdfs=sources)[1]["status"] == "refused"


def test_review_rejects_reused_endpoint_and_truncated_history():
    sources, manifest = two_sheets(2)
    graph = reconstruct(extract_documents(sources, manifest))
    session = ReviewSession()
    pair = graph["candidates"][0]
    other = next(row for row in graph["candidates"] if row["id"] != pair["id"] and row["out_id"] == pair["out_id"])
    reviewed = _record(graph, pair["id"], sources, session)
    with pytest.raises(ContractError, match="reusing"):
        _record(reviewed, other["id"], sources, session)
    with pytest.raises(ContractError, match="truncated"):
        _record(graph, other["id"], sources, session)
    imported = import_review_log(graph, reviewed["review"])
    assert review_status(imported, pair["id"], session=ReviewSession()) == "imported"


def test_production_path_native_bytes_to_review_and_exchange():
    sources, manifest = _local_and_continuation()
    graph = reconstruct(extract_documents(sources, manifest))
    assert len(graph["edges"]) == 3
    session = ReviewSession()
    for row in graph["edges"]:
        graph = _record(graph, row["id"], sources, session)
    assert fingerprint(import_graphml(export_graphml(graph))) == fingerprint(graph)
    xml, receipt, sidecar = export_dexpi(graph, source_pdfs=sources, review_session=session)
    assert receipt["status"] == "candidate", receipt["errors"]
    assert receipt["checks"] == {
        "source": "passed", "review": "passed", "profile": "passed",
        "xsd": "passed", "semantic": "passed", "consumer": "not-run",
    }
    topology = validate_dexpi_xml(xml)["topology"]
    assert len(topology["pipes"]) == 2
    assert len(topology["continuations"]) == 1
    assert receipt["xml_sha256"] == digest(xml)
    assert receipt["sidecar_sha256"] == digest(sidecar)
    assert json.loads(sidecar)["topology"] == topology
    assert export_dexpi(graph, source_pdfs=sources, review_session=session, consumer=lambda _: {})[0] is None
    changed = reconstruct(graph, epsilon=1.0)
    assert export_dexpi(changed, source_pdfs=sources, review_session=session)[0] is None

    # Well-formed, structurally valid XML can still reference the wrong class.
    malformed = etree.fromstring(xml)
    reference = next(node for node in malformed.iter("References") if node.get("property") == "SourceItem")
    reference.set("objects", "#plant")
    check = validate_dexpi_xml(etree.tostring(malformed))
    assert check["xsd_ok"] and not check["semantic_ok"]
    assert any("SourceItem" in error for error in check["errors"])
    print("Production path: two actual PDF sources, 2 parallel pipes, 1 reciprocal continuation, "
          "3 source-bound reviews, GraphML identity preserved, official XSD and semantic readback passed, "
          "independent consumer outstanding, stale and invalid consumer refused")


def test_partial_profile_and_unsupported_required_claim():
    sources, manifest = _local_and_continuation()
    graph = reconstruct(extract_documents(sources, manifest))
    session = ReviewSession()
    cross = next(row for row in graph["edges"] if row["scope"] == "continuation")
    reviewed = _record(graph, cross["id"], sources, session)
    xml, receipt, _ = export_dexpi(
        reviewed, source_pdfs=sources, review_session=session, required_claim_ids=[cross["id"]],
    )
    assert xml and receipt["status"] == "candidate"
    assert sum(loss["field"] == "relation" for loss in receipt["losses"]) == 2
    refused = export_dexpi(
        reviewed, source_pdfs=sources, review_session=session, required_claim_ids=["absent"],
    )[1]
    assert refused["status"] == "refused"


@pytest.mark.parametrize("parser", [import_graphml, validate_dexpi_xml])
def test_xml_without_dtd_or_entities(parser):
    blob = b'<!DOCTYPE Model [<!ENTITY payload SYSTEM "file:///unavailable">]><Model>&payload;</Model>'
    if parser == import_graphml:
        with pytest.raises(ContractError):
            parser(blob)
    else:
        assert not parser(blob)["ok"]


def test_reviewed_candidate_enables_existing_continuation_and_rejection_blocks():
    sources, manifest = two_sheets()
    graph = reconstruct(extract_documents(sources, manifest))
    candidate = next(row for row in graph["candidates"] if row["status"] == "proposed")
    relation = next(row for row in graph["edges"] if row["scope"] == "continuation")
    session = ReviewSession()
    reviewed = _record(graph, candidate["id"], sources, session)
    trace = connectivity(reviewed, relation["source"], review_session=session)
    assert trace["visited"] == [relation["source"], relation["target"]]
    assert trace["edge_ids"] == [relation["id"]]
    xml, receipt, _ = export_dexpi(reviewed, source_pdfs=sources, review_session=session)
    assert xml is not None and receipt["status"] == "candidate"
    # Imported assertions still do not enable traversal.
    assert connectivity(reviewed, relation["source"])["edge_ids"] == []
    blocked = _record(reviewed, relation["id"], sources, session, decision="rejected")
    assert connectivity(blocked, relation["source"], review_session=session)["edge_ids"] == []
    xml, receipt, _ = export_dexpi(blocked, source_pdfs=sources, review_session=session)
    assert xml is None and receipt["status"] == "refused"


def test_emitted_continuation_alias_cannot_be_renamed_to_bypass_rejection():
    sources, manifest = two_sheets()
    graph = reconstruct(extract_documents(sources, manifest))
    relation = next(row for row in graph["edges"] if row["scope"] == "continuation")
    relation["id"] = "renamed-emitted-claim"
    with pytest.raises(ContractError, match="canonical candidate identity"):
        validate_bundle(graph, source_pdfs=sources)
    with pytest.raises(ContractError, match="canonical candidate identity"):
        connectivity(graph, relation["source"], include_proposed=True)
