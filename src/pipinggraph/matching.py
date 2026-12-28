"""Revision-scoped continuation proposals, exact partial assignment and graph queries."""

from __future__ import annotations

from collections import OrderedDict, defaultdict, deque
from difflib import SequenceMatcher
from itertools import combinations
from math import hypot
from threading import RLock

from .schema import (
    ContractError, EVIDENCE_GRAPH_FLOOR_VERSION, UTILITY_FLOOR_REASON, VERSION, _validated_bundle,
    digest, identity, json_bytes, micro_utility, stable_id, validate_bundle,
)

RULE_VERSION = "reciprocal-process-v1"
RESEARCH_RULE_VERSION = "nonreciprocal-process-research-v1"
SOLVER_VERSION = "rectangular-hungarian-int-v1"
_FORBIDDEN = 10**12
_CERTIFICATE_OPERATIONS = 32_000_000
_CERTIFICATE_SOLVES = 256
_PAIR_CACHE_MAXSIZE = 32_768
_PAIR_CACHE = OrderedDict()
_PAIR_CACHE_LOCK = RLock()


def _reference(target, sheet) -> int:
    if target is None:
        return 0
    if any(identity(target[key]) != identity(sheet[key]) for key in ("drawing_id", "sheet_label")):
        return -1
    if target["revision"] is not None and identity(target["revision"]) != identity(sheet["revision"]):
        return -1
    return 1


def _orient(first, second):
    if first["direction"] == "in" or (first["direction"] == "unknown" and second["direction"] == "out"):
        return second, first
    return first, second


def _pair_identity(out_id, in_id):
    parts = (out_id, in_id)
    if all(value.isascii() and all(char.isalnum() or char in "-_" for char in value) for value in parts):
        payload = b'["' + out_id.encode("ascii") + b'","' + in_id.encode("ascii") + b'"]'
        return f"pair-{digest(payload)[:32]}"
    return stable_id("pair", *parts)


def _pair_inputs(port, sheet):
    target = port["target"]
    return (
        port["id"], port["direction"],
        None if target is None else (target["drawing_id"], target["sheet_label"], target["revision"]),
        port["medium"], port["continuation"], port["line_id"], port["label"],
        tuple(port["evidence_ids"]), port["sheet_id"],
        sheet["drawing_id"], sheet["sheet_label"], sheet["revision"], sheet["source_sha256"],
    )


def _clone_pair(row):
    return {**row, "features": row["features"].copy(), "evidence_ids": list(row["evidence_ids"]),
            "reasons": list(row["reasons"])}


def _pair(first, second, sheets, similarity_cache=None):
    outward, inward = _orient(first, second)
    key = (_pair_inputs(outward, sheets[outward["sheet_id"]]),
           _pair_inputs(inward, sheets[inward["sheet_id"]]))
    with _PAIR_CACHE_LOCK:
        cached = _PAIR_CACHE.get(key)
        if cached is not None:
            _PAIR_CACHE.move_to_end(key)
            return _clone_pair(cached)
    computed = _compute_pair(outward, inward, sheets, similarity_cache)
    with _PAIR_CACHE_LOCK:
        cached = _PAIR_CACHE.get(key)
        if cached is None:
            _PAIR_CACHE[key] = _clone_pair(computed)
            while len(_PAIR_CACHE) > _PAIR_CACHE_MAXSIZE:
                _PAIR_CACHE.popitem(last=False)
        else:
            _PAIR_CACHE.move_to_end(key)
            computed = _clone_pair(cached)
    return computed


