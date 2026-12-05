import pytest

from pipinggraph.benchmark import (_at_margin, _matching_scores, _certificates, _fixture_capture, _proposed_pairs,
                                   UNMATCHED_UTILITY)
from pipinggraph.extraction import extract_documents
from pipinggraph.learning import baseline_checkpoint
from pipinggraph.matching import candidate_pairs, reconstruct
from pipinggraph.synthetic import plan_corpus, render_case


@pytest.mark.parametrize("variant", [0, 2, 5])
def test_active_sources_ground_target_pairs_in_original_pdf_frame(variant):
    spec = next(c for c in plan_corpus(seed=27) if c.regime == "reciprocal" and c.split == "test" and c.variant == variant)
    fixture = render_case(spec)
    capture = _fixture_capture(fixture, extract_documents, candidate_pairs)
    assert capture["parse_error"] is None
    assert capture["recognized_connectors"] == 4
    assert len(capture["truth_pairs"]) == 2
    assert capture["local"]["grounded_candidates"] == 4


def test_tampered_source_and_empty_drawing_remain_explicit():
    specs = plan_corpus(seed=89, variants=1)
    empty = render_case(next(c for c in specs if c.regime == "empty-sheet"))
    capture = _fixture_capture(empty, extract_documents, candidate_pairs)
    assert capture["source_sheets"] == 1
    assert capture["truth_pairs"] == []
    assert capture["bundle"]["sheets"][0]["status"] == "unsupported"
    key = next(iter(empty.source_pdfs))
    with pytest.raises(ValueError, match="digest|hash"):
        extract_documents({key: empty.source_pdfs[key] + b"\n"}, empty.manifest)


def test_stale_references_and_symmetric_truth_stay_out_of_forced_graph():
    specs = plan_corpus(seed=29, variants=1)
    changed = render_case(next(c for c in specs if c.regime == "revision-change"))
    observed = extract_documents(changed.source_pdfs, changed.manifest)
    assert {sheet["revision"] for sheet in observed["sheets"]} == {"B", "E"}
    admitted = reconstruct(observed, method="selective")
    strict = [candidate for candidate in admitted["candidates"] if candidate["status"] == "proposed"]
    assert len(strict) == 1
    symmetric = render_case(next(c for c in specs if c.regime == "symmetric"))
    uncertain = reconstruct(extract_documents(symmetric.source_pdfs, symmetric.manifest), method="selective")
    assert all(row["status"] != "proposed" for row in uncertain["candidates"])
    assert uncertain["inference"]["witnesses"]


def test_reused_certificates_equal_fresh_solves_at_utility_boundaries():
    spec = next(c for c in plan_corpus(seed=29, variants=1) if c.regime == "reciprocal")
    fixture = render_case(spec)
    capture = _fixture_capture(fixture, extract_documents, candidate_pairs)
    model = baseline_checkpoint("connector-pair")
    threshold = 0.50
    certificate, = _certificates([{"current": capture}], model, threshold)
    assert certificate
    scores = _matching_scores(capture["pairs"], model, threshold)
    boundary = min(certificate.values()) / 1_000_000
    for epsilon in (0, boundary - 0.000001, boundary, boundary + 0.000001):
        fresh = reconstruct(capture["bundle"], method="selective", unmatched=UNMATCHED_UTILITY, scores=scores, epsilon=epsilon)
        assert _at_margin(certificate, epsilon) == _proposed_pairs(fresh)
