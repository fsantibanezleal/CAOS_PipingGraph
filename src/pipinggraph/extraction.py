"""Native PDF observations. The manifest supplies scope, never drawing truth."""

from __future__ import annotations

from collections import defaultdict
from io import BytesIO
from itertools import islice, product
from math import hypot
import re
import unicodedata

import pdfplumber
from pdfminer.pdfpage import PDFPage
from pdfminer.pdftypes import resolve_all
from pdfplumber.utils import extract_words

from .schema import (
    CONNECTOR_LIMIT, GRAPH_LIMIT, PDF_BYTES, PDF_PAGES, SEGMENT_LIMIT, TEXT_LIMIT, VERSION,
    ContractError, affine_frame, box_of, content_hash, digest, inverse_affine, json_bytes, sheet_id,
    stable_id, transform, transform_box, validate_bundle, validate_manifest, within,
)

EXTRACTION_VERSION = f"native-vector-1.0.0+pdfplumber-{pdfplumber.__version__}"
_TAG = re.compile(r"(?:[A-Z0-9]{1,8}-)?([A-Z]{1,10})-\d{1,12}[A-Z0-9]{0,3}(?:-[A-Z0-9]{1,6})?\Z")
_TARGET = re.compile(r"([A-Z0-9_.-]{1,80})/([A-Z0-9_.-]{1,80})(?:@([A-Z0-9_.-]{1,80}))?\Z")
_ROLE = {
    "TK": "equipment", "P": "equipment", "PU": "equipment", "VSL": "equipment",
    "HX": "equipment", "M": "equipment", "CP": "equipment",
    "V": "component", "XV": "component", "FV": "component", "HV": "component", "CV": "component",
    "FT": "instrument", "FIT": "instrument", "FIC": "instrument", "PT": "instrument",
    "PIT": "instrument", "LT": "instrument", "LIT": "instrument", "LIC": "instrument",
    "TT": "instrument", "TIC": "instrument", "PI": "instrument", "TI": "instrument",
}
_EXPLICIT_ROLE = {"TANK": "equipment", "CENTRIFUGAL-PUMP": "equipment", "GATE-VALVE": "component"}
_RAW_GLYPH_LIMIT = 100_000
_ENDPOINT_RADIUS = 18.0


def _round(values) -> list[float]:
    return [round(float(value), 6) + 0.0 for value in values]


