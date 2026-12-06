# Publishing PipingGraph

The distribution and import names are both `pipinggraph`. Releases use the dedicated
[`CAOS_PipingGraph` repository](https://github.com/fsantibanezleal/CAOS_PipingGraph)
and GitHub Actions with PyPI Trusted Publishing.

## Release admission

After the release candidate has been reviewed and promoted to `main`, the owner
publishes the GitHub Release for its exact `vX.XX.XXX` tag. Use the padded version
in `VERSION`, `pipinggraph.__version__`, the console version and the newest released
changelog entry. Use its normalized form in `pyproject.toml` and distribution metadata.
For example, `v0.02.000` names display version `0.02.000` and distribution version
`0.2.0`. The guard requires a stable published release with an exact match between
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

## Distribution contents

The archive profile follows the pinned setuptools build backend in `pyproject.toml`.
The wheel's generator field must report that exact version.

The wheel contains regular files at the exact source paths for the `pipinggraph`
Python modules, JSON schemas, four DEXPI resources and their source notice. The
versioned metadata directory contains `METADATA`, `WHEEL`, `RECORD`,
`entry_points.txt`, `top_level.txt` and `licenses/LICENSE`. Every file has one
matching `RECORD` row with its SHA-256 digest and byte count, with an empty digest
and size for the record itself. The sole entry point is the case-sensitive console
declaration `pipinggraph = pipinggraph.cli:main`. [Wheel format and metadata](https://packaging.python.org/en/latest/specifications/binary-distribution-format/), [Entry points](https://packaging.python.org/en/latest/specifications/entry-points/)

The source distribution contains one versioned directory with those package sources
under `src/pipinggraph/`, the repository's `LICENSE`, `README.md` and
`pyproject.toml`, plus generated `PKG-INFO` and `setup.cfg`. Its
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

## Initial configuration

At workflow preparation on December 5, 2026, the source repository was private and
`.github/workflows/publish-pypi.yml` was on the task branch. GitHub confirmed the
dedicated `pypi` environment and a tag-only deployment rule matching `v*`.
The registry JSON endpoint returned HTTP 404
for `pipinggraph`. That establishes the absence of a public response at the time of
the check. Project-name availability and the owner account's binding require separate
verification. [PyPI project lookup](https://pypi.org/pypi/pipinggraph/json)

| Trusted Publisher field | Value |
| --- | --- |
| PyPI project name | `pipinggraph` |
| GitHub owner | `fsantibanezleal` |
| GitHub repository | `CAOS_PipingGraph` |
| Workflow filename | `publish-pypi.yml` |
| GitHub environment | `pypi` |

Before first publication, make the approved source public, verify the
`pypi` environment's tag rule and record release authorization. [GitHub environment settings](https://github.com/fsantibanezleal/CAOS_PipingGraph/settings/environments)

Register the tuple above on the pending Trusted Publisher form. A pending publisher grants
the designated workflow permission to create the project on its first successful publication.
The package name remains unreserved during that interval. Recheck the registry and account
binding before publishing. [Pending publisher form](https://pypi.org/manage/account/publishing/), [PyPI project creation](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)

After publication, compare the registry's filenames and SHA-256 digests with the
admitted archives, inspect the attestations and install the released version
from PyPI in a clean environment to verify the console and bundled resources.
