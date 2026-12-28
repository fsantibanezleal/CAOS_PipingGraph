"""Offline validation and canonical identity for PipingGraph contracts."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
import json
from math import floor, isfinite

from jsonschema_rs import validator_for

VERSION = "1.0.0"
EVIDENCE_GRAPH_FLOOR_VERSION = "1.1.0"
UTILITY_FLOOR_REASON = "utility-floor"
UTILITY_SCALE = 1_000_000
PDF_BYTES = 15 * 1024**2
PDF_PAGES = 16
TEXT_LIMIT = 2000
SEGMENT_LIMIT = 2000
CONNECTOR_LIMIT = 128
GRAPH_LIMIT = 10_000

SCHEMAS = frozenset(("drawing-manifest", "evidence-graph", "review-log", "exchange-receipt"))
_SCHEMA_RESOURCES = {(name, VERSION): f"{name}.schema.json" for name in SCHEMAS}
_SCHEMA_RESOURCES["evidence-graph", EVIDENCE_GRAPH_FLOOR_VERSION] = "evidence-graph-1.1.0.schema.json"
_COLLECTIONS = frozenset(
    ("documents", "sheets", "evidence", "nodes", "edges", "connectors", "candidates", "findings",
     "models", "components", "witnesses", "unmatched", "matched_ids", "endpoint_ids",
     "candidate_ids", "unmatched_ids", "selected_ids", "evidence_ids", "claim_ids", "reasons", "unmatched_utilities")
)
_ELEMENT_COLLECTIONS = ("evidence", "nodes", "edges", "connectors", "candidates", "findings")


class ContractError(ValueError):
    """The input violated an explicit versioned contract or resource bound."""

    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(detail)


def json_bytes(value) -> bytes:
    try:
        return json.dumps(
            value, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise ContractError("invalid-json", "Expected finite, UTF-8 JSON data") from exc


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _canonical(value, key=""):
    if isinstance(value, list):
        rows = [_canonical(item) for item in value]
        return sorted(rows, key=json_bytes) if key in _COLLECTIONS else rows
    if isinstance(value, dict):
        return {name: _canonical(item, name) for name, item in value.items()}
    return value


def content_hash(value) -> str:
    return digest(json_bytes(_canonical(value)))


def _ascii_escape_expansion(value) -> int:
    if isinstance(value, str):
        expansion = 0
        for character in value:
            codepoint = ord(character)
            if codepoint == 0x7F:
                expansion += 5
            elif codepoint > 0x7F:
                expansion += 4 if codepoint <= 0x7FF else 3 if codepoint <= 0xFFFF else 8
        return expansion
    if isinstance(value, dict):
        return sum(_ascii_escape_expansion(key) + _ascii_escape_expansion(item) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return sum(_ascii_escape_expansion(item) for item in value)
    return 0


def content_hash_and_size(value) -> tuple[str, int]:
    """Return the canonical hash and equivalent ensure-ASCII JSON character count."""
    canonical = _canonical(value)
    encoded = json_bytes(canonical)
    return digest(encoded), len(encoded) + _ascii_escape_expansion(canonical)


def stable_id(prefix: str, *parts) -> str:
    return f"{prefix}-{content_hash(parts)[:32]}"


@lru_cache(maxsize=len(_SCHEMA_RESOURCES))
def _schema(name: str, version: str):
    filename = _SCHEMA_RESOURCES.get((name, version))
    if filename is None:
        raise ContractError("unknown-schema", f"Unknown contract {name!r} version {version!r}")
    resource = files("pipinggraph").joinpath("schemas", filename)
    return json.loads(resource.read_text(encoding="utf-8"))


def contract_schema(name: str, *, version: str = VERSION) -> dict:
    """Return an independent copy of the bundled JSON Schema for this version."""
    if not isinstance(version, str):
        raise ContractError("unknown-schema", "Contract version must be a string")
    return deepcopy(_schema(name, version))


@lru_cache(maxsize=len(_SCHEMA_RESOURCES))
def _validator(name: str, version: str):
    return validator_for(_schema(name, version), validate_formats=True, offline=True)


def validate_contract(name: str, record) -> None:
    json_bytes(record)
    _validate_schema(name, record)


def _validate_schema(name: str, record) -> None:
    """Validate structure after the caller has established finite UTF-8 JSON."""
    version = VERSION
    if name == "evidence-graph" and isinstance(record, dict):
        version = record.get("schema_version", VERSION)
        if version not in (VERSION, EVIDENCE_GRAPH_FLOOR_VERSION):
            raise ContractError("schema", "Unsupported evidence-graph schema_version")
    error = next(_validator(name, version).iter_errors(record), None)
    if error is not None:
        location = ".".join(str(part) for part in error.instance_path) or "<root>"
        raise ContractError("schema", f"{name} at {location}: {str(error)[:320]}")


def identity(value: str) -> str:
    return value.strip().casefold()


def sheet_key(sheet: dict) -> tuple[str, str]:
    return identity(sheet["drawing_id"]), identity(sheet["sheet_label"])


def sheet_id(project: str, sheet: dict) -> str:
    return stable_id(
        "sheet", identity(project), sheet_key(sheet), sheet["revision"],
        sheet["source_sha256"], sheet["page_index"],
    )


def validate_manifest(manifest: dict) -> dict:
    validate_contract("drawing-manifest", manifest)
    active = set()
    addresses = set()
    labels = {}
    for row in manifest["sheets"]:
        key = sheet_key(row)
        address = (row["source_sha256"], row["page_index"])
        if key in active:
            raise ContractError("issue-conflict", f"Duplicate selected drawing and sheet: {key}")
        if address in addresses:
            raise ContractError("source-address", "A source PDF page has conflicting sheet assignments")
        active.add(key)
        addresses.add(address)
        old = labels.setdefault(row["source_sha256"], row["source_label"])
        if old != row["source_label"]:
            raise ContractError("source-label", "One PDF digest must have one source label in the issue")
        if not all(identity(row[field]) for field in ("drawing_id", "sheet_label", "revision", "source_label")):
            raise ContractError("issue-identity", "Drawing, printed sheet, revision and label must be explicit")
    if not all(identity(manifest[field]) for field in ("project", "issue_id", "case_id")):
        raise ContractError("issue-identity", "Project, issue and case must be explicit")
    return deepcopy(manifest)


def affine_frame(box, rotation: int) -> tuple[list[float], float, float]:
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    frames = {
        0: ([1, 0, 0, -1, -x0, y1], width, height),
        90: ([0, 1, 1, 0, -y0, -x0], height, width),
        180: ([-1, 0, 0, 1, x1, -y0], width, height),
        270: ([0, -1, -1, 0, y1, x1], height, width),
    }
    return frames[rotation]


def transform(point, matrix) -> list[float]:
    x, y = point
    a, b, c, d, e, f = matrix
    return [a * x + c * y + e, b * x + d * y + f]


def inverse_affine(matrix) -> list[float]:
    a, b, c, d, e, f = matrix
    det = a * d - c * b
    return [d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det]


def box_of(points) -> list[float]:
    xs, ys = zip(*points, strict=True)
    return [min(xs), min(ys), max(xs), max(ys)]


def transform_box(box, matrix) -> list[float]:
    return box_of([transform((x, y), matrix) for x in (box[0], box[2]) for y in (box[1], box[3])])


def within(box, allowed, slack=1e-4) -> bool:
    a, b, c, d = box
    return (
        a <= c and b <= d
        and allowed[0] - slack <= a <= c <= allowed[2] + slack
        and allowed[1] - slack <= b <= d <= allowed[3] + slack
    )


def _close(first, second) -> bool:
    return all(abs(a - b) < 1e-4 for a, b in zip(first, second, strict=True))


def index(rows, kind: str, field: str = "id") -> dict:
    by_id = {row[field]: row for row in rows}
    if len(by_id) != len(rows):
        raise ContractError("duplicate-id", f"Duplicate {kind} {field}")
    return by_id


def _validate_issue(bundle: dict, sheets: dict) -> None:
    manifest = validate_manifest(bundle["manifest"])
    if bundle["case_id"] != manifest["case_id"] or bundle["synthetic"] != manifest["synthetic"]:
        raise ContractError("issue-identity", "Case or synthetic flag conflicts with the selected issue")
    if bundle["issue_sha256"] != content_hash(manifest):
        raise ContractError("issue-digest", "Issue digest disagrees with selected manifest")
    selected = {sheet_id(manifest["project"], item): item for item in manifest["sheets"]}
    documents = index(bundle["documents"], "document", "source_sha256")
    if set(selected) != set(sheets):
        raise ContractError("sheet-scope", "Sheets do not match the active issue selection")
    if set(documents) != {item["source_sha256"] for item in selected.values()}:
        raise ContractError("document-scope", "Sources do not match the active issue selection")
    for sheet_key_id, row in selected.items():
        actual = sheets[sheet_key_id]
        if any(actual.get(key) != value for key, value in row.items()) or (
            "revision_sequence" not in row and actual.get("revision_sequence") is not None
        ):
            raise ContractError("sheet-scope", "Sheet metadata disagrees with active issue selection")
        if documents[row["source_sha256"]]["source_label"] != row["source_label"]:
            raise ContractError("document-scope", "Document label disagrees with active issue selection")
        media, crop = actual["media_box"], actual["crop_box"]
        if not within(crop, media) or any(crop[i] >= crop[i + 2] for i in range(2)):
            raise ContractError("pdf-frame", "CropBox must be an ordered non-empty region within MediaBox")
        affine, width, height = affine_frame(crop, actual["rotation"])
        if not _close(affine, actual["pdf_to_view"]) or not _close((width, height), (actual["width"], actual["height"])):
            raise ContractError("pdf-frame", "Sheet dimensions or transform disagree with CropBox and rotation")


def _validate_evidence(evidence: dict, sheets: dict) -> None:
    counts: dict[tuple[str, str], int] = {}
    for item in evidence.values():
        sheet = sheets.get(item["sheet_id"])
        if sheet is None or any(
            sheet[field] != item[field] for field in ("source_sha256", "revision", "page_index")
        ):
            raise ContractError("evidence-scope", "Evidence does not belong to the exact active sheet source")
        if sheet["status"] == "unsupported":
            raise ContractError("evidence-scope", "Unsupported sheet may not claim vector evidence")
        pdf_box = item["pdf_bbox"]
        view_box = item["bbox"]
        allowed = (0, 0, sheet["width"], sheet["height"])
        if not within(pdf_box, sheet["crop_box"]) or not within(view_box, allowed):
            raise ContractError("evidence-bounds", "Evidence lies outside the selected sheet")
        if not _close(view_box, transform_box(pdf_box, sheet["pdf_to_view"])):
            raise ContractError("evidence-frame", "Evidence PDF and view bounds disagree")
        text = item["primitive"] == "text"
        if text:
            valid = item["raw_text"] is not None and item["normalized_text"] is not None and item["points"] is None
        else:
            valid = (
                item["raw_text"] is None and item["normalized_text"] is None and item["points"] is not None
                and _close(box_of(item["points"]), view_box)
            )
        if not valid:
            raise ContractError("evidence-geometry", "Evidence content disagrees with primitive type")
        key = (item["sheet_id"], "text" if text else "geometry")
        counts[key] = counts.get(key, 0) + 1
        limit = TEXT_LIMIT if text else SEGMENT_LIMIT
        if counts[key] > limit:
            raise ContractError("primitive-limit", f"At most {limit} observations per primitive type on a sheet")


def evidence_scope(ids: list[str], evidence: dict) -> set[str]:
    if len(ids) != len(set(ids)) or any(key not in evidence for key in ids):
        raise ContractError("evidence-reference", "Claim has duplicate or missing evidence references")
    return {evidence[key]["sheet_id"] for key in ids}


def _validate_entities(nodes, connectors, edges, evidence, sheets) -> None:
    for item in nodes.values():
        sheet = sheets.get(item["sheet_id"])
        if sheet is None:
            raise ContractError("node-scope", "Node refers to an absent sheet")
        if evidence_scope(item["evidence_ids"], evidence) != {item["sheet_id"]}:
            raise ContractError("node-evidence", "Node evidence must be located on its source sheet")
        if not within(item["bbox"], (0, 0, sheet["width"], sheet["height"])):
            raise ContractError("node-frame", "Node lies outside its source sheet")
    connector_nodes = set()
    for port in connectors.values():
        node = nodes.get(port["node_id"])
        if node is None or node["kind"] != "connector" or node["sheet_id"] != port["sheet_id"]:
            raise ContractError("connector-reference", "Continuation does not have its declared node and sheet")
        if port["node_id"] in connector_nodes:
            raise ContractError("connector-reference", "Multiple continuations refer to one connector node")
        connector_nodes.add(port["node_id"])
        if evidence_scope(port["evidence_ids"], evidence) != {port["sheet_id"]}:
            raise ContractError("connector-evidence", "Connector evidence must be located on its source sheet")
    for edge in edges.values():
        a, b = nodes.get(edge["source"]), nodes.get(edge["target"])
        if a is None or b is None or a is b:
            raise ContractError("edge-reference", "Edge endpoints must be distinct existing nodes")
        supported = evidence_scope(edge["evidence_ids"], evidence)
        scope = {a["sheet_id"], b["sheet_id"]}
        if scope != supported:
            raise ContractError("edge-evidence", "Edge evidence must cover both endpoint sheets")
        if edge["scope"] == "local":
            if len(scope) != 1:
                raise ContractError("edge-scope", "A local edge must stay on one sheet")
        elif len(scope) != 2 or {a["id"], b["id"]} - connector_nodes:
            raise ContractError("edge-scope", "Continuation edges must join two connector nodes on different sheets")


def _validate_floor_disposition(row, require_reciprocity, minimum):
    eligible = row["eligible"] and (not require_reciprocity or row["qualifies"])
    excluded = eligible and row["utility_micro"] < minimum
    if excluded != (UTILITY_FLOOR_REASON in row["reasons"]):
        raise ContractError("candidate-floor", "Candidate disposition disagrees with the recorded utility floor")
    if excluded and (
        row["status"] != "rejected" or row["selected"] or row["component_id"] is not None
        or row["margin_micro"] is not None
    ):
        raise ContractError("candidate-floor", "A pair below the utility floor cannot belong to an assignment")
    if eligible and not excluded and row["component_id"] is None:
        raise ContractError("candidate-floor", "An admitted pair at or above the floor requires an assignment component")


def _validate_inference(bundle, candidates, connectors, evidence, edges, sheets, similarity_cache,
                        known_pairs=None, prepared_static=False) -> list[dict]:
    from .matching import RULE_VERSION, _pair

    candidate_pairs = set()
    canonical_pairs = []
    known_by_id = {} if known_pairs is None else {row["id"]: row for row in known_pairs}
    proposed = {}
    inference = bundle["inference"]
    minimum = None if inference is None else inference.get("minimum_utility_micro")
    if minimum is not None and type(minimum) is not int:
        raise ContractError("candidate-floor", "The utility floor must use canonical integer micro-units")
    require_reciprocity = (
        inference is not None and inference["method"] == "selective" and inference["rule_version"] == RULE_VERSION
    )
    for row in candidates.values():
        a = connectors.get(row["out_id"])
        b = connectors.get(row["in_id"])
        if a is None or b is None or a["sheet_id"] == b["sheet_id"]:
            raise ContractError("candidate-reference", "Candidate must join two separately scoped connectors")
        if not prepared_static:
            pair = frozenset((a["id"], b["id"]))
            if pair in candidate_pairs:
                raise ContractError("candidate-reference", "A connector pair appears more than once")
            candidate_pairs.add(pair)
            if evidence_scope(row["evidence_ids"], evidence) != {a["sheet_id"], b["sheet_id"]}:
                raise ContractError("candidate-evidence", "Candidate must cite evidence on both sheets")
            if set(row["evidence_ids"]) != set(a["evidence_ids"]) | set(b["evidence_ids"]):
                raise ContractError("candidate-evidence", "Candidate must cite the two endpoint evidence records")
            if row["qualifies"] and not row["eligible"]:
                raise ContractError("candidate-eligibility", "Ineligible candidate cannot qualify")
            expected = known_by_id.get(row["id"])
            if expected is None:
                expected = _pair(*sorted((a, b), key=lambda item: item["id"]), sheets, similarity_cache)
            canonical_pairs.append(expected)
            fields = ("id", "out_id", "in_id", "eligible", "qualifies", "features")
            if any(row[field] != expected[field] for field in fields):
                raise ContractError("candidate-eligibility", "Candidate does not agree with witnessed direction, medium or destination")
        if row["utility_micro"] is None or row["status"] == "candidate" or (row["selected"] and not row["eligible"]):
            raise ContractError("candidate-decision", "Stored candidate requires a score and final solver disposition")
        if minimum is not None:
            _validate_floor_disposition(row, require_reciprocity, minimum)
        elif UTILITY_FLOOR_REASON in row["reasons"]:
            raise ContractError("candidate-floor", "The utility-floor reason requires a 1.1.0 floor policy")
        if row["status"] == "proposed":
            if not row["eligible"] or not row["selected"]:
                raise ContractError("candidate-eligibility", "Proposed candidate must belong to the chosen matching")
            if inference is not None and inference["method"] == "selective":
                if (inference["rule_version"] == RULE_VERSION and not row["qualifies"]) or (
                    row["margin_micro"] is None or row["margin_micro"] <= inference["epsilon_micro"]
                ):
                    raise ContractError("candidate-certificate", "Selective proposal requires reciprocal evidence and a strict certified margin")
            proposed[(a["node_id"], b["node_id"])] = row
    inferred = {(row["source"], row["target"]): row for row in edges.values() if row["scope"] == "continuation"}
    if len(inferred) != sum(row["scope"] == "continuation" for row in edges.values()) or inferred.keys() != proposed.keys():
        raise ContractError("continuation-identity", "Continuation edges must correspond exactly to proposed candidates")
    for key, edge in inferred.items():
        if edge["id"] != stable_id("continuation", proposed[key]["id"]):
            raise ContractError("continuation-identity", "Emitted continuation must retain its canonical candidate identity")
        if edge["kind"] != "process" or edge["direction"] != "forward" or edge["status"] != "proposed" or (
            set(edge["evidence_ids"]) != set(proposed[key]["evidence_ids"])
        ):
            raise ContractError("continuation-evidence", "Continuation edge disagrees with the proposed candidate")
    if inference is None:
        if candidates:
            raise ContractError("inference", "Candidate decisions require an inference record")
        from .matching import _candidate_pairs

        return _candidate_pairs(bundle, similarity_cache)
    matched = inference["matched_ids"]
    if len(matched) != len(set(matched)) or set(matched) != {item["id"] for item in candidates.values() if item["selected"]}:
        raise ContractError("assignment-membership", "Selected candidates disagree with the chosen matching")
    used = [candidates[key][end] for key in matched for end in ("out_id", "in_id")]
    remaining = [row["connector_id"] for row in inference["unmatched"]]
    if len(set(used + remaining)) != len(used) + len(remaining) or set(used + remaining) != connectors.keys():
        raise ContractError("assignment-constraint", "Each continuation endpoint needs exactly one pair or no-link action")
    utilities = index(inference["unmatched_utilities"], "no-link utility", "connector_id")
    if utilities.keys() != connectors.keys() or any(
        row["utility_micro"] != utilities[row["connector_id"]]["utility_micro"] for row in inference["unmatched"]
    ):
        raise ContractError("assignment-utility", "No-link utilities must account for every continuation endpoint")
    objective = sum(candidates[key]["utility_micro"] for key in matched) + sum(
        utilities[key]["utility_micro"] for key in remaining
    )
    if objective != inference["objective_micro"] or (
        inference["optimum_micro"] != (None if inference["method"] == "greedy" else objective)
    ):
        raise ContractError("assignment-utility", "Recorded objective disagrees with selected pairs and unmatched utilities")
    components = index(inference["components"], "assignment component")
    index(inference["witnesses"], "assignment witness", "excluded_id")
    component_members = {key: set() for key in components}
    for row in candidates.values():
        key = row["component_id"]
        if key is None:
            if row["selected"]:
                raise ContractError("assignment-component", "Selected candidate requires its assignment component")
            continue
        if key not in components:
            raise ContractError("assignment-component", "Candidate refers to an absent component")
        component_members[key].add(row["id"])
    component_endpoints = set()
    for key, record in components.items():
        rows = component_members[key]
        endpoints = {candidates[item][side] for item in rows for side in ("out_id", "in_id")}
        if set(record["candidate_ids"]) != rows or set(record["endpoint_ids"]) != endpoints or endpoints & component_endpoints:
            raise ContractError("assignment-component", "Declared components must partition the assigned candidate problem")
        component_endpoints |= endpoints
    for alternative in inference["witnesses"]:
        rejected = alternative["excluded_id"]
        component = alternative["component_id"]
        selected_ids = alternative["selected_ids"]
        if rejected not in matched or component not in components or rejected in selected_ids or (
            rejected not in component_members[component] or set(selected_ids) - component_members[component]
        ):
            raise ContractError("assignment-witness", "Alternative does not name an excluded matching edge and valid choices")
        no_link = alternative["unmatched_ids"]
        used = [candidates[key][side] for key in selected_ids for side in ("out_id", "in_id")]
        outcomes = used + no_link
        if len(set(outcomes)) != len(outcomes) or set(outcomes) != set(components[component]["endpoint_ids"]):
            raise ContractError("assignment-witness", "Alternative must choose one match or no-link per component endpoint")
        value = sum(candidates[key]["utility_micro"] for key in selected_ids) + sum(
            utilities[key]["utility_micro"] for key in no_link
        )
        optimum = components[component]["optimum_micro"]
        if optimum is None or value != alternative["utility_micro"] or optimum - value != candidates[rejected]["margin_micro"]:
            raise ContractError("assignment-witness", "Alternative utilities must reproduce the claimed component margin")
    return sorted(canonical_pairs, key=lambda row: row["id"])


def base_signature(bundle: dict) -> str:
    """Fingerprint exactly the data the byte-level evidence producer controls."""
    base = {key: bundle[key] for key in ("documents", "sheets", "evidence", "nodes", "connectors")}
    base["edges"] = [edge for edge in bundle["edges"] if edge["scope"] == "local"]
    return content_hash(base)


def _validated_bundle(bundle: dict, *, source_pdfs: dict[str, bytes] | None = None,
                      similarity_cache: dict | None = None, copy_result: bool = True,
                      shallow_result: bool = False, known_pairs: list[dict] | None = None,
                        generated_from_validated: bool = False, prepared_static: bool = False,
                      ) -> tuple[dict, list[dict]]:
    """Validate a graph and return its canonical pairs for trusted internal reuse."""
    if prepared_static and not generated_from_validated:
        raise ContractError("prepared-source", "Prepared pair validation requires a validated owned source")
    if isinstance(bundle, dict):
        if any(len(bundle.get(key, ())) > GRAPH_LIMIT for key in _ELEMENT_COLLECTIONS if isinstance(bundle.get(key), list)):
            raise ContractError("graph-limit", f"Evidence graph is limited to {GRAPH_LIMIT} elements")
        ports = bundle.get("connectors")
        if isinstance(ports, list) and len(ports) > CONNECTOR_LIMIT:
            raise ContractError("connector-limit", f"At most {CONNECTOR_LIMIT} continuation endpoints are admitted")
    if generated_from_validated:
        _validate_schema("evidence-graph", bundle)
    else:
        validate_contract("evidence-graph", bundle)
    if sum(len(bundle[key]) for key in _ELEMENT_COLLECTIONS) > GRAPH_LIMIT:
        raise ContractError("graph-limit", f"Evidence graph is limited to {GRAPH_LIMIT} elements")
    sheets = index(bundle["sheets"], "sheet")
    evidence = index(bundle["evidence"], "evidence")
    nodes = index(bundle["nodes"], "node")
    connectors = index(bundle["connectors"], "connector")
    edges = index(bundle["edges"], "edge")
    candidates = index(bundle["candidates"], "candidate")
    claim_ids = list(nodes) + list(connectors) + list(edges) + list(candidates)
    if len(set(claim_ids)) != len(claim_ids):
        raise ContractError("duplicate-claim-id", "Claim identifiers must be unique across entity types")
    index(bundle["review"]["entries"], "review decision")
    _validate_issue(bundle, sheets)
    _validate_evidence(evidence, sheets)
    _validate_entities(nodes, connectors, edges, evidence, sheets)
    canonical_pairs = _validate_inference(bundle, candidates, connectors, evidence, edges, sheets,
                                          similarity_cache if similarity_cache is not None else {}, known_pairs,
                                          prepared_static)
    if shallow_result:
        result = dict(bundle)
    elif copy_result:
        result = deepcopy(bundle)
    else:
        result = bundle
    result["source_verification"] = {"status": "unverified", "verified_digests": []}
    if source_pdfs is not None:
        from .extraction import extract_documents

        replay = extract_documents(source_pdfs, bundle["manifest"])
        if base_signature(replay) != base_signature(bundle):
            raise ContractError("source-evidence", "Evidence, claims or sheet frames do not match a replay of the PDF bytes")
        result["source_verification"] = replay["source_verification"]
    return result, canonical_pairs


def validate_bundle(bundle: dict, *, source_pdfs: dict[str, bytes] | None = None) -> dict:
    """Load strict graph JSON and recompute source trust from supplied PDF bytes."""
    result, _ = _validated_bundle(bundle, source_pdfs=source_pdfs)
    return result


def fingerprint(bundle: dict) -> str:
    """Hash immutable issue, evidence and inference, excluding runtime trust and review log."""
    return content_hash({key: value for key, value in bundle.items() if key not in ("review", "source_verification")})


def micro_utility(value: float) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or abs(value) > 1000 or not isfinite(value):
        raise ContractError("utility", "Utilities must be finite numbers in [-1000, 1000]")
    return floor(value * UTILITY_SCALE + 0.5)
