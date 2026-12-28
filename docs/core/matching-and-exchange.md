# Continuation matching and native exchange

## Declare the matching problem

In the native vector profile, a printed continuation such as `CONT OUT PROCESS DWG-B/S2@C LC-103` names outward direction, process medium, destination drawing, printed sheet, optional target revision, and line identifier. The counterpart can say `CONT IN PROCESS DWG-A/S7 LC-103`. A question mark denotes missing text. `MULTIWAY` marks an unsupported multiway continuation. Signal and unknown medium and direction remain explicit.

Candidate generation compares both references against the selected issue. A contradictory drawing, sheet or stated destination revision excludes the pair. Unknown direction, incompatible medium and unsupported continuation cardinality get distinct reason codes. The selective method requires outward and inward process ports and two compatible observed destination references. A valid pair can still have insufficient objective margin. The comparator methods use the same records and allow a one-sided or missing reference where hard constraints do not exclude the pair. The research-only nonreciprocal option labels the relaxed assumption in the inference rule version.

Default utilities depend on observed reciprocal destinations, equal printed line IDs and symmetric label similarity. A caller can supply a frozen candidate-ID map of utilities and set a uniform or per-port unmatched utility. A trained method should record its checkpoint digest in the graph. Candidate values and margins are utilities. They describe the ranking behavior under the declared inputs.

## Resolve the partial assignment

Let `A` be the active set of ports, `E` be the admitted pair set, `x_e` be a selected pair and `z_i` be the no-link decision for a port. Constrain each port to one of its incident pairs or its own no-link decision.

```math
\sum_{e:\, i\in e}x_e + z_i = 1, \quad i\in A.
```

Find the partial matching that maximizes declared pair utilities and separate unmatched utility for each unpaired endpoint.

```math
U(x,z) = \sum_{e\in E}s_e x_e + \sum_{i\in A}u_i z_i.
```

Starting from all ports unmatched, choosing edge `(i,j)` increases utility by `s_e-u_i-u_j`. The exact assignment algorithm solves this reduced problem with one zero-cost slack column per outward endpoint. The implementation groups connected components, uses canonical IDs for deterministic ordering and quantizes once to integer micro-units. The rounding rule is `floor(value * 1_000_000 + 0.5)`. The empty solution is feasible and can win. Greedy selects positive adjusted edges in descending rank and provides an explicit nonoptimal comparator.

For each edge in one optimum, solve the component again with that edge forbidden. The margin compares those two objectives. The selected edge becomes a proposal only when its margin is strictly above epsilon. Equality remains ambiguous. An ambiguous selected edge keeps one feasible rival assignment with the excluded pair omitted, its utility and the unmatched ports. For an unselected admitted edge, the inclusion check finds its best feasible assignment. This allows the engine to identify additional pair hypotheses whose utility gap is within epsilon, even when the canonical optimum chose another arrangement.

```math
\text{forced}(e) \iff U^* - U^*_{-e} > \epsilon.
```

The oscillation between equally plausible sheet pairings is visible in a symmetric fixture. Consider two outbound and two inbound ports, mutually eligible, with pair utilities 8, 7, 6, 3 in row order. With unmatched utility one per endpoint, greedy picks the 8 and 3 links for 11. Exact matching picks the 7 and 6 links for 13. Excluding either exact choice drops the best feasible objective to 11. An epsilon of 2 leaves both choices unresolved at the boundary. A symmetrical equal-utility fixture can have multiple optimum graph completions and zero certified proposals.

