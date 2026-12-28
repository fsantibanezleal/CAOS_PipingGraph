# PipingGraph software design

This engine hosts the revision-scoped evidence and inference contracts for an engineering drawing review workflow. It consumes public or synthetic PDF bytes through a caller. It owns no provider, storage service, filesystem source locator, or graphical interface.

## Contracts and acceptance

| Contract | Version and authority | Provider | Consumer | Validation |
| --- | --- | --- | --- | --- |
| Drawing manifest | 1.0.0, `src/pipinggraph/schemas/drawing-manifest.schema.json` | User-issued manifest or independent synthetic authoring | `extract_pdf` and `extract_documents` | `tests/core/test_contracts.py` exercises a mixed issue, conflicting active rows, absent bytes and digest disagreement |
| Evidence graph | 1.0.0, `src/pipinggraph/schemas/evidence-graph.schema.json` | Extraction, matching | Review, bounded queries, revision comparison, JSON and GraphML | `tests/core/test_contracts.py` plus source replay in `tests/core/test_extraction.py` and the end-to-end test |
| Review log | 1.0.0, `src/pipinggraph/schemas/review-log.schema.json` | `apply_review` | Query and DEXPI admission | `tests/core/test_review_exports.py` validates replay, prior state and source/session verification |
| Exchange receipt | 1.0.0, `src/pipinggraph/schemas/exchange-receipt.schema.json` | `export_dexpi` | Workbench and future independent consumer | `tests/core/test_review_exports.py` checks candidate, refusal, sidecar and digest coherence |

The JSON schemas are part of the wheel. The contract source names are stable and `contract_schema(name)` returns a plain schema dictionary. Consumer type bindings are generated from those artifacts. The graph embeds normalized copies of manifest and log contracts so one package supports a completely offline load. The primary Python validator checks embedded shapes, ID uniqueness, scope, relation references, finite values, source geometry and aggregate limits. It reports typed `ContractError` errors and never resolves network URLs.

## Issue and evidence identity

The selected key is `(project, drawing_id, sheet_label)`. It maps to one explicit revision label, immutable source digest, and 0-based PDF page. PDF source labels are display fields. A source byte stream may contain multiple selected drawings or sheets. A digest-to-bytes map determines which files are parsed. A mismatch with any selected entry is an input error. Revision sequence, when present, belongs to the drawing. Without an explicit sequence the comparison order is unknown.

A sheet preserves media and crop boundaries in lower-left PDF points, a rotation of 0, 90, 180 or 270 degrees, and six affine coefficients following `x' = ax + cy + e, y' = bx + dy + f`. Observation records include source/page identity, extraction version, original PDF bbox, view bbox, and line points when available. The view frame has its origin at the crop's upper left. A geometry candidate associates actual observation IDs. Nearby text and a crossing are evidence available for review. An interior crossing alone cannot claim a junction.

Observation IDs, engineering item IDs, ports and relations occupy different namespaces. Unchanged reordered inputs retain canonical fingerprints. Changing the source, geometry, active issue, inferred topology or model digests changes the immutable review binding. JSON can assert an actor or source hash. A verified source status comes from local digest and evidence replay against supplied PDF bytes. A locally originated review uses an in-memory capability and does not authenticate the person's institutional identity. Imported log entries are retained for inspection and cannot become locally trusted by changing their origin field.

## Reconstruction and traversal

The candidate universe includes the pairs generated from different sheets in one issue. Known outbound and inbound endpoints of the same supported medium form the assignment problem. Explicitly wrong target drawings, printed sheet references or stated target revisions are excluded. A reciprocal reference is necessary for selective proposals. Missing references remain visible. Unknown direction, signals and multiway continuations carry their own reasons or unsupported status.

Each eligible endpoint has exactly one selected counterpart or its own no-link action. For integer micro-unit utilities, solve maximum-weight partial matching over edge weight `s(e) − u(a) − u(b)` and add the constant sum of all no-link utilities. The empty matching is feasible. Objective ties are deterministic for display and retain their ambiguity. For each optimum edge calculate the best feasible solution without the edge. It is forced only if `U* − U(-e) > epsilon`. An exact epsilon boundary abstains. One bounded rival witness records the differences; the admission decision covers the declared candidate support and model versions. Resource ceilings produce undecided results.

Canonical pair facts are memoized in a process-local LRU bounded to 32,768 entries. Its key contains every endpoint and sheet field used by candidate identity, eligibility, evidence, and similarity; it cannot reuse a pair after same-ID semantic input changes. Cached records are copied before being returned so callers may safely mutate solver dispositions. The cache avoids repeating pure canonical pair derivation across validated reconstructions while the complete bundle and candidate checks still run on each call. `tests/core/test_matching.py` checks cache eviction, mutation isolation, and same-ID tampering. The cache is an implementation optimization only; it changes no serialized contract or inference rule.

The view records graph inference separately from review. A traversal uses stable item IDs and a medium and direction filter, lists supported relation IDs and reports frontier edges where evidence or review blocks traversal. A revision comparison uses same project/drawing/sheet and retains competing correspondences when tag identity is insufficient.

## Exchange and limits

JSON and GraphML store every evidence, candidate, status, and review record. The latter uses directed multigraph keys and JSON data. A native DEXPI 2.0.1 profile uses official schema and classes and an independently authored supported semantic projection. Source validation, current local review, projection coverage, official XSD, model semantics and independent-consumer evidence are separate gates. The serializer evaluates a bounded and closed supported profile, writes a digest-bound sidecar, and reports every omitted field. Potentially unsafe XML is parsed offline with DTDs, entities and external resources disabled. An independent consumer's receipt is checked against the exact candidate and typed topology.

Limits are 15 MiB or 16 pages per source, 2,000 tokens and 2,000 segments per selected sheet, 128 off-sheet endpoints and 10,000 graph elements. Empty vector evidence uses an explicit unsupported state. Source engineering truth, accuracy on unmeasured drawing families, and software interoperability remain separate from local structural evidence.
