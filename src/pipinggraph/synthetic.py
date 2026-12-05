"""Deterministic authored drawings and a separate source-geometry answer key."""

from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import json
from math import hypot
from random import Random
from typing import Any


REGIMES = (
    "single-sheet", "long-identifiers", "duplicate-tags", "crossing", "reciprocal",
    "repeated-line", "missing-reference", "contradictory-reference", "unknown-flow",
    "revision-change", "renamed-moved", "symmetric", "dangling", "empty-sheet",
)
SPLITS = ("train", "validation", "calibration", "test")
DEFAULT_GROUPS = {"train": 2, "validation": 1, "calibration": 1, "test": 2}
VARIANTS = ("plain", "offset", "quarter-turn", "line-breaks", "dense", "type-shift")
CORPUS_LICENSE = "CC0-1.0"
CORPUS_VERSION = "1.0.0"
PAGE_SIZE = (792, 612)


@dataclass(frozen=True)
class CaseSpec:
    case_id: str
    family_id: str
    regime: str
    split: str
    variant: int
    seed: int


@dataclass(frozen=True)
class Fixture:
    manifest: dict[str, Any]
    source_pdfs: dict[str, bytes]
    truth: dict[str, Any]
    prior: Fixture | None = None


@dataclass(frozen=True)
class _Text:
    key: str
    role: str
    text: str
    x: float
    y: float
    size: float = 10.0


@dataclass(frozen=True)
class _Line:
    a: tuple[float, float]
    b: tuple[float, float]
    medium: str = "process"


@dataclass(frozen=True)
class _Sheet:
    drawing: str
    label: str
    revision: str
    sequence: int
    rotation: int
    text: tuple[_Text, ...]
    lines: tuple[_Line, ...]
    local_links: tuple[tuple[str, str, str], ...] = ()


def _seed(*parts: str | int) -> int:
    joined = "\x1f".join(map(str, parts)).encode("utf-8")
    return int.from_bytes(sha256(joined).digest()[:8], "big")


def plan_corpus(
    seed: int = 271828,
    variants: int = 6,
    groups_per_split: dict[str, int] | None = None,
) -> tuple[CaseSpec, ...]:
    """Assign each independent topology family as a whole before rendering or fitting."""
    groups = DEFAULT_GROUPS if groups_per_split is None else groups_per_split
    if set(groups) != set(SPLITS) or any(type(n) is not int or not 1 <= n <= 8 for n in groups.values()):
        raise ValueError("each sealed split requires one to eight groups per regime")
    if type(variants) is not int or not 1 <= variants <= len(VARIANTS):
        raise ValueError("variants must be between 1 and 6")
    cases = []
    for regime in REGIMES:
        order = list(range(sum(groups.values())))
        Random(_seed(seed, regime, "groups")).shuffle(order)
        first = 0
        for split in SPLITS:
            for family in order[first:first + groups[split]]:
                family_seed = _seed(seed, regime, family)
                family_id = f"{regime}-{family_seed:016x}"
                cases.extend(
                    CaseSpec(f"{family_id}-v{variant + 1}", family_id, regime, split, variant, family_seed)
                    for variant in range(variants)
                )
            first += groups[split]
    return tuple(cases)


def split_digest(cases: tuple[CaseSpec, ...]) -> str:
    """Seal scope, group identity, assignment, and variant, irrespective of listing order."""
    rows = sorted((c.case_id, c.family_id, c.regime, c.split, c.variant, c.seed) for c in cases)
    if len({row[0] for row in rows}) != len(rows):
        raise ValueError("duplicate corpus case identifier")
    groups: dict[str, str] = {}
    for _, family, _, split, _, _ in rows:
        if groups.setdefault(family, split) != split:
            raise ValueError("a corpus family crosses multiple splits")
    return sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def _font(spec: CaseSpec) -> str:
    return "Times-Roman" if spec.variant == 5 and spec.split == "test" else "Helvetica"


