"""Independent refusal cases for the package release admission command."""

from base64 import urlsafe_b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
from zipfile import ZipFile, ZipInfo

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_release.py"
TAG = "v12.04.007"
DISPLAY = "12.04.007"
NORMALIZED = "12.4.7"
WHEEL = "pipinggraph-12.4.7-py3-none-any.whl"
SDIST = "pipinggraph-12.4.7.tar.gz"
DIST_ROOT = "pipinggraph-12.4.7"
ENTRY_POINTS = "[console_scripts]\npipinggraph = pipinggraph.cli:main\n"
SETUP_CFG = "[egg_info]\ntag_build = \ntag_date = 0\n"
SETUPTOOLS = "84.2.1"
REPOSITORY_URL = "https://github.com/fsantibanezleal/CAOS_PipingGraph"
README = "# Synthetic readme\n\nUTF-8 résumé.\n"
CLASSIFIERS = ("Programming Language :: Python :: 3", "Programming Language :: Python :: 3.12",
               "Topic :: Scientific/Engineering")
PROJECT_DESCRIPTION = (
    'description = "Synthetic release fixture"\nreadme = "README.md"\n'
    'license = "Apache-2.0 AND CC-BY-4.0"\n'
    'authors = [{name = "Release fixture", email = "fixture@example.invalid"}]\n'
    f'classifiers = {json.dumps(CLASSIFIERS)}\n'
)
PROJECT_URLS = {
    "Repository": REPOSITORY_URL,
    "Documentation": f"{REPOSITORY_URL}/tree/v{DISPLAY}/docs",
    "Issues": f"{REPOSITORY_URL}/issues",
    "Releases": f"{REPOSITORY_URL}/releases",
}
PUBLIC_HEADERS = (
    "Summary: Synthetic release fixture\nAuthor-email: Release fixture <fixture@example.invalid>\n"
    "License-Expression: Apache-2.0 AND CC-BY-4.0\nLicense-File: LICENSE\n"
    "Dynamic: license-file\nDescription-Content-Type: text/markdown\n"
    + "".join(f"Classifier: {value}\n" for value in CLASSIFIERS)
    + "".join(f"Project-URL: {key}, {value}\n" for key, value in PROJECT_URLS.items())
)
PROJECT_DEPENDENCIES = (
    'requires-python = ">=3.12"\n'
    'dependencies = ["engine-fixture==1.2.3"]\n'
    '[project.optional-dependencies]\n'
    'reader = ["xml-fixture==2.0.1"]\n'
    'report = ["xml-fixture==2.0.1", "draw-fixture==3.4"]\n'
)
DEPENDENCY_HEADERS = (
    "Requires-Python: >=3.12\n"
    "Requires-Dist: engine-fixture==1.2.3\n"
    "Provides-Extra: reader\n"
    'Requires-Dist: xml-fixture==2.0.1; extra == "reader"\n'
    "Provides-Extra: report\n"
    'Requires-Dist: xml-fixture==2.0.1; extra == "report"\n'
    'Requires-Dist: draw-fixture==3.4; extra == "report"\n'
)
EGG_REQUIREMENTS = "engine-fixture==1.2.3\n\n[reader]\nxml-fixture==2.0.1\n\n[report]\nxml-fixture==2.0.1\ndraw-fixture==3.4\n"
DEXPI = "schemas/dexpi/"
DEXPI_ASSETS = ("DEXPI_XML_Schema.xsd", "Builtin.xml", "Core.xml", "Plant.xml")
SCHEMA_OLD = Path("schemas/evidence-graph.schema.json")
SCHEMA_NEW = Path("schemas/evidence-graph-1.1.0.schema.json")


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return result.stdout.strip()


def guard(repo, *args):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *args, "--repo", str(repo)],
        capture_output=True, text=True,
    )


def require_refusal(result, reason):
    assert result.returncode != 0
    assert reason in result.stderr, result.stderr


