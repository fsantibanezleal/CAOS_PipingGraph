from hashlib import sha256
from io import BytesIO

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas


def drawing(
    *,
    tags=("TK-101",),
    annotations=(),
    lines=(),
    rotation=0,
    crop=None,
    raster=False,
):
    stream = BytesIO()
    # ReportLab exchanges the MediaBox dimensions for quarter-turn pages.
    size = (400, 520) if rotation in (90, 270) else (520, 400)
    canvas = Canvas(stream, pagesize=size, invariant=True)
    if crop:
        canvas.setCropBox(crop)
    if rotation:
        canvas.setPageRotation(rotation)
    if raster:
        from PIL import Image

        canvas.drawImage(ImageReader(Image.new("RGB", (80, 60), "white")), 10, 10, 450, 350)
    canvas.setFont("Helvetica", 10)
    for index, tag in enumerate(tags):
        canvas.drawString(45, 300 - index * 30, tag)
    for index, line in enumerate(annotations):
        canvas.drawString(220, 300 - index * 18, line)
    for x0, y0, x1, y1, dashed in lines:
        canvas.setDash(4, 2) if dashed else canvas.setDash()
        canvas.line(x0, y0, x1, y1)
    canvas.showPage()
    canvas.save()
    return stream.getvalue()


def source_case(*rows, issue="issue-1", project="demo"):
    sources = {}
    sheets = []
    for drawing_id, sheet_label, revision, data in rows:
        digest = sha256(data).hexdigest()
        sources[digest] = data
        sheets.append({
            "drawing_id": drawing_id,
            "sheet_label": sheet_label,
            "revision": revision,
            "source_sha256": digest,
            "source_label": f"{drawing_id}-{sheet_label}.pdf",
            "page_index": 0,
        })
    return sources, {
        "schema_version": "1.0.0",
        "case_id": "test-drawing",
        "project": project,
        "issue_id": issue,
        "synthetic": True,
        "sheets": sheets,
    }


def two_sheets(count=1, *, target="DWG-B/S1", revision="A"):
    first = drawing(annotations=[f"CONT OUT PROCESS {target} L-001"] * count)
    second = drawing(
        tags=("P-102",),
        annotations=["CONT IN PROCESS DWG-A/S1 L-001"] * count,
    )
    return source_case(("DWG-A", "S1", revision, first), ("DWG-B", "S1", "B", second))
