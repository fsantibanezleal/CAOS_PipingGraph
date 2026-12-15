# Changelog

## [Unreleased]

### Performance

- Skip per-character ASCII escape accounting for strings that contain only ASCII, preserving canonical hashes and ensure-ASCII size accounting while avoiding a Python character scan on the common case.
- Compute ensure-ASCII JSON size with the standard encoder after canonicalization, avoiding a second Python-level traversal of every graph string.

## [0.02.001] - 2026-12-06

This date records the candidate changes. Publication is recorded on the repository release page.

### Fixed

- Record Apache-2.0 and CC BY 4.0 in distribution metadata and document the scope of each license.
- Verify the source-bound package description, authors, links and classifiers in each archive and installation.
- Add software citation metadata and distinguish first-release preparation from registry availability.

## [0.02.000] - 2026-12-05

### Added

- Explicit, quantized utility-floor policy in evidence-graph 1.1.0, preserving legacy 1.0.0 no-floor bytes and source observations.
- Floor-aware source review, bounded inference and export replay with refusal of stale or forged policy claims.
- Exact-tag PyPI OIDC workflow preparation, pinned build backend and closed wheel/source archive admission, including clean installed CLI and standard resources. Public upload still requires its real account and visibility prerequisites.
- This is a private candidate change; no public release or upload is claimed.

### Fixed

- The console version now reads the package's display-version source instead of a second hard-coded value.

## [0.01.000] - 2026-11-30

### Added

- Initial revision-bound engineering evidence, selective matching and review implementation candidate.
- Separately tested synthetic drawing and learned-scoring workflow.

- Private source repository and domain-library packaging. No public release is claimed.