@pytest.fixture
def repo(tmp_path):
    source = tmp_path / "source"
    package = source / "src" / "pipinggraph"
    (package / DEXPI).mkdir(parents=True)
    (package / "__init__.py").write_text(f'__version__ = "{DISPLAY}"\n', encoding="utf-8")
    (package / "cli.py").write_text("def main():\n    return 0\n", encoding="utf-8")
    (source / "VERSION").write_text(f"{DISPLAY}\n", encoding="ascii")
    (source / "pyproject.toml").write_text(
        f'[build-system]\nrequires = ["setuptools=={SETUPTOOLS}"]\nbuild-backend = "setuptools.build_meta"\n'
        f'[project]\nname = "pipinggraph"\nversion = "{NORMALIZED}"\n'
        + PROJECT_DESCRIPTION + PROJECT_DEPENDENCIES +
        '[project.scripts]\npipinggraph = "pipinggraph.cli:main"\n[project.urls]\n'
        + "".join(f'{key} = "{url}"\n' for key, url in PROJECT_URLS.items()),
        encoding="utf-8",
    )
    (source / "CHANGELOG.md").write_text(f"## [{DISPLAY}] - 2026-12-05\n", encoding="utf-8")
    (source / "LICENSE").write_text("synthetic test license\n", encoding="utf-8")
    (source / "README.md").write_bytes(README.encode("utf-8"))
    (source / "CITATION.cff").write_text('cff-version: "1.2.0"\n', encoding="utf-8")
    (source / "MANIFEST.in").write_bytes(b"include CITATION.cff\n")
    (package / SCHEMA_OLD).write_text('{"title":"legacy fixture"}\n', encoding="utf-8")
    (package / SCHEMA_NEW).write_text('{"title":"optional floor fixture"}\n', encoding="utf-8")
    notice = []
    for name in DEXPI_ASSETS:
        content = f"synthetic resource {name}\n".encode()
        (package / DEXPI / name).write_bytes(content)
        notice.append(f"| {name} | source | {sha256(content).hexdigest()} |\n")
    (package / DEXPI / "SOURCE.md").write_text("".join(notice), encoding="utf-8")
    return source


@pytest.fixture
def event(repo):
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Release guard fixture")
    git(repo, "config", "user.email", "fixture@example.invalid")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "tag.gpgSign", "false")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Stable package metadata")
    main = git(repo, "rev-parse", "HEAD")
    git(repo, "update-ref", "refs/remotes/origin/main", main)
    git(repo, "tag", "-a", TAG, "-m", "Fixture annotated release")
    path = repo.parent / "release.json"
    path.write_text(json.dumps({
        "action": "published",
        "release": {"tag_name": TAG, "target_commitish": "main", "draft": False, "prerelease": False},
        "repository": {"full_name": "fsantibanezleal/CAOS_PipingGraph", "private": False},
    }), encoding="utf-8")
    return path


def source_guard(repo, event, *, ref=f"refs/tags/{TAG}", commit=None):
    return guard(repo, "source", "--event", str(event), "--ref", ref,
                 "--sha", commit or git(repo, "rev-parse", "HEAD"))


def test_accepts_annotated_tag_after_main_advances(repo, event):
    tagged = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "--allow-empty", "-qm", "Later main change")
    git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "HEAD"))
    git(repo, "checkout", "--detach", tagged)
    result = source_guard(repo, event)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("field", "replacement", "reason"), [
    ("tag_name", "v12.4.7", "release tag"),
    ("draft", True, "stable published release"),
    ("prerelease", True, "stable published release"),
])
def test_rejects_wrong_release_event(repo, event, field, replacement, reason):
    payload = json.loads(event.read_text(encoding="utf-8"))
    payload["release"][field] = replacement
    event.write_text(json.dumps(payload), encoding="utf-8")
    require_refusal(source_guard(repo, event), reason)


def test_rejects_release_event_from_private_source(repo, event):
    payload = json.loads(event.read_text(encoding="utf-8"))
    payload["repository"]["private"] = True
    event.write_text(json.dumps(payload), encoding="utf-8")
    require_refusal(source_guard(repo, event), "public repository")


def test_rejects_branch_ref_with_matching_event_version(repo, event):
    require_refusal(source_guard(repo, event, ref="refs/heads/main"), "event ref")


