# Synthetic drawing and comparison protocol

## Question and scope

Can a reviewer-relevant continuation inference rule retain fewer false cross-sheet claims than a single global assignment at comparable coverage? The unit is an authored issue pack, containing the exact selected revision for each drawing and sometimes a prior issue for comparison. A pack is a controlled vector fixture. Results characterize the chosen synthetic generator, whose unusually regular labels and observed geometry bound what the experiment can establish. Treat any accepted graph claim as a review hypothesis. The experiment measures neither operating-state inference nor safety of an engineering action.

## Data generation and split seal

`plan_corpus()` allocates whole authored families to train, validation, calibration, or test within each regime before creating a PDF. The default root seed is 271828, with two training families, one validation family, one calibration family, and two test families per regime. Each family has six technical variants. An independently generated family seed determines the project, drawing numbers, text and line codes, and base placement. Variants alter geometry, drawing rotation, printed font, visual density, and source continuity. The final test variant changes to a distinct font on the test families. All variants and earlier issues of a family retain its split. Equal source SHA-256 digests between splits fail the capture audit. The split digest covers case ID, family, regime, split, variant and seed in canonical order.

The fixtures span single sheets, long identifiers, repeated tags, crossing process and signal strokes without a junction, strictly reciprocal continuations, reused line numbers on multiple drawings, one-sided references, explicit incorrect destinations, unknown direction, changed revisions, moved/renamed labels, symmetric rival pairings, dangling markers and an empty sheet. In the symmetric case, the answer key establishes a pairing in the design while the visible evidence is intentionally insufficient to distinguish a competing pairing. Output tags identify the displayed parts and source metadata identifies the drawing. The answer-key identifiers and relationships live in a separate directory. Extraction receives only the source bytes and identity manifest.

## Authoring a pack and reading the resulting evidence

```python
from pipinggraph.extraction import extract_documents
from pipinggraph.synthetic import plan_corpus, render_case

spec = next(case for case in plan_corpus() if case.split == "test" and case.regime == "reciprocal")
fixture = render_case(spec)
observed = extract_documents(fixture.source_pdfs, fixture.manifest)
```

For your own admissible vector files, construct the drawing manifest from independently verified project, issue, drawing, printed sheet, revision, source digest and zero-based PDF page. Then use the same observed bundle contract. Ground truth for evaluation must come from a separate source-aware annotation pass. Preserve original spans, scoped IDs and document bytes. A publicly visible engineering drawing still needs permission for its intended reuse. The original fixtures are CC0-1.0. The author-generator uses original symbols and no reproduced ISA table.

## Learned scorers

The token-role scorer consumes the extracted text and its upright source-space bounding box. It uses text length, digit fraction, hyphen count, word count, uppercase fraction, continuation prefix, and relative position and size. These are deterministic computations over actual parser observations. The target is an authored tag, annotation, or continuation role assigned by a same-drawing original-geometry match. Word evidence can map to a longer drawn annotation by containment. Connector identification also requires exact normalized text and PDF box proximity. Repeated text at different places receives different associated records. This model is useful as a controlled baseline for role recognition under the fixture's syntax, where the explicit prefix is highly predictive.

The connector-pair model uses visible reciprocal-reference count, normalized line equality, local label similarity, source equality, medium agreement, and direction compatibility in fixed order. Neither model sees case ID, source hash, answer-key ID, family, split, label, or measured success as an input feature. The dataset manifest and lineage metadata carry those identities outside the feature vectors. The measured vocabulary explicitly records observations the label mapping can ground. Missing labels remain unscoreable for fitting or scorer metrics. End-to-end truth counters still register misses.

Train-only standardization applies `z_j = (x_j - mean_j) / scale_j`, with unit scale when a feature has zero training variance. Scikit-learn fits a logistic model with `C=1`, L-BFGS and up to 900 iterations. The binary output is `sigmoid(w·z+b)` and its complement. The multiclass output for class `k` is `exp(t_k - max(t)) / sum_j exp(t_j - max(t))`, where `t_k = w_k·z+b_k`. Checkpoint JSON carries the ordered feature list, means, scales, coefficients, intercepts, class labels, implementation/version, training groups, source digests and split digest. The portable scorer uses standard floating-point operations. `baseline_checkpoint()` records an explicit deterministic fallback and empty training lineage.

