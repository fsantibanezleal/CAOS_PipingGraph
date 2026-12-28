from collections import Counter, defaultdict
from hashlib import sha256

from pipinggraph.synthetic import REGIMES, plan_corpus, render_case, split_digest


def test_group_seal_and_variant_coverage():
    cases = plan_corpus(seed=17)
    assert len(REGIMES) >= 12
    groups = defaultdict(set)
    coverage = defaultdict(set)
    for case in cases:
        groups[case.family_id].add(case.split)
        coverage[(case.regime, case.split)].add(case.variant)
    assert all(len(splits) == 1 for splits in groups.values())
    assert len(coverage) == 4 * len(REGIMES)
    assert all(variants == set(range(6)) for variants in coverage.values())
    assert split_digest(cases) == split_digest(tuple(reversed(cases)))


def test_renderer_emits_stable_pdf_hashes_and_excludes_truth_from_manifest():
    case = next(case for case in plan_corpus(91) if case.regime == "symmetric")
    a = render_case(case)
    b = render_case(case)
    assert a == b
    assert set(a.source_pdfs) == {entry["source_sha256"] for entry in a.manifest["sheets"]}
    for key, value in a.source_pdfs.items():
        assert value.startswith(b"%PDF")
        assert sha256(value).hexdigest() == key
    assert set(a.manifest) == {"schema_version", "case_id", "project", "issue_id", "synthetic", "sheets"}
    assert Counter(mark["role"] for mark in a.truth["text"])["continuation"] == 4
    assert len(a.truth["continuations"]) == 2
    assert a.truth["continuations"][0][0] not in str(a.manifest)


def test_revision_variants_keep_prior_bytes_separate():
    case = next(case for case in plan_corpus(4) if case.regime == "revision-change")
    fixture = render_case(case)
    assert fixture.prior is not None
    current = fixture.manifest["sheets"]
    previous = fixture.prior.manifest["sheets"]
    assert len({row["revision"] for row in current}) == 2
    assert current[0]["drawing_id"] == previous[0]["drawing_id"]
    assert current[0]["revision"] != previous[0]["revision"]
    assert current[0]["source_sha256"] != previous[0]["source_sha256"]