def test_rejects_moved_tag_at_same_version(repo, event):
    original = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "--allow-empty", "-qm", "Different tagged commit")
    git(repo, "tag", "-f", TAG)
    git(repo, "checkout", "--detach", original)
    require_refusal(source_guard(repo, event, commit=original), "event commit, checkout and tag")


def test_rejects_merge_side_commit_even_if_release_claims_main(repo, event):
    git(repo, "switch", "-qc", "other")
    git(repo, "commit", "--allow-empty", "-qm", "Reviewable but never a main release commit")
    off_main = git(repo, "rev-parse", "HEAD")
    git(repo, "tag", "-f", TAG)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "other", "-m", "Merge other")
    git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "HEAD"))
    git(repo, "checkout", "--detach", off_main)
    require_refusal(source_guard(repo, event), "first-parent history of origin/main")


def test_rejects_uncommitted_build_input(repo, event):
    (repo / "override.py").write_text("different source\n", encoding="utf-8")
    require_refusal(source_guard(repo, event), "working tree is dirty")


@pytest.mark.parametrize(("path", "content", "reason"), [
    ("VERSION", "12.4.7\n", "VERSION"),
    ("pyproject.toml", '[project]\nname = "pipinggraph"\nversion = "12.4.8"\n', "project version"),
    ("src/pipinggraph/__init__.py", '__version__ = "12.4.7"\n', "import version"),
    ("CHANGELOG.md", "## [12.04.008] - 2026-12-05\n", "released changelog entry"),
])
def test_rejects_committed_version_drift(repo, event, path, content, reason):
    (repo / path).write_text(content, encoding="utf-8")
    git(repo, "add", path)
    git(repo, "commit", "-qm", "Commit inconsistent version metadata")
    git(repo, "tag", "-f", TAG)
    git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "HEAD"))
    require_refusal(source_guard(repo, event), reason)


def make_distributions(repo, directory, *, wheel_edition=NORMALIZED, corrupt_sdist=False,
                       omit_new_schema=False, corrupt_wheel_source=False,
                       entry_points=ENTRY_POINTS, setup_cfg=SETUP_CFG,
                       generator=SETUPTOOLS, extra_manifest_entry=None, wheel_headers=DEPENDENCY_HEADERS,
                       sdist_headers=DEPENDENCY_HEADERS, egg_requirements=EGG_REQUIREMENTS,
                       wheel_edit=lambda value: value, sdist_edit=lambda value: value,
                       egg_metadata_edit=lambda value: value, metadata_newline="\n", citation=True,
                       citation_edit=lambda value: value, wheel_profile_edit=lambda value: value):
    directory.mkdir()
    dist_info = f"{DIST_ROOT}.dist-info"
    def release_metadata(version, headers):
        return f"Metadata-Version: 2.4\nName: pipinggraph\nVersion: {version}\n{PUBLIC_HEADERS}{headers}\n{README}"

    def encode_metadata(text):
        return text.replace("\n", metadata_newline).encode("utf-8")

    wheel_metadata = wheel_edit(release_metadata(wheel_edition, wheel_headers))
    sdist_metadata = sdist_edit(release_metadata(NORMALIZED, sdist_headers))
    package = repo / "src" / "pipinggraph"
    sources = [Path("__init__.py"), Path("cli.py"), SCHEMA_OLD, SCHEMA_NEW]
    sources.extend(Path(DEXPI + name) for name in (*DEXPI_ASSETS, "SOURCE.md"))
    wheel_files = {
        f"{dist_info}/METADATA": encode_metadata(wheel_metadata),
        f"{dist_info}/WHEEL": wheel_profile_edit(
            f"Wheel-Version: 1.0\nGenerator: setuptools ({generator})\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n\n"
        ).encode(),
        f"{dist_info}/entry_points.txt": entry_points.encode(),
        f"{dist_info}/top_level.txt": b"pipinggraph\n",
        f"{dist_info}/licenses/LICENSE": (repo / "LICENSE").read_bytes(),
    }
    for source in sources:
        if omit_new_schema and source == SCHEMA_NEW:
            continue
        data = (package / source).read_bytes()
        if corrupt_wheel_source and source.name == "cli.py":
            data += b"\n# source from a different revision"
        wheel_files[f"pipinggraph/{source.as_posix()}"] = data
    record_name = f"{dist_info}/RECORD"
    record = []
    for name, data in wheel_files.items():
        digest = urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
        record.append(f"{name},sha256={digest},{len(data)}")
    with ZipFile(directory / WHEEL, "w") as wheel:
        for name, data in wheel_files.items():
            wheel.writestr(name, data)
        wheel.writestr(record_name, "\n".join([*record, f"{record_name},,"]) + "\n")

    def tar_write(archive, member, data):
        record = tarfile.TarInfo(f"{DIST_ROOT}/{member}")
        record.size = len(data)
        archive.addfile(record, BytesIO(data))

    with tarfile.open(directory / SDIST, "w:gz") as sdist:
        tar_write(sdist, "PKG-INFO", encode_metadata(sdist_metadata))
        root_members = ["pyproject.toml", "LICENSE", "MANIFEST.in", "README.md"]
        if citation:
            root_members.append("CITATION.cff")
        for member in root_members:
            data = (repo / member).read_bytes()
            tar_write(sdist, member, citation_edit(data) if member == "CITATION.cff" else data)
        tar_write(sdist, "setup.cfg", setup_cfg.encode())
        generated = {
            "PKG-INFO": encode_metadata(egg_metadata_edit(sdist_metadata)),
            "SOURCES.txt": b"",
            "dependency_links.txt": b"\n",
            "entry_points.txt": ENTRY_POINTS.encode(),
            "requires.txt": egg_requirements.encode(),
            "top_level.txt": b"pipinggraph\n",
        }
        manifest_paths = [
            *root_members,
            *(f"src/pipinggraph.egg-info/{member}" for member in generated),
            *(f"src/pipinggraph/{source.as_posix()}" for source in sources),
        ]
        if extra_manifest_entry:
            manifest_paths.append(extra_manifest_entry)
        generated["SOURCES.txt"] = "\n".join(sorted(manifest_paths)).encode()
        for member, data in generated.items():
            tar_write(sdist, f"src/pipinggraph.egg-info/{member}", data)
        for source in sources:
            data = (package / source).read_bytes()
            if corrupt_sdist and source.name == "Core.xml":
                data += b"changed bytes"
            tar_write(sdist, f"src/pipinggraph/{source.as_posix()}", data)


