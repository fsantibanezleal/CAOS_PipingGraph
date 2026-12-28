"""Append-only claim review with local capability and immutable evidence binding."""

from __future__ import annotations

from datetime import datetime, timezone
from threading import RLock

from .schema import (
    ContractError, EVIDENCE_GRAPH_FLOOR_VERSION, UTILITY_FLOOR_REASON,
    content_hash, fingerprint, stable_id, validate_bundle, validate_contract,
)

DEXPI_PROFILE = "dexpi-2.0.1-process"


class ReviewSession:
    """Local evidence-review capability. Persisted actor fields are assertions."""

    def __init__(self):
        self._latest: dict[tuple[str, str, str], tuple[str, str]] = {}
        self._history: dict[tuple[str, str], list[tuple[str, str]]] = {}
        self._lock = RLock()

    def _scope(self, entry):
        return (entry["graph_sha256"], entry["profile"], entry["claim_id"])

    def _trust(self, entry):
        with self._lock:
            item = self._latest.get(self._scope(entry))
            return entry["origin"] == "session" and item == (entry["id"], content_hash(entry))

    def _matches_history(self, graph, profile, entries):
        observed = [
            (item["id"], content_hash(item)) for item in entries
            if (item["graph_sha256"], item["profile"], item["origin"]) == (graph, profile, "session")
        ]
        with self._lock:
            return observed == self._history.get((graph, profile), [])

    def _bind(self, entry, predecessor, prior_log):
        with self._lock:
            scope = self._scope(entry)
            if not self._matches_history(scope[0], scope[1], prior_log):
                raise ContractError("review-conflict", "Local review history cannot be truncated or forked")
            known = self._latest.get(scope)
            if known is not None:
                old = (predecessor["id"], content_hash(predecessor)) if predecessor else None
                if old != known:
                    raise ContractError("review-conflict", "Review log differs from the latest local decision")
            signed = (entry["id"], content_hash(entry))
            self._latest[scope] = signed
            self._history.setdefault(scope[:2], []).append(signed)


def _claims(bundle):
    return {
        row["id"]: row for key in ("nodes", "connectors", "edges", "candidates") for row in bundle[key]
    }


def review_context(bundle: dict, *, session: ReviewSession | None = None, profile: str = DEXPI_PROFILE):
    claims = _claims(bundle)
    entries = bundle["review"]["entries"]
    latest = {row["claim_id"]: row for row in entries if row["profile"] == profile}
    graph = fingerprint(bundle)
    local = session if isinstance(session, ReviewSession) and session._matches_history(graph, profile, entries) else None
    return bundle["issue_sha256"], graph, claims, latest, local


def _review_state(context, claim_id: str) -> str:
    issue, graph, claims, latest, session = context
    decision = latest.get(claim_id)
    if decision is None:
        return "unreviewed"
    claim = claims.get(claim_id)
    if claim is None or decision["graph_sha256"] != graph or decision["issue_sha256"] != issue or (
        decision["claim_sha256"] != content_hash(claim)
    ):
        return "stale"
    if session is None or not session._trust(decision):
        return "imported"
    return decision["decision"]


def review_status(
    bundle: dict, claim_id: str, *, session: ReviewSession | None = None, profile: str = DEXPI_PROFILE,
) -> str:
    """Return unreviewed, stale, imported, accepted or rejected for a claim."""
    return _review_state(review_context(validate_bundle(bundle), session=session, profile=profile), claim_id)


def review_states(
    bundle: dict, *, session: ReviewSession | None = None, profile: str = DEXPI_PROFILE,
) -> dict[str, str]:
    """Return the effective review state of each current claim."""
    context = review_context(validate_bundle(bundle), session=session, profile=profile)
    return {claim_id: _review_state(context, claim_id) for claim_id in context[2]}


def _ports_for_claim(claim, candidates, ports, node_to_port, sheets) -> set[str]:
    from .matching import _pair

    if "out_id" in claim:
        candidate = claim
    elif claim.get("scope") == "continuation":
        a, b = node_to_port[claim["source"]], node_to_port[claim["target"]]
        candidate = candidates.get((a, b))
        if candidate is None:
            raise ContractError("review-pair", "Continuation has no explicit two-ended candidate")
    else:
        return set()
    a, b = candidate["out_id"], candidate["in_id"]
    original = _pair(ports[a], ports[b], sheets)
    if not original["qualifies"] or original["id"] != candidate["id"] or not candidate["qualifies"]:
        raise ContractError("review-pair", "Contradictory or unproved destination cannot be accepted")
    return {a, b}


