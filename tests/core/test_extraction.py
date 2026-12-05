from copy import deepcopy

import pytest

from pipinggraph.extraction import extract_pdf
from pipinggraph.schema import ContractError, validate_bundle

from fixtures import drawing, source_case


def extract(data, **selection):
    sources, manifest = source_case(("DWG-NATIVE", "S1", "R3", data))
    manifest["sheets"][0].update(selection)
    return sources, extract_pdf(data, manifest)


def test_pdf_evidence_identity_and_duplicate_tags():
    sources, graph = extract(drawing(tags=("FT-070186", "FT-070186", "TK-101")))
    rows = [row for row in graph["nodes"] if row["tag"] == "FT-070186"]
    assert len(rows) == 2
    assert rows[0]["id"] != rows[1]["id"]
    evidence = {row["id"]: row for row in graph["evidence"]}
    for node in rows:
        row = evidence[node["evidence_ids"][0]]
        assert row["source_sha256"] in sources
        assert row["revision"] == "R3"
        assert row["page_index"] == 0
        assert row["raw_text"] == "FT-070186"
        assert row["bbox"] == node["bbox"]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_pdf_frame_crop_offsets_and_rotation(rotation):
    sources, graph = extract(drawing(crop=(30, 20, 500, 380), rotation=rotation))
    sheet = graph["sheets"][0]
    assert sheet["rotation"] == rotation
    assert sheet["crop_box"] == [30, 20, 500, 380]
    assert (sheet["width"], sheet["height"]) == ((470, 360) if rotation in (0, 180) else (360, 470))
    row = next(item for item in graph["evidence"] if item["raw_text"] == "TK-101")
    assert abs(row["pdf_bbox"][0] - 45) < 0.2
    assert row["pdf_bbox"][1] < 301 < row["pdf_bbox"][3]
    assert validate_bundle(graph, source_pdfs=sources)["source_verification"]["status"] == "verified"


def test_raster_and_crossing_limitations_explicit():
    _, empty = extract(drawing(tags=(), raster=True))
    assert empty["sheets"][0]["status"] == "unsupported"
    assert any(row["code"] == "no-vector-evidence" for row in empty["findings"])
    _, crossing = extract(
        drawing(tags=(), lines=((40, 100, 200, 100, False), (120, 30, 120, 200, True)))
    )
    assert {row["style"] for row in crossing["evidence"]} == {"solid", "dashed"}
    assert not crossing["edges"]
    assert not [node for node in crossing["nodes"] if node["kind"] == "junction"]


def test_tampered_pdf_geometry_is_never_revalidated_by_hash_alone():
    sources, graph = extract(drawing())
    changed = deepcopy(graph)
    row = changed["evidence"][0]
    for axis in (0, 2):
        row["pdf_bbox"][axis] += 1
        row["bbox"][axis] += 1
        changed["nodes"][0]["bbox"][axis] += 1
    assert validate_bundle(changed)["source_verification"]["status"] == "unverified"
    with pytest.raises(ContractError):
        validate_bundle(changed, source_pdfs=sources)


def test_explicit_resource_limits():
    data = b"x" * (15 * 1024**2 + 1)
    _, manifest = source_case(("BIG", "S", "A", data))
    with pytest.raises(ContractError, match="15 MiB"):
        extract_pdf(data, manifest)
    # Place 129 distinct labels within a native bounded page.
    from io import BytesIO
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(1200, 1900))
    canvas.setFont("Helvetica", 9)
    for number in range(129):
        canvas.drawString(10, 1870 - number * 14, f"CONT OUT PROCESS OTHER/S1 A-{number:03}")
    canvas.showPage()
    canvas.save()
    data = stream.getvalue()
    _, manifest = source_case(("MANY", "S", "A", data))
    with pytest.raises(ContractError, match="128"):
        extract_pdf(data, manifest)