def test_accepts_only_the_expected_named_artifacts_and_emits_their_digests(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    result = guard(repo, "artifacts", "--dist", str(directory))
    assert result.returncode == 0, result.stderr
    assert set(result.stdout.splitlines()) == {
        f"{sha256((directory / name).read_bytes()).hexdigest()}  {name}" for name in (WHEEL, SDIST)
    }


def test_rejects_an_extra_distribution(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    (directory / "other-12.4.7.tar.gz").write_bytes((directory / SDIST).read_bytes())
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "exactly one wheel and one sdist")


def test_rejects_wheel_with_wrong_inner_version_and_correct_filename(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, wheel_edition="12.4.8")
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "wheel metadata")


def test_rejects_wrong_dexpi_bytes_in_sdist_with_correct_wheel(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, corrupt_sdist=True)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "Core.xml bytes")


def test_rejects_missing_new_contract_with_legacy_contract_present(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, omit_new_schema=True)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), SCHEMA_NEW.name)


def test_rejects_diverged_wheel_source_with_matching_version(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, corrupt_wheel_source=True)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "cli.py bytes")


@pytest.mark.parametrize("path", [
    "unreviewed.pth",
    "foreign_package/__init__.py",
    "pipinggraph/schemas/unreviewed.xml",
    "../unreviewed.txt",
    "pipinggraph/./cli.py",
])
def test_wheel_refuses_unlisted_or_ambiguous_members(repo, path):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    with ZipFile(directory / WHEEL, "a") as wheel:
        wheel.writestr(path, b"# inert refusal fixture\n")
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "wheel")


def test_wheel_refuses_duplicate_admitted_path(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    with ZipFile(directory / WHEEL, "a") as wheel:
        with pytest.warns(UserWarning, match="Duplicate name"):
            wheel.writestr("pipinggraph/cli.py", wheel.read("pipinggraph/cli.py"))
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "duplicate member")


