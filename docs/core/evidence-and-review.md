# Drawing evidence and review

PipingGraph builds a directed evidence graph for a selected drawing issue. It supports local inspection of relationships and candidate handover exchange. Results record what the configured extraction and review workflow could support from supplied drawings. They can inform document review. Operational isolation, plant status, setpoints and control logic require engineering processes beyond this graph.

## Choose a drawing issue

Use `drawing-manifest` version 1.0.0 to associate each printed sheet with one PDF source and revision. One issue can include several drawings at different revisions. The scope of each sheet includes project, drawing number and printed sheet label. Each such key selects one stable source digest, PDF page index and drawing revision. A conflicting key or source-page address raises a `ContractError`. Supply an optional integer `revision_sequence` when an authoritative project index gives the order. The order remains unknown if sequence is absent or inconsistent.

A source can contain several selected pages. The manifest verifies scope and selects which bytes to parse. Engineering classification, printed tags, relationships and remote continuation targets are recovered only from source content. Supply bytes by their SHA-256. A sourced graph can be verified against the same bytes and extraction version. A similar filename or identical revision label cannot establish source identity.

```python
from hashlib import sha256
from pathlib import Path

from pipinggraph.extraction import extract_documents
from pipinggraph.schema import fingerprint, validate_bundle

source = Path("authored-drawing.pdf").read_bytes()
sha = sha256(source).hexdigest()
manifest = {
    "schema_version": "1.0.0",
    "case_id": "handover-inspection",
    "project": "synthetic-workshop",
    "issue_id": "review-set-1",
    "synthetic": True,
    "sheets": [{
        "drawing_id": "DWG-101",
        "sheet_label": "S1",
        "revision": "B",
        "revision_sequence": 2,
        "source_sha256": sha,
        "source_label": "authored-drawing.pdf",
        "page_index": 0,
    }],
}
sources = {sha: source}
observed = extract_documents(sources, manifest)
verified = validate_bundle(observed, source_pdfs=sources)
graph_sha256 = fingerprint(verified)
```

Use the same extraction version to verify an earlier graph. Upgrading the parser changes observed-source provenance and can change glyph segmentation and coordinates. Reextract and review affected claims. A graph loaded without bytes remains source-unverified even if its original metadata declared verification. `validate_bundle` replays extraction and compares native evidence, scoped sheet frames, nodes, ports and local relations. This detects changed geometry and changed classification even when a caller copied an unchanged source digest.

## Interpret observations and geometry

The native parser reads PDF text glyphs and vector line, curve and rectangle primitives. Text is reconstructed into words or recognized structured label groups. The record preserves extracted glyph content and a separate normalized string. Normalization applies Unicode compatibility normalization and uppercase matching. Structured label grouping joins source words with spaces. Identical printed tags remain distinct occurrences.

The sheet frame describes original MediaBox and CropBox, rotation and display dimensions in PDF points. A viewport is crop-relative with its origin at the top left. The same primitive includes its original PDF-coordinate envelope and viewport-coordinate envelope. View points on vector primitives are anchored by the frame. Curves contain their native control points where available, so their envelope should be interpreted as a geometric support bound. PDF boxes are independent of rendered screen DPI.

```math
x_{view} = a x_{pdf} + c y_{pdf} + e,quad
y_{view} = b x_{pdf} + d y_{pdf} + f
```

This vector lane preserves source evidence. It has no raster OCR or general symbol-classification model. A sheet without supported vector evidence receives an unsupported status. A mixed vector and image sheet records its unread image layer. Primitives crossing or lying outside the selected visible crop are excluded from admitted coordinates and reported with counts. PDF annotations and image content do not confer engineering authority or supply hidden truth.

The limited native vocabulary can recognize printed groups such as `TANK TK-101`, `CENTRIFUGAL-PUMP P-101` and `GATE-VALVE V-101`. A single tag with a known prefix produces a less specific label-derived item. Longer site-style identifiers are preserved, including `FIT-070186`. The engine uses a project grammar. Different site legends or symbols may be outside that grammar.