def _normalized(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().upper()


def _read_box(raw) -> list[float]:
    a, b, c, d = (float(value) for value in resolve_all(raw))
    return _round([min(a, c), min(b, d), max(a, c), max(b, d)])


def _sheet(page, selection: dict, project: str) -> dict:
    attrs = page.page_obj.attrs
    media_box = _read_box(attrs["MediaBox"])
    crop_box = _read_box(attrs.get("CropBox", attrs["MediaBox"]))
    rotation = page.rotation
    if rotation not in (0, 90, 180, 270):
        raise ContractError("pdf-rotation", "PDF rotation must be a multiple of 90 degrees")
    if not within(crop_box, media_box) or any(crop_box[i] >= crop_box[i + 2] for i in range(2)):
        raise ContractError("pdf-frame", "PDF CropBox must be a non-empty region inside MediaBox")
    matrix, width, height = affine_frame(crop_box, rotation)
    return {
        **selection,
        "id": sheet_id(project, selection),
        "coordinate_units": "pdf-point",
        "coordinate_origin": "top-left",
        "media_box": media_box,
        "crop_box": crop_box,
        "rotation": rotation,
        "pdf_to_view": matrix,
        "width": width,
        "height": height,
        "status": "vector",
    }


def _original_box(item, offset, from_layout):
    x0, top, x1, bottom = (
        item["x0"] - offset[0], item["top"] - offset[1], item["x1"] - offset[0], item["bottom"] - offset[1],
    )
    return transform_box((x0, top, x1, bottom), from_layout)


def _word_rows(page, sheet, offset, from_layout):
    # Word reconstruction is done in the original page's writing frame so a
    # /Rotate viewer instruction does not change what the source text says.
    chars = page.chars
    if len(chars) > _RAW_GLYPH_LIMIT:
        raise ContractError("glyph-limit", f"PDF page has more than {_RAW_GLYPH_LIMIT} native glyphs")
    unrotated, _, _ = affine_frame(sheet["media_box"], 0)
    back = inverse_affine(unrotated)
    native_chars = []
    clipped = 0
    for char in chars:
        raw = _original_box(char, offset, from_layout)
        if not within(raw, sheet["crop_box"]):
            clipped += 1
            continue
        x0, top, x1, bottom = transform_box(raw, unrotated)
        m0, m1, *_ = char["matrix"]
        start = transform((0, 0), from_layout)
        end = transform((m0, -m1), from_layout)
        horizontal = abs(end[0] - start[0]) >= abs(end[1] - start[1])
        native_chars.append({
            **char, "x0": x0, "x1": x1, "top": top, "bottom": bottom,
            "doctop": top, "height": bottom - top, "width": x1 - x0, "upright": horizontal,
        })
    words = extract_words(native_chars, x_tolerance=2.5, y_tolerance=2.5)
    if len(words) > TEXT_LIMIT:
        raise ContractError("token-limit", f"PDF page has more than {TEXT_LIMIT} native text tokens")
    lines = []
    for word in sorted(words, key=lambda item: (item["top"], item["x0"], item["text"])):
        row_top = word["top"]
        if not lines or row_top - lines[-1][0] > 2.5:
            lines.append((row_top, []))
        lines[-1][1].append(word)
    result = [
        [
            (word["text"], _round(transform_box(
                (word["x0"], word["top"], word["x1"], word["bottom"]), back,
            )))
            for word in sorted(line, key=lambda word: (word["x0"], word["text"]))
        ]
        for _, line in lines
    ]
    return result, clipped


def _groups(words: list[tuple[str, list[float]]]):
    i = 0
    while i < len(words):
        token = _normalized(words[i][0])
        sequence = [_normalized(word[0]) for word in words[i:i + 6]]
        if token == "CONT" and len(sequence) >= 5 and sequence[1] in ("OUT", "IN", "UNKNOWN"):
            count = 6 if sequence[5:] == ["MULTIWAY"] else 5
            group = words[i:i + count]
            raw = " ".join(word for word, _ in group)
            box = box_of([(bounds[j], bounds[j + 1]) for _, bounds in group for j in (0, 2)])
            yield raw, _round(box), "connector"
            i += count
        elif token in _EXPLICIT_ROLE and i + 1 < len(words) and _TAG.fullmatch(sequence[1]):
            group = words[i:i + 2]
            raw = " ".join(word for word, _ in group)
            box = box_of([(bounds[j], bounds[j + 1]) for _, bounds in group for j in (0, 2)])
            yield raw, _round(box), "explicit"
            i += 2
        else:
            raw, box = words[i]
            yield raw, box, "text"
            i += 1


def _evidence(sheet, *, primitive, pdf_bbox, bbox, text=None, points=None, style="unknown"):
    return {
        "sheet_id": sheet["id"],
        "source_sha256": sheet["source_sha256"],
        "revision": sheet["revision"],
        "page_index": sheet["page_index"],
        "primitive": primitive,
        "extraction_version": EXTRACTION_VERSION,
        "pdf_bbox": _round(pdf_bbox),
        "bbox": _round(bbox),
        "raw_text": text,
        "normalized_text": _normalized(text) if text is not None else None,
        "points": points,
        "style": style,
    }


def _with_ids(records, prefix):
    duplicates = defaultdict(int)
    for row in records:
        key = content_hash(row)
        ordinal = duplicates[key]
        duplicates[key] += 1
        yield {"id": stable_id(prefix, key, ordinal), **row}


def _primitives(page, sheet, offset, from_layout):
    objects = page.lines + page.curves + page.rects
    if len(objects) > SEGMENT_LIMIT:
        raise ContractError("segment-limit", f"PDF page has more than {SEGMENT_LIMIT} vector primitives")
    records = []
    clipped = 0
    for obj in objects:
        primitive = "line" if obj["object_type"] == "line" else "curve"
        # Path coordinates include Bézier control points. The public points
        # describe their support, not a sampled centreline.
        source_pts = [point for _, *points in obj.get("path", ()) for point in points] or obj["pts"]
        if len(source_pts) > 128:
            raise ContractError("path-limit", "A native vector primitive has more than 128 control points")
        if len(source_pts) < 2:
            continue
        raw = [
            _round(transform((x - offset[0], y - offset[1]), from_layout)) for x, y in source_pts
        ]
        bounds = box_of(raw)
        if not within(bounds, sheet["crop_box"]):
            clipped += 1
            continue
        view = [_round(transform(point, sheet["pdf_to_view"])) for point in raw]
        dash = obj.get("dash")
        style = "dashed" if dash and dash[0] else "solid"
        records.append(_evidence(sheet, primitive=primitive, pdf_bbox=bounds, bbox=box_of(view),
                                 points=view, style=style))
    return sorted(records, key=json_bytes), clipped


def _node(item: dict, kind: str, tag: str | None, origin: str) -> dict:
    return {
        "id": stable_id("item", item["id"], kind), "sheet_id": item["sheet_id"],
        "kind": kind, "tag": tag, "label": item["raw_text"], "bbox": list(item["bbox"]),
        "evidence_ids": [item["id"]], "origin": origin,
    }


def _port(item, node):
    _, direction, medium, destination_token, line, *detail = item["normalized_text"].split()
    match = _TARGET.fullmatch(destination_token)
    target = None
    if match:
        drawing_id, sheet_label, revision = match.groups()
        target = {"drawing_id": drawing_id, "sheet_label": sheet_label, "revision": revision}
    return {
        "id": stable_id("port", item["id"]), "node_id": node["id"], "sheet_id": item["sheet_id"],
        "label": item["raw_text"], "line_id": None if line == "?" else line,
        "direction": direction.lower(), "medium": medium.lower() if medium in ("PROCESS", "SIGNAL") else "unknown",
        "target": target, "continuation": "multiway" if detail else "one-to-one", "evidence_ids": [item["id"]],
    }


def _gap(point, box) -> float:
    x, y = point
    x0, y0, x1, y1 = box
    return hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1))