def test_wheel_refuses_symlink_under_admitted_name(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    wheel_path = directory / WHEEL
    with ZipFile(wheel_path) as wheel:
        contents = [(member, wheel.read(member)) for member in wheel.infolist()]
    with ZipFile(wheel_path, "w") as wheel:
        for member, data in contents:
            if member.filename == "pipinggraph/cli.py":
                link = ZipInfo(member.filename)
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                member = link
            wheel.writestr(member, data)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "non-regular wheel member")


@pytest.mark.parametrize("suffix", [
    "second = pipinggraph.cli:main\n",
    "PipingGraph = pipinggraph.cli:main\n",
    "\n[other_group]\nexample = pipinggraph.cli:main\n",
])
def test_wheel_refuses_extra_entry_points(repo, suffix):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, entry_points=ENTRY_POINTS + suffix)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "entry point")


def test_wheel_refuses_record_with_unlisted_path(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    wheel_path = directory / WHEEL
    with ZipFile(wheel_path) as wheel:
        contents = [(member, wheel.read(member)) for member in wheel.infolist()]
    with ZipFile(wheel_path, "w") as wheel:
        for member, data in contents:
            if member.filename.endswith(".dist-info/RECORD"):
                data += b"unreviewed.txt,,\n"
            wheel.writestr(member, data)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "wheel RECORD")


@pytest.mark.parametrize(("name", "kind"), [
    (f"{DIST_ROOT}/../unreviewed.txt", tarfile.REGTYPE),
    ("/unreviewed.txt", tarfile.REGTYPE),
    (f"{DIST_ROOT}/src/foreign_package/__init__.py", tarfile.REGTYPE),
    (f"{DIST_ROOT}/src/pipinggraph/unreviewed", tarfile.SYMTYPE),
    (f"{DIST_ROOT}/src/pipinggraph/unreviewed", tarfile.LNKTYPE),
    (f"{DIST_ROOT}/src/pipinggraph/unreviewed", tarfile.FIFOTYPE),
])
def test_sdist_refuses_outside_foreign_and_nonregular_members(repo, name, kind):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    sdist_path = directory / SDIST
    with tarfile.open(sdist_path, "r:gz") as source:
        contents = [(member, source.extractfile(member).read()) for member in source.getmembers()]
    with tarfile.open(sdist_path, "w:gz") as sdist:
        for member, data in contents:
            sdist.addfile(member, BytesIO(data))
        planted = tarfile.TarInfo(name)
        planted.type = kind
        if kind in {tarfile.SYMTYPE, tarfile.LNKTYPE}:
            planted.linkname = f"{DIST_ROOT}/LICENSE"
        sdist.addfile(planted)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "sdist")


def test_sdist_refuses_unreviewed_build_configuration(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, setup_cfg=SETUP_CFG + "\n[options]\nzip_safe = False\n")
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "sdist setup.cfg")


def test_sdist_refuses_unlisted_source_manifest_path(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, extra_manifest_entry="unreviewed.txt")
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "sdist source manifest")


def test_sdist_refuses_symlink_under_admitted_name(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory)
    sdist_path = directory / SDIST
    with tarfile.open(sdist_path, "r:gz") as source:
        contents = [(member, source.extractfile(member).read()) for member in source.getmembers()]
    with tarfile.open(sdist_path, "w:gz") as sdist:
        for member, data in contents:
            if member.name == f"{DIST_ROOT}/LICENSE":
                link = tarfile.TarInfo(member.name)
                link.type = tarfile.SYMTYPE
                link.linkname = "README.md"
                sdist.addfile(link)
            else:
                sdist.addfile(member, BytesIO(data))
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "non-regular sdist member")


def test_wheel_refuses_backend_version_different_from_manifest(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, generator="80.0.0")
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "wheel generator")


@pytest.mark.parametrize("edit", [
    lambda value: value.replace("Wheel-Version: 1.0", "Wheel-Version: =?utf-8?q?1.0?="),
    lambda value: value + "opaque payload\n",
    lambda value: value.replace("\n\n", "\nUnreviewed-Field: present\n\n"),
    lambda value: "From unreviewed\n" + value,
])
def test_refuses_syntax_outside_pinned_wheel_profile(repo, edit):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, wheel_profile_edit=edit)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "WHEEL metadata")


