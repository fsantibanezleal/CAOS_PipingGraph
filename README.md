# PipingGraph

PipingGraph is an independently authored Python library for source-linked engineering drawing evidence, scoped continuation matching and review. It preserves repeated tags as separate source occurrences, binds each sheet to a selected drawing issue, and retains a competing assignment when the available evidence cannot distinguish it.

The output is a candidate interpretation for engineering documentation review. A matching margin measures alternatives in a recorded mathematical model. It does not establish the truth of a drawing, a plant's as-built state, safe isolation, or readiness for operation.

## Installation

Python 3.12 or later is required. This private development candidate is not published on PyPI. From a source checkout, build an installable wheel with `python -m build` and install that wheel with the `pdf`, `science`, or `exchange` extra needed for the selected workflow. The separate TracePID application consumes the library rather than copying its algorithms.

## Areas

| Area | Contents |
|---|---|
| Core | Source identity, issue selection, evidence graph contracts, partial matching and bounded ambiguity witnesses |
| PDF | Native vector text and geometry extraction with source/page provenance |
| Review | Source-bound additive decisions and revision correspondence |
| Exchange | Review JSON and GraphML, plus a separately gated native DEXPI candidate profile |
| Scientific evidence | Authored PDF fixtures, independent labels, two portable learned scorers and grouped comparisons |
| Contracts | JSON Schema files included in the wheel; validators reject invalid input |
| Documentation | [Core](docs/core/) and [scientific methods](docs/science/) |
| Tests | Adverse-input, independent matching oracle, source identity, extraction and scientific protocol tests |
| Publishing | Public package publication is not configured or claimed for this private candidate |

## Reproducibility and limitations

Generated inputs, full datasets, models and temporary captures are configured through explicit paths or environment variables outside the source checkout. Compact checkpoint coefficients and summaries are portable JSON. Tests use temporary sandboxes and do not replace canonical evidence.

Only the documented native-vector and authored-notation scope is supported until broader perception engines are actually evaluated. Raster recognition, frontier visual-model parity, industrial transfer and cross-tool engineering acceptance require separate evidence. Missing or unsupported information remains visible. The library does not convert an unsupported parse into a guessed authoritative graph.

## Attribution

Code is Apache-2.0. Independently authored synthetic fixtures are CC BY 4.0. The DEXPI standard and included standards artifacts retain their own notices. See the detailed method documentation for primary-source references and the exact exchange profile.