def _near_nodes(point, nodes, single_medium):
    options = []
    for row in nodes:
        if single_medium == "signal" and row["kind"] == "equipment":
            continue
        if single_medium == "process" and row["kind"] == "instrument":
            continue
        distance = _gap(point, row["bbox"])
        if distance <= _ENDPOINT_RADIUS:
            options.append((distance, row["id"], row))
    options.sort()
    return [row for distance, _, row in options if distance <= options[0][0] + 2.0]


def _arrow(tip, other, segments):
    x, y = tip
    dx, dy = x - other[0], y - other[1]
    norm = hypot(dx, dy)
    sides = {1: [], -1: []}
    for record in segments:
        if record["style"] != "solid":
            continue
        a, b = record["points"][0], record["points"][-1]
        for closer, farther in ((a, b), (b, a)):
            if _gap(tip, (*closer, *closer)) > 1.0:
                continue
            tx, ty = farther[0] - x, farther[1] - y
            back = -(tx * dx + ty * dy) / norm
            side = (tx * -dy + ty * dx) / norm
            if 2.5 <= back <= 16 and 1.5 <= abs(side) <= 12:
                sides[1 if side > 0 else -1].append(record["id"])
    return sorted(sides[1])[:1] + sorted(sides[-1])[:1] if all(sides.values()) else []