def _drawings(spec: CaseSpec, *, prior: bool) -> tuple[list[_Sheet], list[tuple[str, str]]]:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    random = Random(spec.seed)
    serial = spec.seed & 0xFFFFFF
    names = [f"DWG-{serial:06X}-{letter}" for letter in "ABC"]
    single = spec.regime in {"single-sheet", "long-identifiers", "crossing", "empty-sheet"}
    count = 1 if single else 3 if spec.regime == "repeated-line" else 2
    rotation = (0, 0, 90, 0, 0, 270)[spec.variant]
    y_shift = (0, 12, 0, -10, 15, -8)[spec.variant]
    x_shift = (0, 13, 0, 8, -7, 10)[spec.variant]
    sheets = []
    stem = random.randrange(101, 699)
    for index, name in enumerate(names[:count]):
        sheet_prefix = chr(97 + index)
        revision = ("B", "E", "R3")[index]
        sequence = (2, 5, 3)[index]
        if prior and index == 0:
            revision, sequence = "A", 1
        if spec.regime == "empty-sheet":
            sheets.append(_Sheet(name, f"S{index + 1:02}", revision, sequence, rotation, (), ()))
            continue
        raw_tags = [f"TK-{stem + index}", f"P-{stem + index + 11}", f"FT-{stem + index + 21}"]
        if spec.regime == "duplicate-tags":
            raw_tags[1] = f"P-{stem}"
            raw_tags[2] = raw_tags[1]
        if spec.regime == "long-identifiers":
            raw_tags[2] = f"FT-{random.randrange(1000000, 9999999)}"
        if spec.regime == "renamed-moved" and not prior and index == 0:
            raw_tags[1] = f"P-{stem + 71}"
        tag_x = 110 + x_shift + random.randrange(-9, 10)
        tag_y = 435 + y_shift + random.randrange(-7, 8)
        marks = [
            _Text(f"{sheet_prefix}-title", "annotation", "ENGINEERING HANDOVER | TEST DRAWING", 58, 552, 13),
            _Text(f"{sheet_prefix}-document", "annotation", f"{name}  S{index + 1:02}  ISSUE {revision}", 58, 529, 10),
            _Text(f"{sheet_prefix}-note", "annotation", "VERIFY CONTINUATION AGAINST DRAWING INDEX", 58, 84, 9),
        ]
        marks.extend(
            _Text(f"{sheet_prefix}-equipment-{j}", "tag", tag, tag_x, tag_y - 94 * j)
            for j, tag in enumerate(raw_tags)
        )
        if spec.regime == "renamed-moved" and not prior and index == 0:
            marks[-2] = replace(marks[-2], x=tag_x + 39, y=tag_y - 103)
        if spec.variant == 4:
            marks.append(_Text(f"{sheet_prefix}-dense", "annotation", "REFERENCE DIMENSIONS IN MILLIMETRES", 76, 135, 8))
        lines = [
            _Line((tag_x - 16, tag_y + 2), (tag_x - 16, tag_y - 89)),
            _Line((tag_x - 22, tag_y - 90), (tag_x - 22, tag_y - 184), "signal"),
        ]
        if spec.regime == "crossing":
            lines.extend((
                _Line((250, 218), (594, 218)),
                _Line((385, 178), (385, 265), "signal"),
            ))
        sheets.append(_Sheet(name, f"S{index + 1:02}", revision, sequence, rotation, tuple(marks), tuple(lines)))
    if single:
        return sheets, []

    def target(index: int, revision: str = "") -> str:
        sheet = sheets[index]
        return f"{sheet.drawing}/{sheet.label}{revision}"

    def connector(index: int, row: int, direction: str, medium: str, dest: str, line: int) -> str:
        sheet = sheets[index]
        key = f"{chr(97 + index)}-continuation-{row}"
        x = 383 + x_shift + random.randrange(-8, 9)
        y = 463 + y_shift - 93 * row
        printed = f"CONT {direction} {medium} {dest} LINE-{line:03}"
        marker = _Text(key, "continuation", printed, x, y, 9)
        tags = [mark for mark in sheet.text if mark.role == "tag"]
        tag = tags[2] if medium == "SIGNAL" else tags[row % 2]
        a = (tag.x + stringWidth(tag.text, _font(spec), tag.size) + 6, tag.y + 3)
        b = (x - 7, y + 3)
        support = _Line(a, b, medium.lower())
        lines = (support,)
        if spec.variant == 3:
            middle = (support.a[0] + support.b[0]) / 2
            midpoint_y = (support.a[1] + support.b[1]) / 2
            lines = (_Line(support.a, (middle - 4, midpoint_y), support.medium),
                     _Line((middle + 4, midpoint_y), support.b, support.medium))
        if direction in {"OUT", "IN"} and spec.variant != 3:
            tip, tail = (b, a) if direction == "OUT" else (a, b)
            dx, dy = tip[0] - tail[0], tip[1] - tail[1]
            scale = hypot(dx, dy)
            ux, uy = dx / scale, dy / scale
            lines += tuple(_Line(tip, (tip[0] - 7 * ux + side * 4 * uy, tip[1] - 7 * uy - side * 4 * ux))
                           for side in (-1, 1))
        links = (*sheet.local_links, (tag.key, marker.key, medium.lower()))
        sheets[index] = replace(sheet, text=(*sheet.text, marker), lines=(*sheet.lines, *lines), local_links=links)
        return key

    links = []
    first_line = random.randrange(100, 899)
    if spec.regime == "dangling":
        connector(0, 0, "OUT", "PROCESS", "DWG-ABSENT/S04", first_line)
        return sheets, links
    if spec.regime == "symmetric":
        for row in range(2):
            a = connector(0, row, "OUT", "PROCESS", target(1), first_line)
            b = connector(1, row, "IN", "PROCESS", target(0), first_line)
            links.append((a, b))
        return sheets, links

    a = connector(0, 0, "OUT", "PROCESS", target(1), first_line)
    b = connector(1, 0, "IN", "PROCESS", target(0), first_line)
    links.append((a, b))
    line = first_line + (0 if spec.regime == "repeated-line" else 1)
    if spec.regime == "missing-reference":
        a = connector(0, 1, "OUT", "PROCESS", "?", line)
        b = connector(1, 1, "IN", "PROCESS", target(0), line)
    elif spec.regime == "contradictory-reference":
        connector(0, 1, "OUT", "PROCESS", "DWG-WRONG/S09", line)
        connector(1, 1, "IN", "PROCESS", target(0), line)
        return sheets, links
    elif spec.regime == "unknown-flow":
        a = connector(0, 1, "UNKNOWN", "PROCESS", target(1), line)
        b = connector(1, 1, "IN", "PROCESS", target(0), line)
    elif spec.regime == "revision-change" and not prior:
        connector(0, 1, "OUT", "PROCESS", target(1, "@D"), line)
        connector(1, 1, "IN", "PROCESS", target(0, "@A"), line)
        return sheets, links
    elif spec.regime == "repeated-line":
        a = connector(0, 1, "OUT", "PROCESS", target(2), line)
        b = connector(2, 0, "IN", "PROCESS", target(0), line)
    else:
        medium = "PROCESS" if spec.regime == "duplicate-tags" else "SIGNAL"
        a = connector(0, 1, "OUT", medium, target(1), line)
        b = connector(1, 1, "IN", medium, target(0), line)
    links.append((a, b))
    return sheets, links