def _acceptance_check(graph, context, claim):
    if graph["schema_version"] == EVIDENCE_GRAPH_FLOOR_VERSION and UTILITY_FLOOR_REASON in claim.get("reasons", ()):
        raise ContractError("review-pair", "A candidate below the utility floor cannot be accepted")
    if "scope" in claim and (claim["direction"] != "forward" or claim["status"] == "rejected"):
        raise ContractError("review-claim", "Unresolved direction or a rejected association cannot be accepted")
    ports = {row["id"]: row for row in graph["connectors"]}
    node_to_port = {port["node_id"]: port["id"] for port in ports.values()}
    sheets = {row["id"]: row for row in graph["sheets"]}
    candidates = {(row["out_id"], row["in_id"]): row for row in graph["candidates"]}
    to_reserve = _ports_for_claim(claim, candidates, ports, node_to_port, sheets)
    if not to_reserve:
        return
    claims = context[2]
    for claim_id in context[3]:
        if claim_id == claim["id"] or claim_id not in claims or _review_state(context, claim_id) != "accepted":
            continue
        if to_reserve & _ports_for_claim(claims[claim_id], candidates, ports, node_to_port, sheets):
            raise ContractError("review-reused-endpoint", "Reject or supersede the prior continuation before reusing its endpoint")


def _timestamp(value: str | None) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat()
    if not isinstance(value, str):
        raise ContractError("review-time", "Review timestamp must be an RFC 3339 string")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ContractError("review-time", "Review timestamp must be an RFC 3339 string") from exc
    if dt.tzinfo is None:
        raise ContractError("review-time", "Review timestamp must declare its time zone")
    return dt.astimezone(timezone.utc).isoformat()


def apply_review(
    bundle: dict, *, claim_id: str, decision: str, actor: str, reason: str, timestamp: str | None = None,
    source_pdfs: dict[str, bytes] | None = None, session: ReviewSession | None = None, profile: str = DEXPI_PROFILE,
) -> dict:
    """Record an additive decision. Locally trusted review requires source replay and a live capability."""
    if decision not in ("accepted", "rejected"):
        raise ContractError("review-decision", "Expected accepted or rejected")
    if not isinstance(actor, str) or not actor.strip() or not isinstance(reason, str) or not reason.strip():
        raise ContractError("review-actor", "A review decision requires a nonempty actor and reason")
    if session is not None and not isinstance(session, ReviewSession):
        raise ContractError("review-session", "Expected a local ReviewSession capability")
    graph = validate_bundle(bundle, source_pdfs=source_pdfs)
    trusted = session is not None and graph["source_verification"]["status"] == "verified"
    context = review_context(graph, session=session if trusted else None, profile=profile)
    issue, graph_sha, claims, latest, _ = context
    claim = claims.get(claim_id)
    if claim is None:
        raise ContractError("review-claim", "Expected a current scoped claim ID")
    if decision == "accepted":
        _acceptance_check(graph, context, claim)
    current = _review_state(context, claim_id)
    prior = current if current in ("accepted", "rejected") else "unreviewed"
    time = _timestamp(timestamp)
    old = latest.get(claim_id)
    if old is not None and datetime.fromisoformat(time) < datetime.fromisoformat(old["timestamp"]):
        raise ContractError("review-time", "New review time precedes the last recorded decision")
    entry = {
        "claim_id": claim_id, "claim_sha256": content_hash(claim), "graph_sha256": graph_sha,
        "issue_sha256": issue, "profile": profile, "actor": actor.strip(), "reason": reason.strip(),
        "timestamp": time, "prior": prior, "decision": decision, "origin": "session" if trusted else "imported",
    }
    prefix = graph["review"]["entries"][-1]["id"] if graph["review"]["entries"] else None
    entry = {"id": stable_id("decision", entry, prefix), **entry}
    graph["review"]["entries"].append(entry)
    validate_contract("review-log", graph["review"])
    if trusted:
        session._bind(entry, old, graph["review"]["entries"][:-1])
    return graph


def import_review_log(bundle: dict, log: dict) -> dict:
    """Attach an externally supplied review history without inheriting local trust."""
    graph = validate_bundle(bundle)
    validate_contract("review-log", log)
    known = {row["id"] for row in graph["review"]["entries"]}
    for row in log["entries"]:
        if row["id"] in known:
            raise ContractError("review-conflict", "Imported log repeats an existing decision ID")
        known.add(row["id"])
        graph["review"]["entries"].append({**row, "origin": "imported"})
    return validate_bundle(graph)