def _edge_candidates(records, nodes, ports, findings):
    edges = []
    lines = [row for row in records if row["primitive"] == "line"]
    short = [
        row for row in lines
        if hypot(row["bbox"][2] - row["bbox"][0], row["bbox"][3] - row["bbox"][1]) <= 20
    ]
    media = {port["node_id"]: port["medium"] for port in ports}
    for row in lines:
        start, end = row["points"][0], row["points"][-1]
        if hypot(start[0] - end[0], start[1] - end[1]) < 20:
            continue
        kind = "signal" if row["style"] == "dashed" else "process"
        first = _near_nodes(start, nodes, kind)
        second = _near_nodes(end, nodes, kind)
        if not first or not second:
            continue
        forward, inverse = _arrow(end, start, short), _arrow(start, end, short)
        direction = "forward" if bool(forward) != bool(inverse) else "unknown"
        witnesses = forward or inverse
        if inverse and not forward:
            first, second = second, first
        if len(first) * len(second) > 32:
            findings.append({
                "code": "association-unresolved", "severity": "warning",
                "message": f"Dense endpoint at {row['id']} has more than 32 geometric label associations.",
                "claim_ids": [],
            })
            continue
        for a, b in product(first, second):
            if a["id"] == b["id"]:
                continue
            if any(media.get(node["id"], kind) not in (kind, "unknown") for node in (a, b)):
                continue
            certain_geometry = direction == "forward" and len(first) == len(second) == 1
            edges.append({
                "id": stable_id("relation", row["id"], a["id"], b["id"]),
                "source": a["id"], "target": b["id"], "kind": kind, "scope": "local",
                "direction": direction, "status": "proposed" if certain_geometry else "ambiguous",
                "method": "bounded-endpoint-association-v1",
                "evidence_ids": sorted({row["id"], *a["evidence_ids"], *b["evidence_ids"], *witnesses}),
            })
            if len(edges) > GRAPH_LIMIT:
                raise ContractError("graph-limit", f"Evidence graph is limited to {GRAPH_LIMIT} elements")
    return edges


def _read_page(page, selection, project):
    sheet = _sheet(page, selection, project)
    media_matrix, _, _ = affine_frame(sheet["media_box"], sheet["rotation"])
    offset = page.mediabox[:2]
    from_layout = inverse_affine(media_matrix)
    rows, clipped_text = _word_rows(page, sheet, offset, from_layout)
    text = []
    roles = []
    for row in rows:
        for raw, bounds, role in _groups(row):
            if len(raw) > 160 and role != "text":
                raise ContractError("label-limit", "A structured drawing label exceeds 160 characters")
            text.append(_evidence(sheet, primitive="text", pdf_bbox=bounds,
                                  bbox=transform_box(bounds, sheet["pdf_to_view"]), text=raw))
            roles.append(role)
    native, clipped_vector = _primitives(page, sheet, offset, from_layout)
    words = list(_with_ids(text, "observation"))
    geometry = list(_with_ids(native, "observation"))
    nodes, ports, findings = [], [], []
    for record, role in zip(words, roles, strict=True):
        normalized = record["normalized_text"]
        if role == "connector":
            node = _node(record, "connector", None, "explicit")
            port = _port(record, node)
            ports.append(port)
            nodes.append(node)
            if port["target"] is None:
                findings.append({
                    "code": "continuation-target-unresolved", "severity": "warning",
                    "message": "Continuation destination is missing or unreadable.", "claim_ids": [port["id"]],
                })
        elif role == "explicit":
            symbol, tag = normalized.split()
            nodes.append(_node(record, _EXPLICIT_ROLE[symbol], tag, "explicit"))
        elif (match := _TAG.fullmatch(normalized)) is not None:
            nodes.append(_node(record, _ROLE.get(match[1], "unknown"), normalized, "label"))
    if not words and not geometry:
        sheet["status"] = "unsupported"
        findings.append({
            "code": "no-vector-evidence", "severity": "warning",
            "message": f"{sheet['drawing_id']}/{sheet['sheet_label']} has no supported native vector evidence. "
                       "Use a vector export or review the source sheet separately.",
            "claim_ids": [],
        })
    elif page.images:
        findings.append({
            "code": "image-layer-unread", "severity": "warning",
            "message": "The image layer is outside native vector extraction and may contain additional detail.",
            "claim_ids": [],
        })
    if clipped_text or clipped_vector:
        findings.append({
            "code": "outside-crop", "severity": "info",
            "message": f"Excluded {clipped_text} glyphs and {clipped_vector} primitives outside the visible CropBox.",
            "claim_ids": [],
        })
    return sheet, words + geometry, nodes, ports, _edge_candidates(geometry, nodes, ports, findings), findings