@pytest.mark.parametrize("archive", ["wheel", "sdist"])
@pytest.mark.parametrize(("original", "replacement", "field"), [
    ("Requires-Dist: engine-fixture==1.2.3\n", "Requires-Dist: engine-fixture==9.0\n", "Requires-Dist"),
    ("Requires-Dist: engine-fixture==1.2.3\n", "", "Requires-Dist"),
    ("", 'Requires-Dist: unlisted-fixture==1.1; sys_platform == "win32"\n', "Requires-Dist"),
    ("", "Requires-Dist: engine-fixture==1.2.3\n", "Requires-Dist"),
    ('extra == "reader"', 'extra == "other"', "Requires-Dist"),
    ('extra == "reader"', 'extra == "reader" or sys_platform == "win32"', "Requires-Dist"),
    ("Provides-Extra: reader\n", "Provides-Extra: other\n", "Provides-Extra"),
    ("", "Provides-Extra: reader\n", "Provides-Extra"),
    ("Requires-Python: >=3.12", "Requires-Python: >=3.10", "Requires-Python"),
    ("Requires-Python: >=3.12\n", "", "Requires-Python"),
    ("", "Requires-Python: >=3.12\n", "Requires-Python"),
    ("", "Dynamic: Requires-Dist\n", "Dynamic"),
])
def test_refuses_dependency_metadata_drift(repo, archive, original, replacement, field):
    directory = repo.parent / "dist"
    # The unchanged sibling remains valid. For wheel changes the fixture hashes the altered METADATA in RECORD.
    # For sdist changes it writes identical changed root and egg-info PKG-INFO, as setuptools does.
    planted = DEPENDENCY_HEADERS.replace(original, replacement, 1) if original else DEPENDENCY_HEADERS + replacement
    make_distributions(repo, directory, **{f"{archive}_headers": planted})
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), f"{archive} metadata {field}")


@pytest.mark.parametrize("edit", ["wheel_edit", "sdist_edit", "egg_metadata_edit"])
@pytest.mark.parametrize(("original", "replacement", "field"), [
    ("Apache-2.0 AND CC-BY-4.0", "Apache-2.0", "License-Expression"),
    ("License-File: LICENSE\n", "", "License-File"),
    ("Author-email: Release fixture", "Author-email: Different author", "Author-email"),
    ("Author-email: Release fixture <fixture@example.invalid>\n", "", "Author-email"),
    ("Description-Content-Type: text/markdown\n",
     "Description-Content-Type: text/markdown\nDescription-Content-Type: text/markdown\n", "Description-Content-Type"),
    ("Classifier: Programming Language :: Python :: 3.12", "Classifier: Programming Language :: Python :: 3.13", "Classifier"),
    ("/issues\n", "/pulls\n", "Project-URL"),
    ("Summary: Synthetic release fixture", "Summary: release fixture", "Summary"),
    ("UTF-8 résumé.\n", "UTF-8 résumé. \n", "README"),
])
def test_refuses_public_metadata_drift(repo, edit, original, replacement, field):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, **{edit: lambda value: value.replace(original, replacement, 1)})
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), field)


@pytest.mark.parametrize("edit", ["wheel_edit", "sdist_edit", "egg_metadata_edit"])
@pytest.mark.parametrize(("original", "replacement", "reason"), [
    ("Requires-Dist: engine-fixture==1.2.3\n",
     "Requires-Dist: =?utf-8?q?engine-fixture=3D=3D1.2.3?=\n", "Requires-Dist"),
    (f"Version: {NORMALIZED}\n", f"Version: =?utf-8?q?{NORMALIZED}?=\n", "distribution name or version"),
    ("Summary: Synthetic release fixture\n", "Summary: =?utf-8?q?Synthetic_release_fixture?=\n", "Summary"),
    ("Author-email: Release fixture <fixture@example.invalid>\n",
     "Author-email: =?utf-8?q?Release_fixture_=3Cfixture=40example=2Einvalid=3E?=\n", "Author-email"),
    ("Metadata-Version: 2.4\n", "From unreviewed\nMetadata-Version: 2.4\n", "Unix envelope"),
])
def test_refuses_message_syntax_outside_core_metadata(repo, edit, original, replacement, reason):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, **{edit: lambda value: value.replace(original, replacement, 1)})
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), reason)