An observed native line creates a relation candidate when its endpoints select nearby compatible labels. The default endpoint distance is 18 PDF points, with competing labels within two points retained as alternatives. Stroke dashing suggests a signal in this narrow profile. A two-sided arrowhead is the current evidence for direction. An ambiguous endpoint, missing arrow or competing arrows remains ambiguous. An interior line crossing by itself contributes no junction. A candidate is an inferred association even when every supporting stroke was directly observed.

## Read the sheet and evidence before reviewing

A local edge has a source and target item ID, relation kind, source evidence IDs and independent direction and inference fields. A continuation has distinct port, item and pair IDs. Its pair includes both sheets' evidence. To inspect a claim, resolve its evidence IDs to the observation table, then join each observation to its sheet and source. Use the sheet's coordinate frame to render the crop. Review tags by scoped item IDs because repeated physical occurrences can share the printed label.

An accepted action binds the exact graph, issue, selected profile and current claim digest. Reordering set-valued records does not invalidate the binding. Changing the evidence, inference settings, model digests, claim or active issue does. A log entry stores actor, reason, timestamp, prior decision and current decision. The app retains old history after a change and shows it as stale.

Store or pass a single live `ReviewSession` capability when an operator explicitly reviews source-backed claims. `apply_review` verifies the sources and records a local session event. The session rejects a forked or truncated local history and prevents multiple current accepted continuations sharing an endpoint. An operator can review fully qualified ambiguous pairs using their candidate IDs. An imported or source-unverified action is an assertion for audit. Returning after a process restart requires renewed local review before engineering export. The recorded actor names the user-entered reviewer and carries no institutional identity certification.

```python
from pipinggraph.review import ReviewSession, apply_review, review_status

session = ReviewSession()
reviewed = apply_review(
    reconstructed,
    claim_id=claim_id,
    decision="accepted",
    actor="Reviewing engineer",
    reason="The two printed continuation marks and selected revisions agree.",
    source_pdfs=sources,
    session=session,
)
assert review_status(reviewed, claim_id, session=session) == "accepted"
```

Use `matching.connectivity` to inspect a directed view of supported relationships from an exact scoped item ID. Its default view uses current local reviews. An optional proposal view allows supported machine proposals as a separate reading mode. The returned frontier identifies unresolved, stale, rejected or missing links. Use `matching.compare_revisions` on the same project and drawing to inspect unique-tag occurrences and possible rename or replacement pairs. A nearby change in location or identity offers a candidate correspondence. Source-frame differences and symmetric duplicate labels can leave alternatives unresolved.

## Resource bounds and validation

A source is capped at 15 MiB and 16 PDF pages. A selected sheet has at most 2,000 native text tokens and 2,000 vector primitives. The issue permits at most 128 off-sheet endpoints and 10,000 evidence, node, relation, port, candidate and finding records. Overflow raises a typed error. These bounds govern accepted input and observation counts. They are not a claim of general-purpose PDF parsing isolation.

Schemas are packaged with the library and can be copied for client generation using `contract_schema`. Native source replay and semantic checks are available through `validate_bundle`. The source-backed geometry, mixed revisions, duplicate tags, resource refusals and partition checks have running tests in `tests/core`. [pdfplumber project documentation](https://github.com/jsvine/pdfplumber), [W3C PROV Data Model](https://www.w3.org/TR/prov-dm/), [W3C Web Annotation selectors](https://www.w3.org/TR/annotation-model/#selectors)


A continuation candidate and its emitted relation retain separate journal IDs but share one canonical relation identity. In default connectivity and exchange projection a current accepted candidate can supply the identical emitted relation. A current rejection on either alias blocks that relation; conflicting current acceptance and rejection refuse the default native exchange. The validator requires every emitted continuation ID to be derived from its candidate ID, so imported renaming cannot bypass this rule. Explicit projection requests retain their exact review unit.
