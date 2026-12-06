# Minimum pair utility in continuation reconstruction

The evidence graph distinguishes what the active drawings say, what belongs to the declared assignment problem, and what can be proposed after competing assignments have been checked. A minimum pair utility controls the second decision. Use it when a review policy has a documented score threshold and the score has a consistent meaning across the candidate set.

The policy operates on explicit off-sheet candidates already tied to drawing IDs, sheet labels, revisions, pages, source digests and observation IDs. It applies to greedy, global and selective reconstruction. The selective profile first requires intrinsic directional, process-medium and reciprocal evidence. Greedy and global comparisons retain their existing rules for missing reciprocal references. A high score cannot admit hard conflicts or unsupported directions, media or continuation cardinalities.

## Integer rule and component support

Let `s_e` be the scored pair utility, `t` the caller's floor, and `u_i` the utility of leaving endpoint `i` unpaired. The API converts numerical utilities to micro-units with the existing rounding rule.

```math
Q(x) = \left\lfloor 10^6 x + \tfrac{1}{2} \right\rfloor,
\qquad
E_t = \{ e \in E_{\text{eligible}} : Q(s_e) \ge Q(t) \}.
```

The inclusive comparison runs on the scored pair utility before subtracting no-link utilities. The solver uses the reduced gain `Q(s_e) - Q(u_i) - Q(u_j)` for an admitted pair. A pair exactly at the floor can still lose to no-link, an incompatible assignment or an alternative within epsilon. A candidate with an exact certified margin equal to epsilon is ambiguous.

Consider two outbound and two inbound ports whose admissible utilities are:

| Pair | First inbound | Second inbound |
| --- | ---: | ---: |
| First outbound | 9 | 3 |
| Second outbound | 2 | 4 |

With no floor, both diagonal links can form the optimum and all four pairs connect the same component. At a floor of 4, the two lower-utility bridges stay in the evidence graph and the assignment decomposes into two components. The pair scored 4 remains in support. A higher floor would exclude it even though its score exceeds the two unmatched utilities in the zero-default case. Margins certify choices under the filtered support, so tightening the floor can increase a margin by removing a feasible alternative. When interpreting the result, compare admitted support and coverage along with the margins.

The floor pass adds one integer comparison to each intrinsically admitted candidate before component indexing. The 128-endpoint bound gives at most 8,128 pair records before sheet and feasibility constraints. Keeping excluded rows means observation replay, graph storage and serialization still scale with the full recorded candidate universe. Filtering cannot increase the number of admitted rows or their individual component sizes. It can change both the number of components and which pairs receive a certificate under the per-component budgets. The solver and no-link objective remain the existing integer rectangular Hungarian implementation and the independently labeled greedy comparator. The selective certificate visits selected exclusions first and unselected inclusions second in canonical order, with up to 256 solves and a work estimate capped at 32,000,000 per component. An unchecked candidate retains an explicit `certificate-budget` reason. [Continuation matching and native exchange](matching-and-exchange.md)

## Use the contract and inspect a cut

```python
from pipinggraph.matching import reconstruct
from pipinggraph.schema import contract_schema

legacy = reconstruct(extracted_graph)
filtered = reconstruct(extracted_graph, minimum_utility=4.0)

assert legacy["schema_version"] == "1.0.0"
assert filtered["schema_version"] == "1.1.0"
assert filtered["inference"]["minimum_utility_micro"] == 4_000_000

floor_cut = [row for row in filtered["candidates"] if "utility-floor" in row["reasons"]]
legacy_schema = contract_schema("evidence-graph")
floor_schema = contract_schema("evidence-graph", version="1.1.0")
```

The input floor accepts finite numeric values in the closed interval [-1000, 1000]. Booleans and nonnumeric values fail with a utility error. An explicit zero still declares a policy. `None` selects the legacy policy, including when a floor-bearing graph is reconstructed again. Supply the same score and unmatched utility maps when intentionally reproducing a previous scored run. Omitted score overrides use the existing defaults.

Each cut retains its original score, features, qualification, evidence and source IDs with rejected disposition and the `utility-floor` reason. It has no component, selected flag, margin or emitted continuation. A user can inspect it or record a rejection. The active floor precludes acceptance of that candidate as a continuation and its presence remains visible in the traversal frontier. Changing a graph's quantized floor changes the full graph fingerprint and makes review bound to the old graph stale. Different input representations with the same quantized floor express the same policy.

## Offline validation and exchange replay

The 1.0.0 graph schema stays unchanged as a standalone resource. Extraction and reconstruction without a floor continue producing that contract, and prior consumers can use the same schema resource. The standalone 1.1.0 resource requires an inference object with `minimum_utility_micro` as a bounded integer. The engine dispatches only to its known schema filenames and rejects mixed graph versions, malformed policy values and assignments inconsistent with present floor-cut candidates. The `utility-floor` system candidate reason requires the 1.1.0 policy. Removing the policy field and relabeling the graph as 1.0.0 while keeping that candidate reason makes the graph invalid at validation, review and traversal. Free-text reasons written by reviewers keep their existing meaning. The graph's manifest and review contracts and the separate exchange receipt retain their own unchanged versions. [Feature requirements](../design/features/utility-floor/requirements.md)

`export_json` and GraphML preserve the policy and cut reasons under the graph contract. They are transport formats for observation and review assertions. DEXPI projection requires the actual PDF bytes and source-evidence replay, a current local review capability, and a consistent inference replay. For a floor-bearing graph the engine reconstructs from recorded candidate utilities, endpoint no-link utilities, reciprocity, epsilon and the exact recorded floor, and compares the full candidate and inference records and graph contract version. This also checks floor-bearing evidence attached to a local-only projection. It does not infer authoritativeness from a plausible graph shape or a fresh review on altered candidate support. A different valid floor and a new source-bound review can legitimately describe the same admitted support. Replay verifies agreement with the declared policy and has no independent record of the intended floor. A refusal produces no XML. A successful local candidate still needs the external consumer gate for admission. [DEXPI 2.0.1 specification](https://dexpi.org/specification/2.0.1/html/)

## Evidence and interpretation

The focused tests use deterministic native-vector synthetic PDF fixtures. They compare three reconstructed no-floor JSON payloads with their pre-feature digests, cover the exact threshold and epsilon ties, partition a bridge-connected assignment, exercise certificate budget ordering and reject both stale review and tampered floor replay. An ordinary two-source review yields an official-XSD and semantic-readback candidate. The benchmark needed to select a threshold for an engineering dataset is separate from these tests. It calls for reviewer-backed truth, calibrated or otherwise interpretable scores, split-isolated threshold selection, held-out comparison at matched coverage, and a report of true alternatives removed before matching. The floor expresses a review policy. Interpreting a score as probability or making a field assurance claim requires separate evidence. [Sadinle, Bayesian bipartite record linkage](https://doi.org/10.1080/01621459.2016.1148612), [Geifman and El-Yaniv, selective classification](https://arxiv.org/abs/1705.08500)