def _check_bytes(pdf_bytes):
    if not isinstance(pdf_bytes, bytes):
        raise ContractError("pdf-bytes", "The PDF source must be bytes")
    if len(pdf_bytes) > PDF_BYTES:
        raise ContractError("pdf-size", "PDF source exceeds 15 MiB")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ContractError("pdf-signature", "Source does not begin with a PDF signature")


def extract_pdf(pdf_bytes: bytes, manifest: dict) -> dict:
    """Extract a selected issue bound to one PDF source."""
    _check_bytes(pdf_bytes)
    return extract_documents({digest(pdf_bytes): pdf_bytes}, manifest)


def extract_documents(source_pdfs: dict[str, bytes], manifest: dict) -> dict:
    """Produce a source-verified evidence graph from actual selected PDF bytes."""
    manifest = validate_manifest(manifest)
    sources = defaultdict(list)
    for row in manifest["sheets"]:
        sources[row["source_sha256"]].append(row)
    if not isinstance(source_pdfs, dict) or source_pdfs.keys() != sources.keys():
        raise ContractError("source-set", "Supplied PDF digests must exactly match the selected issue")
    bundle = {
        "schema_version": VERSION, "case_id": manifest["case_id"], "synthetic": manifest["synthetic"],
        "manifest": manifest, "issue_sha256": content_hash(manifest), "documents": [], "sheets": [],
        "evidence": [], "nodes": [], "connectors": [], "edges": [], "findings": [], "candidates": [],
        "models": [], "inference": None, "review": {"schema_version": VERSION, "entries": []},
        "source_verification": {"status": "unverified", "verified_digests": []},
    }
    for source_sha, selections in sorted(sources.items()):
        data = source_pdfs[source_sha]
        _check_bytes(data)
        if digest(data) != source_sha:
            raise ContractError("source-digest", "Supplied PDF bytes differ from the selected issue digest")
        bundle["documents"].append({"source_sha256": source_sha, "source_label": selections[0]["source_label"]})
        try:
            with pdfplumber.open(BytesIO(data)) as pdf:
                page_count = len(list(islice(PDFPage.create_pages(pdf.doc), PDF_PAGES + 1)))
                if page_count > PDF_PAGES:
                    raise ContractError("pdf-page-limit", f"PDF source exceeds {PDF_PAGES} pages")
                for row in sorted(selections, key=lambda value: value["page_index"]):
                    page_index = row["page_index"]
                    if page_index >= page_count:
                        raise ContractError("pdf-page-address", "Selected PDF page is outside the source")
                    sheet, evidence, nodes, ports, edges, findings = _read_page(
                        pdf.pages[page_index], row, manifest["project"],
                    )
                    bundle["sheets"].append(sheet)
                    for key, values in zip(
                        ("evidence", "nodes", "connectors", "edges", "findings"),
                        (evidence, nodes, ports, edges, findings), strict=True,
                    ):
                        bundle[key].extend(values)
                    if len(bundle["connectors"]) > CONNECTOR_LIMIT:
                        raise ContractError("connector-limit", f"At most {CONNECTOR_LIMIT} continuation endpoints are admitted")
        except ContractError:
            raise
        except Exception as exc:  # PDF parser implementation exceptions vary by malformed source.
            raise ContractError("pdf-parse", f"PDF {source_sha[:12]} could not be interpreted: {type(exc).__name__}") from exc
    bundle = validate_bundle(bundle)
    bundle["source_verification"] = {"status": "verified", "verified_digests": sorted(sources)}
    return bundle