def test_accepts_crlf_and_legal_folding_without_changing_readme(repo):
    directory = repo.parent / "dist"

    def fold_headers(value):
        value = value.replace("Release fixture <", "Release fixture\n <", 1)
        return value.replace("Apache-2.0 AND CC-BY-4.0", "Apache-2.0 AND\n CC-BY-4.0", 1)

    make_distributions(repo, directory, metadata_newline="\r\n", wheel_edit=fold_headers,
                       wheel_profile_edit=lambda value: value.replace("\n", "\r\n"))
    result = guard(repo, "artifacts", "--dist", str(directory))
    assert result.returncode == 0, result.stderr


def test_refuses_extra_space_in_folded_machine_header(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, wheel_edit=lambda value: value.replace(
        "Apache-2.0 AND CC-BY-4.0", "Apache-2.0 AND\n  CC-BY-4.0", 1))
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "License-Expression")


def test_sdist_refuses_absent_citation(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, citation=False)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "CITATION.cff")


def test_sdist_refuses_changed_citation(repo):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, citation_edit=lambda value: value + b"unreviewed: true\n")
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "sdist CITATION.cff differs")


def test_sdist_manifest_source_cannot_admit_another_file(repo):
    directory = repo.parent / "dist"
    (repo / "MANIFEST.in").write_bytes(b"include CITATION.cff\ninclude another.txt\n")
    make_distributions(repo, directory)
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "MANIFEST.in must include exactly CITATION.cff")


@pytest.mark.parametrize(("original", "replacement"), [
    ("engine-fixture==1.2.3\n", "engine-fixture==9.0\n"),
    ("draw-fixture==3.4\n", ""),
    ("[reader]\n", '[reader:sys_platform == "win32"]\n'),
    ("[report]\n", "[reader]\n"),
    ("[reader]\n", "unlisted-fixture==1.1\n[reader]\n"),
])
def test_refuses_egg_requirements_drift(repo, original, replacement):
    directory = repo.parent / "dist"
    make_distributions(repo, directory, egg_requirements=EGG_REQUIREMENTS.replace(original, replacement, 1))
    require_refusal(guard(repo, "artifacts", "--dist", str(directory)), "sdist egg-info/requires.txt")


@pytest.mark.parametrize(("original", "replacement", "reason"), [
    ('dependencies = ["engine-fixture==1.2.3"]', 'dynamic = ["dependencies"]', "static dependency fields"),
    ('dependencies = ["engine-fixture==1.2.3"]',
     'dependencies = ["engine-fixture==1.2.3", "engine-fixture==9.0"]', "duplicate dependency"),
    ("engine-fixture==1.2.3", "engine-fixture>=1.0", "exact numeric"),
    ("engine-fixture==1.2.3", 'engine-fixture==1.2.3; sys_platform == \\"win32\\"', "exact numeric"),
    ('requires-python = ">=3.12"', 'requires-python = ">=3.12,<4"', "requires-python"),
    ("reader =", '"reader_mode" =', "extra name"),
    ("Apache-2.0 AND CC-BY-4.0", "Apache-2.0", "project license"),
    ('readme = "README.md"', 'readme = "different.md"', "project readme"),
    ('description = "Synthetic release fixture"', 'dynamic = ["description"]', "static project metadata"),
    ('"Programming Language :: Python :: 3.12"', '"Programming Language :: Python :: 3.13"', "project classifiers"),
    ("fixture@example.invalid", "author-without-domain", "project author"),
    ("/issues", "/pulls", "project URLs"),
])
def test_refuses_unsupported_release_manifest_before_build(repo, event, original, replacement, reason):
    manifest = repo / "pyproject.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(original, replacement, 1), encoding="utf-8")
    git(repo, "add", "pyproject.toml")
    git(repo, "commit", "-qm", "Commit unsupported release requirements")
    git(repo, "tag", "-f", TAG)
    git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "HEAD"))
    require_refusal(source_guard(repo, event), reason)