def _render_sheet(sheet: _Sheet, font: str) -> bytes:
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream, pagesize=PAGE_SIZE, invariant=1, pageCompression=1)
    canvas.setTitle("Authored engineering handover fixture")
    canvas.setAuthor("TracePID synthetic evidence")
    canvas.setSubject(f"Synthetic vector drawing {sheet.drawing}/{sheet.label}, revision {sheet.revision}.")
    canvas.setPageRotation(sheet.rotation)
    canvas.setLineWidth(1.1)
    if sheet.text:
        canvas.line(58, 515, 735, 515)
        canvas.line(58, 105, 735, 105)
    for line in sheet.lines:
        canvas.setDash([5, 3] if line.medium == "signal" else [])
        canvas.line(*line.a, *line.b)
    canvas.setDash([])
    for mark in sheet.text:
        canvas.setFont(font, mark.size)
        canvas.drawString(mark.x, mark.y, mark.text)
        if mark.role == "tag":
            if mark.text.startswith("TK-"):
                canvas.roundRect(mark.x - 59, mark.y - 13, 40, 27, 6)
            elif mark.text.startswith("P-"):
                canvas.circle(mark.x - 41, mark.y + 3, 14)
                canvas.line(mark.x - 45, mark.y - 3, mark.x - 33, mark.y + 3)
                canvas.line(mark.x - 33, mark.y + 3, mark.x - 45, mark.y + 9)
            else:
                canvas.circle(mark.x - 41, mark.y + 3, 13)
                canvas.line(mark.x - 54, mark.y + 3, mark.x - 28, mark.y + 3)
    canvas.showPage()
    canvas.save()
    return stream.getvalue()