## Method comparison and ablation

- **Literal reciprocal** requires independently reciprocal destination labels, compatible direction and medium, the same line identifier and a unique viable neighbor at both ends.
- **Learned independent** admits eligible pairs above the frozen score cutoff. Multiple proposals can reuse a connector in this comparison branch. It is a ranking comparator and does not represent an admitted graph.
- **Learned greedy** sorts and admits eligible positive-utility one-to-one pairs with the same rank scores as the joint methods.
- **Learned global** chooses a maximum-utility one-to-one matching, leaving endpoints unmatched when that better fits the objective.
- **Selective reconstruction** applies the admissible reciprocal evidence profile, computes a partial assignment, and attempts an exclusion proof for each chosen edge. An edge is proposed when `U* - U_without_edge > epsilon`. Equality leaves the edge unresolved. The proof assumes the recorded candidate set and utility, whose omissions and errors can still invalidate an engineering interpretation.

The score threshold maximizes observed pair F1 on validation over 0.20 to 0.80, with a tie resolved toward the higher threshold. Each unmatched endpoint contributes 0.025 utility. A joint score is the raw model score less the validation threshold plus both endpoints' unmatched utility. After a pair gives up the two unmatched choices, the score threshold is still its effective cutoff. Calibration tries ambiguity margins 0, 0.01, 0.04, 0.08, 0.15 and 0.30. Where a point admits at least one link and recalls at least 0.35 of calibration truths, the policy minimizes false-link rate, maximizes recall, then favors the smaller margin. The no-qualifying-point fallback is margin zero and is recorded as a limitation if used. Neither optimization reads test metrics. Report all held-out risk and coverage points for sensitivity, while keeping the calibration selection fixed for the primary comparison.

The offline ablations disable reciprocal evidence qualification, zero the unmatched reward, replace witness qualification with the corresponding single optimum, and erase explicit connector destination revision constraints in a memory-only copy. The resulting objects have no exchange role. The last ablation tests declared target-revision checks within a selected issue. It cannot measure the effect of admitting arbitrary superseded packs. The current design intentionally excludes proven contradictions in its nominal paths.

## Denominators, uncertainty and limits

`source_extraction` reports authored and geometrically grounded text, extracted connector identities, parser errors, and recall of true connector pairs before and after candidate eligibility. `observation_conditioned` compares the methods over independently grounded connector truth and observed endpoints. `source_to_graph` retains all authored connector truth, including missed recognitions or failed parse cases, so a parser miss incurs a false negative. Coverage is distinct proposed endpoint count over the relevant endpoint denominator. Precision and false-link rate use the proposed pair count. Recall uses all truth pairs for that lane. Empty precision, risk, recall or coverage denominators produce JSON `null`. A complete result has one cell per held-out issue/variant and method. Pair risks and extraction correctness stay separate from schema checks and engineering acceptance.

The paired interval resamples whole held-out families with replacement, keeping every related variant together, and recomputes ratio differences between selective and learned global. There are 400 seeded bootstrap replicates. Undefined ratios are dropped from their corresponding replicates and an interval is unavailable when fewer than half remain. These are descriptive percentile intervals for this fixture generator. Comparison with a published visual model remains pending. A paired risk delta measured at different coverage does not establish a win at matched coverage. Treat a comparison without a common measured coverage window as inconclusive. All-abstain is a usefulness failure.

## Reproducibility

Use the product's external data root and a clean Python environment. The command writes independent PDF bytes, identity manifests and answer keys, then checksum-bound capture checkpoints, trained models, a selected-case replay index and the benchmark summary. Checkpoints are written atomically. `--stop-after` exits with code 75 after saving the requested number of new captures and is an intentional restart probe. Run the same command without that flag to resume. An existing output directory refuses a changed split or a modified capture. Record code versions alongside offline outputs and choose a new folder for a modified renderer or extractor.