The fixed implementation budgets for component certificates are 256 alternatives and an estimated 32 million Hungarian inner steps. A candidate beyond the budget remains unresolved. An optimum conferred by the declared matrix is mathematical evidence about its alternatives. It carries no promise that the PDF observations, candidate universe or selected issue match the physical plant. Precision and coverage need separate evaluation on rights-cleared held-out drawing groups. [Sadinle's bipartite linkage analysis](https://doi.org/10.1080/01621459.2016.1148612), [selective prediction and risk versus coverage](https://arxiv.org/abs/1705.08500)

## Export review data

`export_json` and `export_graphml` preserve the graph's source metadata, witness observations, inference and review. GraphML uses an explicitly directed multigraph with each relation ID as its own stable key. Node, edge and bundle-level data are encoded as JSON objects. `import_graphml` checks record IDs against the GraphML endpoints and loads the same evidence schema. A transported source-trust or actor claim does not grant local authority. Standard GraphML viewers can read nodes and directed arcs. The encoded metadata remains available for this library to replay.

## Make a native DEXPI candidate

The scope is native DEXPI 2.0.1 process connectivity with a bounded conceptual model. `export_dexpi` returns XML bytes when the candidate passes local gates, a machine-readable receipt, and a complete JSON sidecar. The receipt's status is `refused`, `candidate` or `admitted`. Independent consumer evidence is required to move from candidate to admitted.

1. Validate the incoming graph and replay observations from the exact PDFs. A copied source hash alone fails this step.
2. Select currently reviewed directed process relations under the reciprocal inference profile. Replay the declared inference and utilities. Fail closed for unsupported required claims, unlinked required ports and stale or imported review.
3. Construct the supported equipment, pipe and reciprocal connector classes from the official model. Equipment endpoints use explicitly supported tank, centrifugal pump or gate-valve labels. The profile can synthesize the necessary process nozzles and piping nodes and records those items as representational placeholders. The candidate includes no drawn geometry or operational interpretation.
4. Validate against the exact offline official XSD. Check allowed concrete classes, properties, multiplicities, type references, internal IDs, terminal-node ownership and reciprocal continuation closure independently. Read the supported typed relations back and compare them to the intended projection.
5. Keep XML and sidecar digest-bound to the graph, issue, selected claims and resource versions. Record losses and preserve omitted information in the sidecar. A partial selection is explicit and cannot bypass closure for the included process ports.
6. Reopen the exact candidate in a declared-version independent consumer and compare typed topology. A callback must supply tool, version, the XML SHA-256, the XSD SHA-256 and the full canonical topology. A digest or topology mismatch refuses candidate delivery. The core test suite exercises omission and refusal of this gate. An actual third-party consumer verification is separate interoperability evidence.

Use `required_claim_ids` only for explicit partial exchange scopes. Reviewable diagnostic graphs and partial XML candidates can be useful during handover even when an engineering exchange is blocked. These files cannot certify DEXPI implementation completeness, CAD graphics compatibility or actual plant connectivity. [Official DEXPI 2.0.1 specification](https://dexpi.org/specification/2.0.1/html/), [official property model](https://dexpi.org/specification/2.0.1/html/models/Plant/Piping/PipingConnection.html), [official reference P&ID](https://dexpi.org/specification/2.0.1/html/appendix/reference_pid.html)

The resource version and CC BY 4.0 notices are in `src/pipinggraph/schemas/dexpi/SOURCE.md`. Instance XML is parsed without DTDs, entity expansion, external resource lookup or remote model requests. Only the locally bundled official XSD, verified by its pinned digest, uses its own internal notation declarations. The supported profile is narrower than the official model. Other class families, legacy Proteus XML, graphics and vendor interoperability remain outside verified support.

## Owned reconstruction snapshots

`reconstruct` validates both the input and generated graph. A service that
already owns an unchanged graph returned by a validated engine operation can
use `reconstruct_owned` under its exclusive workspace lock. This skips only
the repeated input validation. The complete output is still validated and
source verification remains unverified until the normal source replay.

Do not use the owned path for imported, externally modified, shared mutable or
untrusted graphs. After a review or import, obtain a new validated graph
through the standard API before using the owned path. The caller remains
responsible for ownership and invalidating access after mutation.

For repeated policies on one source, `prepare_owned_reconstruction` validates
the initial graph and retains canonical source-derived pair templates.
`reconstruct_prepared_owned` reuses validated default utilities when no score overrides are supplied. Explicit overrides are validated and applied per request. It requires the identical sheet and connector objects
and clones mutable pair fields before solving. A digest also detects in-place changes to those source objects. The generated path inherits static pair identity and evidence from the validated templates; it validates generated schema,
references, decisions and certificates on every call. All source issue, evidence and entity checks still run. The public validation path checks every pair independently. The finite UTF-8 JSON
check is inherited from the validated owned source and bounded generated values,
so the output avoids a second full serialization solely for that check. The
caller must preserve exclusive ownership of the entire graph and discard the
plan after any external mutation. Normal `reconstruct` remains the boundary for
untrusted input. The plan retains additional memory proportional to pair count.
