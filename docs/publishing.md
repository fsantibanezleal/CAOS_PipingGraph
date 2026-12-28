# Publishing PipingGraph

The distribution and import names are both `pipinggraph`. Releases use the dedicated
[`CAOS_PipingGraph` repository](https://github.com/fsantibanezleal/CAOS_PipingGraph)
and GitHub Actions with PyPI Trusted Publishing.

## Release admission

After the release candidate has been reviewed and promoted to `main`, the owner
publishes the GitHub Release for its exact `vX.XX.XXX` tag. Use the padded version
in `VERSION`, `pipinggraph.__version__`, the console version and the newest released
changelog entry. Use its normalized form in `pyproject.toml` and distribution metadata.
For example, `v0.02.001` names display version `0.02.001` and distribution version
`0.2.1`. Record the display version in `CITATION.cff` and validate the citation
against CFF 1.2.0. Use actual release dates and identifiers once established.
The guard requires a stable published release with an exact match between
the event SHA, the clean checkout and the peeled tag. The commit must appear in
the first-parent history of `origin/main`, including after a later main promotion.

The build job creates one source distribution and one universal wheel in a fresh output
directory. It checks the archive metadata, license, console entry point, Python source,
evidence schemas and DEXPI 2.0.1 resources. It installs each archive with the `exchange` extra in a
separate Python 3.12 environment. From outside the checkout it checks the installed
archive digest, runs the console command and loads the pinned DEXPI schema to
reject invalid XML.

The upload job downloads the build job's immutable artifact by ID. It checks the file
set and SHA-256 digests before requesting an OIDC identity through the `pypi`
environment and uploading both distributions with attestations. The workflow queues
concurrent runs for the same release ref. PyPI uploads reject existing filenames.
If an upload fails after one file has arrived, inspect the files and attestations already
visible on the registry before deciding how to recover. [PyPA's publishing guide](https://packaging.python.org/en/latest/guides/publishing-package-distribution-releases-using-github-actions-ci-cd-workflows/)

The release workflow first normalizes wheel ZIP permissions with scripts/normalize_wheel.py. The release build sets `SOURCE_DATE_EPOCH=1704067200` and checks the wheel against `release/wheel.sha256` before upload. This digest binds the published wheel to the independently built Linux candidate used for downstream admission. For each new version, rebuild from a clean Git archive with the pinned build backend and this epoch, compare two independent builds, and update the digest before release. A digest mismatch stops publication.

## Distribution contents

The archive profile follows the pinned setuptools build backend in `pyproject.toml`.
The `WHEEL` file must match the four pinned backend headers for the universal
pure-Python wheel, followed by an empty body. The generator field records the
exact setuptools version. The guard accepts LF and CRLF line endings.

The wheel contains regular files at the exact source paths for the `pipinggraph`
Python modules, JSON schemas, four DEXPI resources and their source notice. The
versioned metadata directory contains `METADATA`, `WHEEL`, `RECORD`,
`entry_points.txt`, `top_level.txt` and `licenses/LICENSE`. Every file has one
matching `RECORD` row with its SHA-256 digest and byte count, with an empty digest
and size for the record itself. The sole entry point is the case-sensitive console
declaration `pipinggraph = pipinggraph.cli:main`. [Wheel format and metadata](https://packaging.python.org/en/latest/specifications/binary-distribution-format/), [Entry points](https://packaging.python.org/en/latest/specifications/entry-points/)

The source distribution contains one versioned directory with those package sources
under `src/pipinggraph/`, the repository's `LICENSE`, `README.md`, `pyproject.toml`,
`CITATION.cff` and its exact `MANIFEST.in` include, plus generated `PKG-INFO` and `setup.cfg`. Its
`src/pipinggraph.egg-info/` contains `PKG-INFO`, `SOURCES.txt`,
`dependency_links.txt`, `entry_points.txt`, `requires.txt` and `top_level.txt`.
Archive directory records may name only parents of these files. The source manifest
lists exactly the checked-in sources and egg-info files. The generated setup
configuration may contain only the neutral setuptools egg-info options. Both
archives refuse duplicate paths, unlisted members and aliases, links and special
files before either archive is installed. [Source distribution format](https://packaging.python.org/en/latest/specifications/source-distribution-format/)

## Dependency metadata

The release manifest uses static dependencies and extras. Each dependency uses a
canonical lowercase distribution name with an exact numeric version, such as
`networkx==3.7`. Extra names use the same lowercase naming style, and a package
may appear once in each declared group. The Python requirement uses one inclusive
numeric lower bound, such as `>=3.12`. Future syntax such as ranges, direct URLs,
dependency extras or source platform markers requires a reviewed release-profile
change. The source guard refuses unsupported or dynamic dependency fields before
the build. [Dependency specifiers](https://packaging.python.org/en/latest/specifications/dependency-specifiers/)

Before installation, the guard compares every `Requires-Dist`, `Requires-Python`
and `Provides-Extra` value with the manifest in the wheel and source distribution.
An optional dependency gets exactly the `extra == "group"` marker for its
declared group. The guard also checks the source distribution's generated
`requires.txt` group membership and repeats the metadata comparison for each
installed archive. [Core metadata](https://packaging.python.org/en/latest/specifications/core-metadata/)

## Public metadata and rights

The wheel, both source distribution metadata copies and installed metadata must
declare `Apache-2.0 AND CC-BY-4.0`, the static author's name and address, the
classifiers, versioned documentation and repository URLs from `pyproject.toml`.
The Markdown package description must reproduce `README.md`. The guard accepts
LF and CRLF line endings and checks folded headers without accepting duplicate
scalar fields or any change to the description text. In machine fields, unfolding
removes the continuation newline and preserves the existing whitespace. Encoded
words and Unix mail envelopes are refused. The DEXPI files retain
the adjacent notice identifying their origin and license.

Run `python -m twine check --strict` on both admitted archives before release.
Validate `CITATION.cff` with a CFF 1.2.0 validator and compare its author, license,
version and repository to the release source. Use the GitHub-Zenodo integration
for one software concept. Each actual GitHub release becomes a version of that
concept. Check the integration and record before the next release. [Citation File Format](https://citation-file-format.github.io/), [Zenodo GitHub integration](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content)

## Initial configuration

At workflow preparation on December 5, 2026, the source repository was private and
`.github/workflows/publish-pypi.yml` was on the task branch. GitHub confirmed the
dedicated `pypi` environment and a tag-only deployment rule matching `v*`.
The workflow was subsequently integrated into `develop`, and the owner confirmed the
exact pending publisher below. At the recorded registry check, the JSON endpoint
returned HTTP 404 for `pipinggraph`. [PyPI project lookup](https://pypi.org/pypi/pipinggraph/json)

| Trusted Publisher field | Value |
| --- | --- |
| PyPI project name | `pipinggraph` |
| GitHub owner | `fsantibanezleal` |
| GitHub repository | `CAOS_PipingGraph` |
| Workflow filename | `publish-pypi.yml` |
| GitHub environment | `pypi` |

Before first publication, make the approved source public, verify the
`pypi` environment's tag rule and record release authorization. [GitHub environment settings](https://github.com/fsantibanezleal/CAOS_PipingGraph/settings/environments)

The first successful publication creates the project. Until then, the name remains
unreserved. Recheck the existing account binding and current registry response
before publishing. [PyPI project creation](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)

After publication, compare the registry's filenames and SHA-256 digests with the
admitted archives, inspect the attestations and install the released version
from PyPI in a clean environment to verify the console and bundled resources.
