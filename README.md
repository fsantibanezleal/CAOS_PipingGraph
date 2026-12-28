# PipingGraph

PipingGraph is an independently authored Python library for source-linked engineering drawing evidence, scoped continuation matching and review. It preserves repeated tags as separate source occurrences, binds each sheet to a selected drawing issue, and retains a competing assignment when the available evidence cannot distinguish it.

The output is a candidate interpretation for engineering documentation review. A matching margin measures alternatives in a recorded mathematical model. It does not establish the truth of a drawing, a plant's as-built state, safe isolation, or readiness for operation.

## Installation

The package requires Python 3.12 or later. Python 3.12 is the tested baseline. From a source checkout, run `python -m pip install .` in an isolated environment. Select `.[pdf]` for extraction, `.[exchange]` for DEXPI validation, or `.[science]` for synthetic fixtures and experiments.

Once distribution version `0.2.5` is available on PyPI, install it with `python -m pip install "pipinggraph[pdf,exchange]==0.2.5"`. Run `pipinggraph --version` to check the display version (`pipinggraph 0.02.005`). See the [repository releases](https://github.com/fsantibanezleal/CAOS_PipingGraph/releases) for release records.

## Areas

| Area | Contents |
|---|---|
| Core | Source identity, issue selection, evidence graph contracts, partial matching and bounded ambiguity witnesses |
| PDF | Native vector text and geometry extraction with source/page provenance |
| Review | Source-bound additive decisions and revision correspondence |
| Exchange | Review JSON and GraphML, plus a separately gated native DEXPI candidate profile |
| Scientific evidence | Authored PDF fixtures, independent labels, two portable learned scorers and grouped comparisons |
| Contracts | JSON Schema files included in the wheel; validators reject invalid input |
| Documentation | [Core](https://github.com/fsantibanezleal/CAOS_PipingGraph/tree/v0.02.005/docs/core) and [scientific methods](https://github.com/fsantibanezleal/CAOS_PipingGraph/tree/v0.02.005/docs/science) |
| Tests | Adverse-input, independent matching oracle, source identity, extraction and scientific protocol tests |
| Publishing | [Build admission and release verification](https://github.com/fsantibanezleal/CAOS_PipingGraph/blob/v0.02.005/docs/publishing.md) |

## Reproducibility and limitations

Generated inputs, full datasets, models and temporary captures are configured through explicit paths or environment variables outside the source checkout. Compact checkpoint coefficients and summaries are portable JSON. Tests use temporary sandboxes and do not replace canonical evidence.

Only the documented native-vector and authored-notation scope is supported until broader perception engines are actually evaluated. Raster recognition, frontier visual-model parity, industrial transfer and cross-tool engineering acceptance require separate evidence. Missing or unsupported information remains visible. The library does not convert an unsupported parse into a guessed authoritative graph.

## Attribution

The source code and synthetic-fixture generator are [Apache-2.0](https://github.com/fsantibanezleal/CAOS_PipingGraph/blob/v0.02.005/LICENSE). The CC0-1.0 designation applies to independently authored fixture outputs produced by the generator. The bundled, unmodified DEXPI 2.0.1 schema and model files are by the DEXPI Initiative and are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Their [source and attribution notice](https://github.com/fsantibanezleal/CAOS_PipingGraph/blob/v0.02.005/src/pipinggraph/schemas/dexpi/SOURCE.md) lists the files, upstream references and digests.