def _compute_pair(first, second, sheets, similarity_cache=None):
    outward, inward = _orient(first, second)
    outer_sheet = sheets[outward["sheet_id"]]
    inner_sheet = sheets[inward["sheet_id"]]
    refs = (_reference(outward["target"], inner_sheet), _reference(inward["target"], outer_sheet))
    reciprocal = refs.count(1)
    medium = outward["medium"], inward["medium"]
    direction = outward["direction"], inward["direction"]
    hard, unknown = [], []
    if -1 in refs:
        hard.append("target-conflict")
    if "unknown" in direction:
        unknown.append("direction-unresolved")
    elif direction != ("out", "in"):
        hard.append("direction-conflict")
    if "unknown" in medium:
        unknown.append("medium-unresolved")
    elif medium[0] != medium[1]:
        hard.append("medium-conflict")
    elif medium[0] != "process":
        unknown.append("signal-continuation-outside-profile")
    if any(port["continuation"] != "one-to-one" for port in (outward, inward)):
        unknown.append("continuation-cardinality-unresolved")
    eligible = not hard and not unknown
    qualifies = eligible and reciprocal == 2
    reasons = hard + unknown
    if -1 not in refs and reciprocal < 2:
        reasons.append("reciprocal-reference-missing")
    line_a, line_b = outward["line_id"], inward["line_id"]
    token_a = identity(line_a or outward["label"])
    token_b = identity(line_b or inward["label"])
    # Ratcliff/Obershelp can depend on its argument order. Symmetric mean keeps
    # direction and source insertion order from changing this utility feature.
    key = tuple(sorted((token_a, token_b)))
    if similarity_cache is not None and key in similarity_cache:
        similarity = similarity_cache[key]
    else:
        similarity = sum(SequenceMatcher(None, a, b, autojunk=False).ratio()
                         for a, b in ((token_a, token_b), (token_b, token_a))) / 2
        if similarity_cache is not None:
            similarity_cache[key] = similarity
    return {
        "id": _pair_identity(outward["id"], inward["id"]),
        "out_id": outward["id"], "in_id": inward["id"], "eligible": eligible, "qualifies": qualifies,
        "status": "rejected" if hard else "unresolved" if unknown else "candidate",
        "utility_micro": None, "margin_micro": None, "selected": False,
        "features": {
            "reciprocal": reciprocal, "line_exact": int(bool(line_a and line_b and token_a == token_b)),
            "label_similarity": round(similarity, 9),
            "source_same": int(outer_sheet["source_sha256"] == inner_sheet["source_sha256"]),
            "same_medium": int(medium[0] == medium[1] != "unknown"),
            "direction_compatible": int(direction == ("out", "in")),
        },
        "evidence_ids": sorted(set(outward["evidence_ids"]) | set(inward["evidence_ids"])),
        "reasons": reasons, "component_id": None,
    }


def _candidate_pairs(bundle, similarity_cache=None):
    sheets = {row["id"]: row for row in bundle["sheets"]}
    ports = sorted(bundle["connectors"], key=lambda row: row["id"])
    pairs = [
        _pair(first, second, sheets, similarity_cache) for first, second in combinations(ports, 2)
        if first["sheet_id"] != second["sheet_id"]
    ]
    return sorted(pairs, key=lambda row: row["id"])