```powershell
python -m pipinggraph.benchmark --output $env:TRACEPID_DATA_ROOT --one-group-per-split --variants 1 --stop-after 3
python -m pipinggraph.benchmark --output $env:TRACEPID_DATA_ROOT --one-group-per-split --variants 1
```

For the default full run use another output root and omit `--one-group-per-split --variants 1`. CI should exercise fixtures and checks, without running the canonical bake or fitting a releasable checkpoint.

The canonical entry point is `pipinggraph.benchmark.run_benchmark(output_root, seed=..., variants=..., groups_per_split=...)`. A product wrapper can consume this entry point and its final receipts without implementing another science path. The stages are distinct responsibilities inside the entry point:

| Stage | Owning library operation | Artifact or evidence |
|---|---|---|
| Ingest | `synthetic.render_case` authors source bytes and an identity manifest. `extraction.extract_documents` checks manifest and actual PDF digests before capture. | `sources/<digest>.pdf` and `corpus/<case>.json` |
| Preprocess | `extraction.extract_documents` normalizes original PDF positions and preserves text, vector and frame evidence. `_fixture_capture` aligns independent reference marks in the original PDF frame. | Checksum-bound `observed/<case>.json` |
| Dataset and split | `synthetic.plan_corpus` and `synthetic.split_digest` define the family grouping before rendering, while `_capture_cases` checks source digest isolation. | `split.json`, `answer-key/<case>.json` |
| Feature extraction | `learning.token_features`, `matching.candidate_pairs` and `learning.pair_features` derive observations, feature vectors and eligibility. | Numeric rows separate from truth linkage and raw source |
| Train | `_learners` fits train-only scalers and coefficients with `learning.fit_checkpoint`. Validation selects threshold and calibration chooses epsilon. | `models/token-role.json`, `models/connector-pair.json`, frozen threshold and margins |
| Infer | `_certificates` and `_methods` apply the Python scorer and shared assignment engine to the held-out inputs. | Per-case assignment outcomes and candidate support |
| Evaluate | `_evaluate_heldout` scores the same matrix per method and assembles extraction, observation-conditioned and source-to-graph measures. | `benchmark.json` cells, paired intervals, curves and limitation fields |
| Export | `_replay` writes selected current and prior typed bundles. The serializer writes compact numeric checkpoints and the structured benchmark data. | `replay/index.json`, `replay/*.json` and final digest receipt |
| Validate | `validate_cells`, checkpoint digests, source data reparse and schema validation. `verify_replay` checks selected output, and `verify_heldout` independently reproduces every held-out input and statistical layer with the frozen fits. | `run-source.json`, `parity-fixtures.json`, `heldout-verification.json` |

`run_benchmark` now records code and JSON Schema byte digests and refuses output admission if those bytes change during processing. `verify_replay` and `verify_heldout` can be run independently on an existing output. They keep the canonical summary unchanged and write separate verification receipts.

```powershell
python -m pipinggraph.benchmark --output $env:TRACEPID_DATA_ROOT --verify-replay
python -m pipinggraph.benchmark --output $env:TRACEPID_DATA_ROOT --verify-heldout
```

## Primary references

- [Sadinle on partial bipartite record linkage and uncertain pairs](https://doi.org/10.1080/01621459.2016.1148612).
- [Geifman and El-Yaniv on selective accuracy and coverage](https://arxiv.org/abs/1705.08500).
- [Stürmer et al. on full-sheet P&ID graph extraction](https://doi.org/10.1109/DSAA65442.2025.11248012).
- [Bai et al. on hyper-relational engineering diagram parsing](https://openaccess.thecvf.com/content/CVPR2026/html/Bai_End-to-End_Hyper-Relational_Information_Extraction_for_Engineering_Diagrams_via_Dynamically_Tokenized_CVPR_2026_paper.html).