def _fixture(spec: CaseSpec, *, prior: bool) -> Fixture:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    sheets, links = _drawings(spec, prior=prior)
    font = _font(spec)
    mark_index = [(sheet, mark) for sheet in sheets for mark in sheet.text]
    # The answer key is authored from the drawing plan before the source is rendered.
    truth = {
        "version": CORPUS_VERSION,
        "family_id": spec.family_id,
        "regime": spec.regime,
        "variant": VARIANTS[spec.variant],
        "split": spec.split,
        "license": CORPUS_LICENSE,
        "text": [
            {"id": mark.key, "role": mark.role, "raw_text": mark.text, "drawing_id": sheet.drawing,
             "sheet_label": sheet.label, "page_index": 0,
             "pdf_bbox": [mark.x, mark.y - 2.5, mark.x + stringWidth(mark.text, font, mark.size), mark.y + mark.size]}
            for sheet, mark in mark_index
        ],
        "continuations": links,
        "local_links": [link for sheet in sheets for link in sheet.local_links],
        "sheet_geometry": [
            {"drawing_id": sheet.drawing, "sheet_label": sheet.label, "revision": sheet.revision,
             "rotation": sheet.rotation, "width": PAGE_SIZE[0], "height": PAGE_SIZE[1],
             "authored_lines": [{"a": line.a, "b": line.b, "medium": line.medium} for line in sheet.lines]}
            for sheet in sheets
        ],
    }
    inputs = []
    pdfs = {}
    for sheet in sheets:
        pdf = _render_sheet(sheet, font)
        digest = sha256(pdf).hexdigest()
        pdfs[digest] = pdf
        inputs.append({"drawing_id": sheet.drawing, "sheet_label": sheet.label, "revision": sheet.revision,
                       "source_sha256": digest, "source_label": f"{sheet.drawing}-{sheet.revision}.pdf",
                       "page_index": 0, "revision_sequence": sheet.sequence})
    return Fixture({"schema_version": "1.0.0", "case_id": spec.case_id,
                    "project": f"FIXTURE-{spec.seed:016X}", "issue_id": "H0" if prior else "H1",
                    "synthetic": True, "sheets": inputs}, pdfs, truth)


def render_case(spec: CaseSpec) -> Fixture:
    """Render original vector sheets and return an unsent, separately stored answer key."""
    fixture = _fixture(spec, prior=False)
    if spec.regime in {"revision-change", "renamed-moved"}:
        return replace(fixture, prior=_fixture(spec, prior=True))
    return fixture