def _cross_sheet_pair_count(ports):
    per_sheet = defaultdict(int)
    for row in ports:
        per_sheet[row["sheet_id"]] += 1
    total = len(ports)
    same_sheet = sum(count * (count - 1) // 2 for count in per_sheet.values())
    return total * (total - 1) // 2 - same_sheet


def candidate_pairs(bundle: dict) -> list[dict]:
    """Return canonical potential pairs, including hard exclusions and missing evidence."""
    similarity_cache = {}
    result, pairs = _validated_bundle(bundle, similarity_cache=similarity_cache, shallow_result=True)
    if result["inference"] is None or len(pairs) == _cross_sheet_pair_count(result["connectors"]):
        return pairs
    return _candidate_pairs(result, similarity_cache)


def _default_utility(candidate):
    feat = candidate["features"]
    return 2.0 * feat["reciprocal"] + 2.0 * feat["line_exact"] + feat["label_similarity"]


def _components(candidates):
    by_endpoint = defaultdict(list)
    for row in candidates:
        for side in ("out_id", "in_id"):
            by_endpoint[row[side]].append(row)
    remaining = set(by_endpoint)
    while remaining:
        pending = [min(remaining)]
        endpoints = set()
        rows = {}
        while pending:
            endpoint = pending.pop()
            if endpoint in endpoints:
                continue
            endpoints.add(endpoint)
            remaining.remove(endpoint)
            for row in by_endpoint[endpoint]:
                rows[row["id"]] = row
                pending.extend((row["out_id"], row["in_id"]))
        yield sorted(endpoints), sorted(rows.values(), key=lambda row: row["id"])


def _hungarian(cost):
    # Primal-dual rectangular minimization with explicit zero-cost slack columns.
    length, width = len(cost), len(cost[0])
    row_potential = [0] * (length + 1)
    col_potential = [0] * (width + 1)
    owner = [0] * (width + 1)
    next_col = [0] * (width + 1)
    for row in range(1, length + 1):
        owner[0] = row
        column = 0
        minimum = [_FORBIDDEN * 4] * (width + 1)
        used = [False] * (width + 1)
        while True:
            used[column] = True
            index = owner[column]
            row_cost = cost[index - 1]
            delta = _FORBIDDEN * 4
            next_column = 0
            for j in range(1, width + 1):
                if used[j]:
                    continue
                reduced = row_cost[j - 1] - row_potential[index] - col_potential[j]
                if reduced < minimum[j]:
                    minimum[j] = reduced
                    next_col[j] = column
                if minimum[j] < delta:
                    delta = minimum[j]
                    next_column = j
            for j in range(width + 1):
                if used[j]:
                    row_potential[owner[j]] += delta
                    col_potential[j] -= delta
                else:
                    minimum[j] -= delta
            column = next_column
            if owner[column] == 0:
                break
        while column:
            previous = next_col[column]
            owner[column] = owner[previous]
            column = previous
    return [(index - 1, j - 1) for j, index in enumerate(owner[1:], start=1) if index]


def _gain(row, unmatched):
    return row["utility_micro"] - unmatched[row["out_id"]] - unmatched[row["in_id"]]


def _optimal(candidates, unmatched, excluded=None, required=None):
    if required is not None:
        taken = {required["out_id"], required["in_id"]}
        candidates = [row for row in candidates if row["out_id"] not in taken and row["in_id"] not in taken]
    outward = sorted({row["out_id"] for row in candidates})
    inward = sorted({row["in_id"] for row in candidates})
    if not outward:
        return ((_gain(required, unmatched), [required]) if required is not None else (0, []))
    cell = {(row["out_id"], row["in_id"]): row for row in candidates if row["id"] != excluded}
    cost = [
        [
            -_gain(cell[(out_id, in_id)], unmatched) if (out_id, in_id) in cell else _FORBIDDEN
            for in_id in inward
        ] + [0] * len(outward)
        for out_id in outward
    ]
    chosen = []
    for i, j in _hungarian(cost):
        if j < len(inward) and (row := cell.get((outward[i], inward[j]))) is not None and _gain(row, unmatched) > 0:
            chosen.append(row)
    if required is not None:
        chosen.append(required)
    return sum(_gain(row, unmatched) for row in chosen), sorted(chosen, key=lambda row: row["id"])


def _greedy(candidates, unmatched):
    used = set()
    chosen = []
    for row in sorted(candidates, key=lambda value: (-_gain(value, unmatched), value["id"])):
        pair = {row["out_id"], row["in_id"]}
        if _gain(row, unmatched) > 0 and not pair & used:
            used.update(pair)
            chosen.append(row)
    return sum(_gain(row, unmatched) for row in chosen), sorted(chosen, key=lambda row: row["id"])


def _chosen_endpoints(rows):
    return {row[side] for row in rows for side in ("out_id", "in_id")}


def _certify(rows, chosen, endpoints, component, best_gain, unmatched, eps):
    offset = sum(unmatched[endpoint] for endpoint in endpoints)
    chosen_ids = {row["id"] for row in chosen}
    outward = len({row["out_id"] for row in rows})
    work_per_solve = outward * outward * len(endpoints)
    solve_budget = min(_CERTIFICATE_SOLVES, _CERTIFICATE_OPERATIONS // max(1, work_per_solve))
    witnesses = []
    budget_exhausted = False
    in_order = chosen + [row for row in rows if row["id"] not in chosen_ids]
    for index, row in enumerate(in_order):
        if index >= solve_budget:
            row["status"] = "unresolved"
            row["reasons"].append("certificate-budget")
            budget_exhausted = True
            continue
        if row["id"] in chosen_ids:
            excluded_gain, alternative = _optimal(rows, unmatched, excluded=row["id"])
            margin = best_gain - excluded_gain
            row["margin_micro"] = margin
            if margin > eps:
                row["status"] = "proposed"
                continue
            row["status"] = "ambiguous"
            row["reasons"].append("competing-assignment-within-epsilon")
            witnesses.append({
                "excluded_id": row["id"], "component_id": component,
                "utility_micro": offset + excluded_gain,
                "selected_ids": [candidate["id"] for candidate in alternative],
                "unmatched_ids": sorted(set(endpoints) - _chosen_endpoints(alternative)),
            })
        else:
            included_gain, _ = _optimal(rows, unmatched, required=row)
            if best_gain - included_gain <= eps:
                row["status"] = "ambiguous"
                row["reasons"].append("possible-in-near-optimal-assignment")
            else:
                row["status"] = "rejected"
                row["reasons"].append("outside-epsilon")
    return witnesses, budget_exhausted


def _resolve_components(admitted, method, unmatched, eps):
    chosen_all = []
    witnesses = []
    components = []
    total_gain = 0
    for endpoints, rows in _components(admitted):
        component = stable_id("component", endpoints)
        for row in rows:
            row["component_id"] = component
        solve = _greedy if method == "greedy" else _optimal
        gain, chosen = solve(rows, unmatched)
        for row in chosen:
            row["selected"] = True
        if method == "selective":
            alternatives, exhausted = _certify(rows, chosen, endpoints, component, gain, unmatched, eps)
            witnesses.extend(alternatives)
        else:
            exhausted = method == "greedy"
            for row in rows:
                row["status"] = "proposed" if row["selected"] else "rejected"
                row["reasons"].append("comparator-choice" if row["selected"] else "comparator-not-selected")
        chosen_all.extend(chosen)
        total_gain += gain
        components.append({
            "id": component, "endpoint_ids": endpoints, "candidate_ids": [row["id"] for row in rows],
            "status": "undecided" if exhausted else "exact",
            "optimum_micro": None if method == "greedy" else gain + sum(unmatched[key] for key in endpoints),
        })
    return total_gain, chosen_all, witnesses, components


def continuation_edge(candidate, ports, method):
    return {
        "id": stable_id("continuation", candidate["id"]),
        "source": ports[candidate["out_id"]]["node_id"],
        "target": ports[candidate["in_id"]]["node_id"],
        "kind": "process", "scope": "continuation", "direction": "forward", "status": "proposed",
        "evidence_ids": list(candidate["evidence_ids"]), "method": method,
    }


def _utility_inputs(pairs, ports, scores, unmatched, prepared_defaults=None):
    if scores is None:
        scores = {}
    if not isinstance(scores, dict) or (scores and scores.keys() - {row["id"] for row in pairs}):
        raise ContractError("score-scope", "Utility override contains an unknown candidate")
    if isinstance(unmatched, dict):
        if unmatched.keys() - ports.keys():
            raise ContractError("score-scope", "No-link override contains an unknown continuation")
        penalties = {key: micro_utility(unmatched.get(key, 0.0)) for key in ports}
    else:
        penalty = micro_utility(unmatched)
        penalties = dict.fromkeys(ports, penalty)
    if prepared_defaults is not None and not scores:
        for row, utility in zip(pairs, prepared_defaults):
            row["utility_micro"] = utility
    else:
        for row in pairs:
            row["utility_micro"] = micro_utility(scores[row["id"]] if row["id"] in scores else _default_utility(row))
    return penalties


def reconstruct(
    bundle: dict, *, method: str = "selective", scores: dict[str, float] | None = None,
    unmatched: float | dict[str, float] = 0.0, epsilon: float = 0.0, require_reciprocity: bool = True,
    minimum_utility: float | None = None,
) -> dict:
    """Evaluate a graph after validating the supplied input and generated output."""
    return _reconstruct(bundle, method=method, scores=scores, unmatched=unmatched, epsilon=epsilon,
                        require_reciprocity=require_reciprocity, minimum_utility=minimum_utility, owned=False)


def reconstruct_owned(
    bundle: dict, *, method: str = "selective", scores: dict[str, float] | None = None,
    unmatched: float | dict[str, float] = 0.0, epsilon: float = 0.0, require_reciprocity: bool = True,
    minimum_utility: float | None = None,
) -> dict:
    """Reconstruct a previously validated, exclusively owned and unchanged graph.

    This skips revalidating the input only. The complete generated output is
    still validated. Callers must retain exclusive ownership and invalidate
    this path after any external modification. Use reconstruct for external
    or mutable untrusted input.
    """
    return _reconstruct(bundle, method=method, scores=scores, unmatched=unmatched, epsilon=epsilon,
                        require_reciprocity=require_reciprocity, minimum_utility=minimum_utility, owned=True)


_PREPARED_TOKEN = object()
_DYNAMIC_FIELDS = frozenset(("schema_version", "source_verification", "inference", "candidates", "edges"))


class PreparedReconstruction:
    """Canonical pair templates for an exclusively owned, immutable source snapshot.

    Create with prepare_owned_reconstruction. Reuse requires the same untouched
    sheet and connector objects. Output graphs never share mutable pair fields.
    """

    def __init__(self, bundle, pairs, *, _token=None):
        if _token is not _PREPARED_TOKEN:
            raise TypeError("Use prepare_owned_reconstruction")
        self._sheets = bundle["sheets"]
        self._connectors = bundle["connectors"]
        self._source_digest = digest(json_bytes([self._sheets, self._connectors]))
        self._static = {key: value for key, value in bundle.items() if key not in _DYNAMIC_FIELDS}
        self._local_edges = tuple(edge for edge in bundle["edges"] if edge["scope"] == "local")
        self._pairs = pairs
        self._default_utilities = tuple(micro_utility(_default_utility(row)) for row in pairs)


def prepare_owned_reconstruction(bundle: dict) -> PreparedReconstruction:
    """Validate once and prepare source-derived pairs for owned policy changes."""
    _, pairs = _validated_bundle(bundle, shallow_result=True)
    if len(pairs) != _cross_sheet_pair_count(bundle["connectors"]):
        pairs = _candidate_pairs(bundle)
    return PreparedReconstruction(bundle, pairs, _token=_PREPARED_TOKEN)


def reconstruct_prepared_owned(
    bundle: dict, prepared: PreparedReconstruction, *, method: str = "selective",
    scores: dict[str, float] | None = None, unmatched: float | dict[str, float] = 0.0,
    epsilon: float = 0.0, require_reciprocity: bool = True, minimum_utility: float | None = None,
) -> dict:
    """Recompute and fully validate output using owned source-derived pair templates."""
    if not isinstance(prepared, PreparedReconstruction) or any(
        bundle.get(key) is not value for key, value in prepared._static.items()
    ):
        raise ContractError("prepared-source", "Prepared pairs require the same owned source snapshot")
    if digest(json_bytes([bundle["sheets"], bundle["connectors"]])) != prepared._source_digest:
        raise ContractError("prepared-source", "Prepared pairs require unchanged source sheets and connectors")
    local_edges = tuple(edge for edge in bundle["edges"] if edge["scope"] == "local")
    if len(local_edges) != len(prepared._local_edges) or any(
        left is not right for left, right in zip(local_edges, prepared._local_edges)
    ):
        raise ContractError("prepared-source", "Prepared pairs require the same owned local edges")
    return _reconstruct(bundle, method=method, scores=scores, unmatched=unmatched, epsilon=epsilon,
                        require_reciprocity=require_reciprocity, minimum_utility=minimum_utility,
                        owned=True, prepared=prepared)


def _reconstruct(
    bundle: dict, *, method: str = "selective", scores: dict[str, float] | None = None,
    unmatched: float | dict[str, float] = 0.0, epsilon: float = 0.0, require_reciprocity: bool = True,
    minimum_utility: float | None = None, owned: bool = False, prepared=None,
) -> dict:
    if method not in ("greedy", "global", "selective") or not isinstance(require_reciprocity, bool):
        raise ContractError("method", "Expected greedy, global or selective reconstruction")
    eps = micro_utility(epsilon)
    if epsilon < 0:
        raise ContractError("epsilon", "Ambiguity tolerance must be non-negative")
    minimum = None if minimum_utility is None else micro_utility(minimum_utility)
    similarity_cache = {}
    if owned:
        result = dict(bundle)
        result["source_verification"] = {"status": "unverified", "verified_digests": []}
        pairs = ([_clone_pair(row) for row in prepared._pairs] if prepared is not None
                 else _candidate_pairs(result, similarity_cache))
    else:
        result, pairs = _validated_bundle(bundle, similarity_cache=similarity_cache, shallow_result=True)
    if result["inference"] is not None and len(pairs) != _cross_sheet_pair_count(result["connectors"]):
        pairs = _candidate_pairs(result, similarity_cache)
    canonical_pair_checks = None if prepared is not None else [
        {key: dict(row[key]) if key == "features" else row[key]
         for key in ("id", "out_id", "in_id", "eligible", "qualifies", "features")}
        for row in pairs
    ]
    result["schema_version"] = VERSION if minimum is None else EVIDENCE_GRAPH_FLOOR_VERSION
    result["edges"] = [row for row in result["edges"] if row["scope"] == "local"]
    ports = {row["id"]: row for row in result["connectors"]}
    penalties = _utility_inputs(pairs, ports, scores, unmatched,
                                prepared._default_utilities if prepared is not None else None)
    admitted = []
    for row in pairs:
        if row["eligible"]:
            if method == "selective" and require_reciprocity and not row["qualifies"]:
                row["status"] = "unresolved"
            elif minimum is not None and row["utility_micro"] < minimum:
                row["status"] = "rejected"
                row["reasons"].append(UTILITY_FLOOR_REASON)
            else:
                admitted.append(row)
    gain, chosen, witnesses, components = _resolve_components(admitted, method, penalties, eps)
    objective = gain + sum(penalties.values())
    remaining = ports.keys() - _chosen_endpoints(chosen)
    participating = _chosen_endpoints(admitted)
    result["candidates"] = pairs
    result["inference"] = {
        "method": method, "rule_version": RULE_VERSION if require_reciprocity else RESEARCH_RULE_VERSION,
        "solver_version": SOLVER_VERSION if method != "greedy" else "ranked-greedy-int-v1",
        "epsilon_micro": eps, "optimum_micro": None if method == "greedy" else objective,
        "objective_micro": objective,
        "matched_ids": sorted(row["id"] for row in chosen),
        "witnesses": sorted(witnesses, key=lambda row: row["excluded_id"]),
        "unmatched": [
            {
                "connector_id": key, "utility_micro": penalties[key],
                "reason": "no-link-selected" if key in participating else "no-eligible-evidence",
            } for key in sorted(remaining)
        ],
        "unmatched_utilities": [
            {"connector_id": key, "utility_micro": penalties[key]} for key in sorted(ports)
        ],
        "components": sorted(components, key=lambda row: row["id"]),
    }
    if minimum is not None:
        result["inference"]["minimum_utility_micro"] = minimum
    result["edges"].extend(
        continuation_edge(row, ports, method) for row in pairs if row["status"] == "proposed"
    )
    result, _ = _validated_bundle(result, similarity_cache=similarity_cache, copy_result=False,
                                  known_pairs=canonical_pair_checks, generated_from_validated=prepared is not None,
                                  prepared_static=prepared is not None)
    return result


def _frontier(claim_id, node, other, reason, evidence):
    return {
        "claim_id": claim_id, "from_id": node, "to_id": other,
        "reason": reason, "evidence_ids": list(evidence),
    }


def connectivity(
    bundle: dict, start: str, *, direction: str = "downstream", medium: str = "process",
    include_proposed: bool = False, review_session=None,
) -> dict:
    """Trace evidence-scoped directed claims and report barriers at the visited frontier."""
    from .review import _review_state, review_context

    graph = validate_bundle(bundle)
    if direction not in ("downstream", "upstream") or medium not in ("process", "signal"):
        raise ContractError("trace-mode", "Expected process or signal and downstream or upstream")
    nodes = {row["id"] for row in graph["nodes"]}
    if start not in nodes:
        raise ContractError("trace-node", "Trace must start at a scoped node ID")
    source, target = ("source", "target") if direction == "downstream" else ("target", "source")
    adjacency = defaultdict(list)
    ports = {row["id"]: row for row in graph["connectors"]}
    linked = {row["id"]: row for row in graph["edges"]}
    context = review_context(graph, session=review_session)
    aliases = {}
    floor_applied = graph["schema_version"] == EVIDENCE_GRAPH_FLOOR_VERSION
    for pair in graph["candidates"]:
        if floor_applied and UTILITY_FLOOR_REASON in pair["reasons"]:
            continue
        edge = continuation_edge(pair, ports, "review-selection")
        aliases[edge["id"]] = pair["id"]
        if pair["qualifies"] and _review_state(context, pair["id"]) == "accepted":
            if edge["id"] not in linked:
                linked[edge["id"]] = {**edge, "id": pair["id"]}
    for row in sorted(linked.values(), key=lambda row: row["id"]):
        if row["kind"] != medium:
            continue
        adjacency[row[source]].append((row[target], row))
        if row["direction"] == "unknown":
            adjacency[row[target]].append((row[source], row))
    visited, traversed, frontier = {start: None}, {}, {}
    queue = deque((start,))
    while queue:
        node = queue.popleft()
        for other, row in adjacency[node]:
            state = _review_state(context, row["id"])
            alias = aliases.get(row["id"])
            alias_state = _review_state(context, alias) if alias else "unreviewed"
            # A candidate and its emitted continuation share evidence, but retain separate journals.
            # A rejection on either claim blocks traversal; otherwise a current acceptance suffices.
            if "rejected" in (state, alias_state):
                state = "rejected"
            elif alias_state == "accepted":
                state = "accepted"
            enabled = state == "accepted" or (state == "unreviewed" and include_proposed and row["status"] == "proposed")
            if not enabled or row["direction"] != "forward":
                reason = "direction-unresolved" if row["direction"] != "forward" else (
                    state if state != "unreviewed" else row["status"]
                )
                frontier[(row["id"], node)] = _frontier(row["id"], node, other, reason, row["evidence_ids"])
                continue
            traversed[row["id"]] = None
            if other not in visited:
                visited[other] = None
                queue.append(other)
    traversable = {(row["source"], row["target"]) for row in linked.values() if row["id"] in traversed}
    reached_ports = set()
    for pair in graph["candidates"]:
        out, inn = ports[pair["out_id"]], ports[pair["in_id"]]
        if out["medium"] != medium or (out["node_id"], inn["node_id"]) in traversable:
            continue
        a, b = (out, inn) if direction == "downstream" else (inn, out)
        if a["node_id"] in visited:
            reached_ports.add(a["id"])
            reason = pair["reasons"][0] if pair["reasons"] else pair["status"]
            frontier[(pair["id"], a["node_id"])] = _frontier(pair["id"], a["node_id"], b["node_id"], reason, pair["evidence_ids"])
    for port in ports.values():
        if port["node_id"] in visited and port["medium"] == medium and port["id"] not in reached_ports and (
            port["direction"] in ("unknown", "out" if direction == "downstream" else "in") and (
                all(port["node_id"] not in pair for pair in traversable)
            )
        ):
            key = (port["id"], port["node_id"])
            frontier[key] = _frontier(port["id"], port["node_id"], None, "no-admitted-continuation", port["evidence_ids"])
    return {"start": start, "direction": direction, "medium": medium, "visited": list(visited),
            "edge_ids": list(traversed), "frontier": list(frontier.values())}


def _scoped_nodes(graph, drawing_id, sheet_label):
    sheets = {
        identity(row["sheet_label"]): row for row in graph["sheets"]
        if identity(row["drawing_id"]) == identity(drawing_id)
        and (sheet_label is None or identity(row["sheet_label"]) == identity(sheet_label))
    }
    if not sheets:
        raise ContractError("revision-scope", "Drawing and sheet must exist in both reviewed issues")
    by_sheet = {row["id"]: key for key, row in sheets.items()}
    groups = defaultdict(list)
    for row in graph["nodes"]:
        if row["sheet_id"] in by_sheet:
            groups[(by_sheet[row["sheet_id"]], identity(row["tag"] or row["label"]))].append(row)
    return sheets, groups


def _center(node):
    x0, y0, x1, y1 = node["bbox"]
    return (x0 + x1) / 2, (y0 + y1) / 2


def _compare_entries(group_a, group_b):
    changes, removed, added = [], [], []
    for key in sorted(group_a.keys() | group_b.keys()):
        first, second = group_a.get(key, []), group_b.get(key, [])
        if len(first) == len(second) == 1 and first[0]["kind"] == second[0]["kind"]:
            a, b = first[0], second[0]
            ax, ay = _center(a)
            bx, by = _center(b)
            change = "moved" if hypot(ax - bx, ay - by) > 2.0 else "unchanged"
            changes.append({"status": change, "before": a["id"], "after": b["id"], "sheet_label": key[0]})
        else:
            removed.extend((key[0], row) for row in first)
            added.extend((key[0], row) for row in second)
    return changes, removed, added


def compare_revisions(before: dict, after: dict, *, drawing_id: str, sheet_label: str | None = None) -> dict:
    """Compare scoped drawing occurrences while retaining candidate rename alternatives."""
    first, second = validate_bundle(before), validate_bundle(after)
    if identity(first["manifest"]["project"]) != identity(second["manifest"]["project"]):
        raise ContractError("revision-scope", "Revisions must belong to the same project")
    sheets_a, groups_a = _scoped_nodes(first, drawing_id, sheet_label)
    sheets_b, groups_b = _scoped_nodes(second, drawing_id, sheet_label)
    paired = sheets_a.keys() & sheets_b.keys()
    if not paired:
        raise ContractError("revision-scope", "No printed sheet identity is common to the selected drawing revisions")
    sequences = [
        (sheets_a[key].get("revision_sequence"), sheets_b[key].get("revision_sequence")) for key in paired
    ]
    order = "unknown"
    if all(a is not None and b is not None and a < b for a, b in sequences):
        order = "forward"
    elif all(a is not None and b is not None and a > b for a, b in sequences):
        order = "reverse"
    changes, removed, added = _compare_entries(groups_a, groups_b)
    alternatives = []
    for name, a in sorted(removed, key=lambda pair: pair[1]["id"]):
        ax, ay = _center(a)
        options = []
        for name_b, b in added:
            if name != name_b or a["kind"] != b["kind"]:
                continue
            bx, by = _center(b)
            gap = hypot(ax - bx, ay - by)
            if gap <= 24.0:
                options.append((round(gap, 6), b))
        options.sort(key=lambda item: (item[0], item[1]["id"]))
        for gap, b in options[:8]:
            alternatives.append({
                "before": a["id"], "after": b["id"], "sheet_label": name,
                "distance_points": gap, "reason": "competing-occurrence-reused-tag"
                if a["tag"] == b["tag"] else "possible-retag-or-replacement",
                "candidate_count": len(options),
                "before_evidence_ids": a["evidence_ids"], "after_evidence_ids": b["evidence_ids"],
            })
    changes.extend({"status": "removed", "before": row["id"], "after": None, "sheet_label": name} for name, row in removed)
    changes.extend({"status": "added", "before": None, "after": row["id"], "sheet_label": name} for name, row in added)
    return {"project": first["manifest"]["project"], "drawing_id": drawing_id, "order": order,
            "before_issue": first["manifest"]["issue_id"], "after_issue": second["manifest"]["issue_id"],
            "changes": changes, "alternatives": alternatives}
