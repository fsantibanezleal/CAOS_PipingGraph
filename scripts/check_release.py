"""Verify release inputs, distributions and an isolated installation before upload."""

import argparse
import ast
from base64 import urlsafe_b64encode
from collections import Counter
import configparser
import csv
from dataclasses import dataclass
from email import message_from_bytes, policy
from email.errors import HeaderParseError
from email.headerregistry import Address
from hashlib import file_digest, sha256
from importlib import metadata, resources
from io import StringIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import sysconfig
import tarfile
import tomllib
import zipfile


PROJECT = "pipinggraph"
REPOSITORY = "fsantibanezleal/CAOS_PipingGraph"
ENTRY_POINT = "pipinggraph.cli:main"
DISPLAY_VERSION = r"(?:0|[1-9][0-9]*)\.[0-9]{2}\.[0-9]{3}"
DEXPI = "schemas/dexpi"
DEXPI_ASSETS = ("DEXPI_XML_Schema.xsd", "Builtin.xml", "Core.xml", "Plant.xml")
WHEEL_DIST_INFO = ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt", "licenses/LICENSE")
SDIST_ROOT_FILES = ("CITATION.cff", "LICENSE", "MANIFEST.in", "README.md", "pyproject.toml")
SDIST_EGG_INFO = ("PKG-INFO", "SOURCES.txt", "dependency_links.txt", "entry_points.txt", "requires.txt",
                  "top_level.txt")
NORMALIZED_NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
RELEASE_NUMBER = r"(?:0|[1-9][0-9]*)"
EXACT_DEPENDENCY = re.compile(rf"({NORMALIZED_NAME})=={RELEASE_NUMBER}(?:\.{RELEASE_NUMBER})*")
PYTHON_BOUND = re.compile(rf">={RELEASE_NUMBER}\.{RELEASE_NUMBER}(?:\.{RELEASE_NUMBER})?")
LICENSE_EXPRESSION = "Apache-2.0 AND CC-BY-4.0"
CLASSIFIERS = {"Programming Language :: Python :: 3", "Programming Language :: Python :: 3.12",
               "Topic :: Scientific/Engineering"}
PROJECT_FIELDS = {"name", "version", "description", "readme", "requires-python", "license", "authors",
                  "classifiers", "dependencies", "optional-dependencies", "scripts", "urls"}


class AdmissionError(ValueError):
    """The release lacks a required piece of matching evidence."""


@dataclass(frozen=True)
class DependencyProfile:
    requires_python: str
    core: tuple[str, ...]
    extras: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class MetadataProfile:
    dependencies: DependencyProfile
    headers: dict[str, list[str]]
    readme: bytes


def require(condition, message):
    if not condition:
        raise AdmissionError(message)


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    require(result.returncode == 0, f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def release_project(repo):
    return tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def pinned_dependencies(requirements, scope):
    require(isinstance(requirements, list), f"{scope} dependencies must be a static list")
    names = set()
    for requirement in requirements:
        match = EXACT_DEPENDENCY.fullmatch(requirement) if isinstance(requirement, str) else None
        require(match, f"{scope} dependencies must be canonical registry names with an exact numeric pin")
        name = match[1]
        require(name not in names, f"{scope} has a duplicate dependency: {name}")
        names.add(name)
    return tuple(requirements)


def dependency_profile(project):
    dynamic = project.get("dynamic", [])
    dependency_fields = {"dependencies", "optional-dependencies", "requires-python"}
    require(isinstance(dynamic, list) and dependency_fields.isdisjoint(dynamic),
            "release requires static dependency fields in pyproject.toml")
    python = project.get("requires-python")
    require(isinstance(python, str) and PYTHON_BOUND.fullmatch(python),
            "release requires-python must have a static >=major.minor[.patch] bound")
    core = pinned_dependencies(project.get("dependencies", []), "core")
    groups = project.get("optional-dependencies", {})
    require(isinstance(groups, dict), "release extras must be a static table")
    extras = {}
    for group, requirements in groups.items():
        require(re.fullmatch(NORMALIZED_NAME, group), f"extra name must be canonical: {group!r}")
        extras[group] = pinned_dependencies(requirements, f"extra {group!r}")
        require(extras[group], f"extra {group!r} must declare at least one pinned dependency")
    return DependencyProfile(python, core, extras)


def text_newlines(raw, label):
    normalized = raw.replace(b"\r\n", b"\n")
    require(b"\r" not in normalized, f"{label} contains a bare carriage return")
    normalized.decode("utf-8")
    return normalized


def header_text(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def metadata_profile(repo, display):
    project = release_project(repo)
    dependencies = dependency_profile(project)
    require(project.keys() == PROJECT_FIELDS, "unsupported or missing static project metadata fields")
    require(project["license"] == LICENSE_EXPRESSION, "project license must cover source and bundled DEXPI assets")
    require(project["readme"] == "README.md", "project readme must be the canonical Markdown README.md")
    require(header_text(project["description"]), "project description must be a nonempty header line")
    classifiers = project["classifiers"]
    require(isinstance(classifiers, list) and all(isinstance(value, str) for value in classifiers)
            and len(classifiers) == len(CLASSIFIERS) and set(classifiers) == CLASSIFIERS,
            "project classifiers differ from the reviewed Python and scientific profile")

    authors = project["authors"]
    require(isinstance(authors, list) and len(authors) == 1 and isinstance(authors[0], dict)
            and authors[0].keys() == {"name", "email"} and all(header_text(value) for value in authors[0].values()),
            "project must declare one static author name and email")
    try:
        author = Address(display_name=authors[0]["name"], addr_spec=authors[0]["email"])
    except (HeaderParseError, ValueError) as exc:
        raise AdmissionError("project author must have a valid email address") from exc
    require(bool(author.domain), "project author must have an email address with a domain")

    repository = f"https://github.com/{REPOSITORY}"
    urls = project["urls"]
    require(urls == {"Repository": repository, "Documentation": f"{repository}/tree/v{display}/docs",
                     "Issues": f"{repository}/issues", "Releases": f"{repository}/releases"},
            "project URLs must identify the reviewed repository and its versioned documentation")
    readme = text_newlines((repo / "README.md").read_bytes(), "README.md")
    require(bool(readme.strip()), "README.md is empty")
    manifest = text_newlines((repo / "MANIFEST.in").read_bytes(), "MANIFEST.in")
    require(manifest == b"include CITATION.cff\n", "MANIFEST.in must include exactly CITATION.cff")
    require(bool(text_newlines((repo / "CITATION.cff").read_bytes(), "CITATION.cff").strip()),
            "CITATION.cff is empty")
    headers = {
        "Metadata-Version": ["2.4"],
        "Summary": [project["description"]],
        "Author-email": [str(author)],
        "License-Expression": [project["license"]],
        "License-File": ["LICENSE"],
        "Classifier": classifiers,
        "Project-URL": [f"{label}, {url}" for label, url in urls.items()],
        "Description-Content-Type": ["text/markdown"],
        "Dynamic": ["license-file"],
    }
    return MetadataProfile(dependencies, headers, readme)


def release_versions(repo):
    display = (repo / "VERSION").read_text(encoding="ascii").strip()
    require(re.fullmatch(DISPLAY_VERSION, display), "VERSION must have display format X.XX.XXX")
    normalized = ".".join(str(int(component)) for component in display.split("."))
    project = release_project(repo)
    require(project.get("name") == PROJECT, f"project name must be {PROJECT}")
    require(project.get("version") == normalized, "project version does not match normalized VERSION")
    require(project.get("scripts") == {PROJECT: ENTRY_POINT}, "project console entry point differs")
    module = ast.parse((repo / "src" / PROJECT / "__init__.py").read_bytes())
    assignments = [
        node.value for node in module.body
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        )
    ]
    require(len(assignments) == 1 and isinstance(assignments[0], ast.Constant)
            and assignments[0].value == display, "import version does not match padded VERSION")
    headers = re.findall(
        rf"^## \[({DISPLAY_VERSION})\] - [0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}\s*$",
        (repo / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE,
    )
    require(headers and headers[0] == display, "latest released changelog entry does not match VERSION")
    return display, normalized


def check_source(repo, event, ref, sha):
    event_data = json.loads(event.read_text(encoding="utf-8"))
    release = event_data["release"]
    repository = event_data["repository"]
    require(repository.get("full_name") == REPOSITORY and repository.get("private") is False,
            "expected the designated public repository")
    require(event_data.get("action") == "published"
            and release.get("draft") is False and release.get("prerelease") is False,
            "expected a stable published release")
    display, _ = release_versions(repo)
    metadata_profile(repo, display)
    tag = f"v{display}"
    require(release.get("tag_name") == tag, "release tag does not match padded VERSION")
    require(ref == f"refs/tags/{tag}", "event ref is not the exact release tag ref")
    require(re.fullmatch(r"[0-9a-f]{40}", sha), "event commit must be a full SHA")
    require(git(repo, "rev-parse", "--verify", "HEAD^{commit}") == sha
            and git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}") == sha,
            "event commit, checkout and tag do not identify the same commit")
    # The payload's target_commitish is advisory when a release uses an existing tag.
    main_history = git(repo, "rev-list", "--first-parent", "refs/remotes/origin/main")
    require(sha in main_history.splitlines(), "tagged commit is outside the first-parent history of origin/main")
    require(not git(repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"),
            "release working tree is dirty")
    print(f"Admitted {ref} at {sha}")


def dexpi_digests(notice):
    pairs = re.findall(r"^\| ([\w.]+) \| [^|]+ \| ([0-9a-f]{64}) \|\s*$", notice, re.MULTILINE)
    digests = dict(pairs)
    require(len(pairs) == len(DEXPI_ASSETS) and digests.keys() == set(DEXPI_ASSETS),
            "DEXPI SOURCE.md does not declare each reviewed digest exactly once")
    return digests


def package_files(source_package):
    sources = set(source_package.rglob("*.py"))
    sources.update((source_package / "schemas").glob("*.schema.json"))
    sources.update(source_package / DEXPI / name for name in (*DEXPI_ASSETS, "SOURCE.md"))
    return {source.relative_to(source_package).as_posix(): source for source in sources}


def check_package_data(read, package_prefix, sources):
    notice = read(f"{package_prefix}/{DEXPI}/SOURCE.md")
    for name, digest in dexpi_digests(notice.decode("utf-8")).items():
        data = read(f"{package_prefix}/{DEXPI}/{name}")
        require(sha256(data).hexdigest() == digest, f"bundled {name} bytes differ from the reviewed digest")
    for relative, source in sorted(sources.items()):
        require(read(f"{package_prefix}/{relative}") == source.read_bytes(),
                f"bundled {relative} bytes differ from the checkout")


def check_metadata(raw, version, profile, label):
    normalized = text_newlines(raw, label)
    message = message_from_bytes(normalized, policy=policy.default)
    require(message.get_unixfrom() is None, f"{label} must not contain a Unix envelope")
    require(not message.defects and not any(header.defects for _, header in message.items()),
            f"{label} contains malformed headers")
    # Email's semantic headers decode encoded words. Bind the literal Core Metadata
    # profile on disk as well, after only RFC line unfolding.
    raw_values = {}
    for field, value in message.raw_items():
        unfolded = re.sub(r"\n(?=[ \t])", "", value)
        raw_values.setdefault(field.lower(), []).append(unfolded)
    require(message.get_all("Name") == [PROJECT] and raw_values.get("name") == [PROJECT]
            and message.get_all("Version") == [version] and raw_values.get("version") == [version],
            f"{label} has the wrong distribution name or version")
    dependencies = profile.dependencies
    expected_requires = [
        *dependencies.core,
        *(f'{item}; extra == "{group}"' for group, items in dependencies.extras.items() for item in items),
    ]
    expected = {
        **profile.headers,
        "Requires-Python": [dependencies.requires_python],
        "Provides-Extra": tuple(dependencies.extras),
        "Requires-Dist": expected_requires,
    }
    for field, values in expected.items():
        expected_values = Counter(values)
        error = f"{label} {field} differs from static pyproject.toml declarations"
        require(Counter(map(str, message.get_all(field, []))) == expected_values, error)
        require(Counter(raw_values.get(field.lower(), [])) == expected_values, error)
    allowed = {field.lower() for field in expected} | {"name", "version"}
    require(all(field.lower() in allowed for field in message.keys()), f"{label} has unsupported headers")
    require(message.get_payload(decode=True) == profile.readme, f"{label} README description differs from the checkout")
    return normalized


def check_egg_requirements(raw, dependencies):
    expected = list(dependencies.core)
    for group, requirements in sorted(dependencies.extras.items()):
        expected.extend([f"[{group}]", *requirements])
    lines = raw.decode("ascii").replace("\r\n", "\n").split("\n")
    observed = [line for line in lines if line]
    require(observed == expected, "sdist egg-info/requires.txt differs from static pyproject.toml declarations")


def check_ini(raw, section, values, label):
    config = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    config.optionxform = str
    try:
        config.read_string(raw.decode("utf-8"))
    except configparser.Error as exc:
        raise AdmissionError(f"{label} is malformed: {exc}") from exc
    require(not config.defaults() and config.sections() == [section] and dict(config[section]) == values,
            f"{label} differs from the release profile")


def check_members(names, allowed, required, label):
    seen = set()
    for name in names:
        require(name not in seen, f"{label} contains duplicate member {name!r}")
        require(name in allowed, f"unexpected or unsafe {label} member {name!r}")
        seen.add(name)
    missing = required - seen
    require(not missing, f"missing {label} members: {', '.join(sorted(missing))}")


def check_wheel_record(wheel, record_name, names):
    record = csv.reader(StringIO(wheel.read(record_name).decode("utf-8"), newline=""), strict=True)
    seen = set()
    for row in record:
        require(len(row) == 3, "wheel RECORD row must have three fields")
        name, digest, size = row
        require(name in names and name not in seen, f"unexpected or duplicate wheel RECORD path {name!r}")
        seen.add(name)
        if name == record_name:
            require(not digest and not size, "wheel RECORD self-entry must omit digest and size")
        else:
            with wheel.open(name) as member:
                encoded = urlsafe_b64encode(file_digest(member, "sha256").digest()).decode("ascii").rstrip("=")
            require(digest == f"sha256={encoded}" and size == str(wheel.getinfo(name).file_size),
                    f"wheel RECORD digest or size differs for {name!r}")
    require(seen == names, "wheel RECORD does not cover exactly the wheel files")


def expected_wheel_generator(repo):
    system = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["build-system"]
    require(system.get("build-backend") == "setuptools.build_meta", "release build backend must be setuptools")
    requirements = system.get("requires", [])
    match = re.fullmatch(r"setuptools==([0-9]+\.[0-9]+\.[0-9]+)", requirements[0]) if len(requirements) == 1 else None
    require(match, "release build backend must be pinned to one exact setuptools version")
    return f"setuptools ({match[1]})"


def check_wheel(path, root, version, repo, sources, profile):
    with zipfile.ZipFile(path) as wheel:
        info = f"{root}.dist-info"
        expected = {f"{PROJECT}/{name}" for name in sources}
        expected.update(f"{info}/{name}" for name in WHEEL_DIST_INFO)
        members = wheel.infolist()
        check_members((member.orig_filename for member in members), expected, expected, "wheel")
        for member in members:
            mode = stat.S_IFMT(member.external_attr >> 16)
            require(mode in (0, stat.S_IFREG) and not (member.external_attr & 0x10) and not member.is_dir(),
                    f"non-regular wheel member {member.orig_filename!r}")
            require(not member.flag_bits & 1, f"encrypted wheel member {member.orig_filename!r}")
        check_metadata(wheel.read(f"{info}/METADATA"), version, profile, "wheel metadata")
        wheel_profile = (
            f"Wheel-Version: 1.0\nGenerator: {expected_wheel_generator(repo)}\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n\n"
        ).encode("ascii")
        require(text_newlines(wheel.read(f"{info}/WHEEL"), "WHEEL metadata") == wheel_profile,
                "WHEEL metadata or wheel generator differs from the pinned universal wheel profile")
        check_ini(wheel.read(f"{info}/entry_points.txt"), "console_scripts", {PROJECT: ENTRY_POINT},
                  "wheel entry points")
        require(wheel.read(f"{info}/top_level.txt").decode("ascii").splitlines() == [PROJECT],
                "wheel top-level package differs")
        require(wheel.read(f"{info}/licenses/LICENSE") == (repo / "LICENSE").read_bytes(),
                "wheel license differs from the checkout")
        check_package_data(wheel.read, PROJECT, sources)
        check_wheel_record(wheel, f"{info}/RECORD", expected)


def check_sdist(path, root, version, repo, sources, profile):
    with tarfile.open(path, "r:gz") as sdist:
        egg_info = f"src/{PROJECT}.egg-info"
        manifest_files = set(SDIST_ROOT_FILES)
        manifest_files.update(f"src/{PROJECT}/{name}" for name in sources)
        manifest_files.update(f"{egg_info}/{name}" for name in SDIST_EGG_INFO)
        paths = {f"{root}/{name}" for name in manifest_files | {"PKG-INFO", "setup.cfg"}}
        directories = {str(parent) for name in paths for parent in PurePosixPath(name).parents
                       if str(parent) != "."}
        members = sdist.getmembers()
        check_members((member.name for member in members), paths | directories, paths, "sdist")
        for member in members:
            if member.name in directories:
                require(member.isdir(), f"sdist directory path is not a directory: {member.name!r}")
            else:
                require(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not member.issparse(),
                        f"non-regular sdist member {member.name!r}")

        def read(name):
            with sdist.extractfile(f"{root}/{name}") as stream:
                return stream.read()

        package_metadata = check_metadata(read("PKG-INFO"), version, profile, "sdist metadata")
        generated_metadata = check_metadata(read(f"{egg_info}/PKG-INFO"), version, profile, "sdist egg-info metadata")
        require(generated_metadata == package_metadata, "sdist generated metadata differs from PKG-INFO")
        for name in SDIST_ROOT_FILES:
            require(read(name) == (repo / name).read_bytes(), f"sdist {name} differs from the checkout")
        check_ini(read("setup.cfg"), "egg_info", {"tag_build": "", "tag_date": "0"}, "sdist setup.cfg")
        check_ini(read(f"{egg_info}/entry_points.txt"), "console_scripts", {PROJECT: ENTRY_POINT},
                  "sdist entry points")
        source_list = read(f"{egg_info}/SOURCES.txt").decode("utf-8").splitlines()
        check_members(source_list, manifest_files, manifest_files, "sdist source manifest")
        require(read(f"{egg_info}/top_level.txt").decode("ascii").splitlines() == [PROJECT],
                "sdist top-level package differs")
        require(not read(f"{egg_info}/dependency_links.txt").strip(), "sdist dependency links must be empty")
        check_egg_requirements(read(f"{egg_info}/requires.txt"), profile.dependencies)
        check_package_data(read, f"src/{PROJECT}", sources)


def sha256_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_artifacts(repo, dist):
    display, version = release_versions(repo)
    prefix = f"{PROJECT}-{version}"
    wheel = dist / f"{prefix}-py3-none-any.whl"
    sdist = dist / f"{prefix}.tar.gz"
    require(set(dist.iterdir()) == {wheel, sdist}
            and all(path.is_file() and not path.is_symlink() for path in (wheel, sdist)),
            f"expected exactly one wheel and one sdist for {PROJECT} {version}")
    sources = package_files(repo / "src" / PROJECT)
    profile = metadata_profile(repo, display)
    check_wheel(wheel, prefix, version, repo, sources, profile)
    check_sdist(sdist, prefix, version, repo, sources, profile)
    for path in (wheel, sdist):
        print(f"{sha256_file(path)}  {path.name}")


def check_installed(repo, artifact):
    display, version = release_versions(repo)
    prefix = Path(sys.prefix).resolve()
    require(sys.flags.isolated and sys.prefix != sys.base_prefix
            and not Path.cwd().resolve().is_relative_to(repo),
            "installed check requires isolated Python in a fresh virtual environment outside the checkout")
    installed = metadata.distribution(PROJECT)
    metadata_path = f"{PROJECT}-{version}.dist-info/METADATA"
    entries = [file for file in installed.files or () if file.as_posix() == metadata_path]
    require(len(entries) == 1, "installed distribution metadata is missing or duplicated in RECORD")
    check_metadata(installed.locate_file(entries[0]).read_bytes(), version,
                   metadata_profile(repo, display), "installed metadata")
    import pipinggraph
    from pipinggraph.exports import validate_dexpi_xml

    require(Path(pipinggraph.__file__).resolve().is_relative_to(prefix),
            "pipinggraph must be imported from the release virtual environment")
    require(pipinggraph.__version__ == display, "installed import version does not match padded VERSION")
    origin = json.loads(installed.read_text("direct_url.json") or "{}")
    archive = origin.get("archive_info", {})
    archive_sha256 = sha256_file(artifact)
    require(archive.get("hashes", {}).get("sha256") == archive_sha256,
            "installed distribution does not report the checked archive digest")

    scripts = Path(sysconfig.get_path("scripts"))
    console = scripts / ("pipinggraph.exe" if os.name == "nt" else PROJECT)
    env = {key: val for key, val in os.environ.items() if key not in {"PYTHONHOME", "PYTHONPATH"}}
    cli = subprocess.run([str(console), "--version"], capture_output=True, text=True, env=env)
    require(cli.returncode == 0 and cli.stdout.strip() == f"{PROJECT} {display}",
            "installed console entry point does not report padded VERSION")
    package = resources.files(PROJECT)
    schemas = sorted((repo / "src" / PROJECT / "schemas").glob("*.schema.json"))
    for schema in schemas:
        require(package.joinpath("schemas", schema.name).read_bytes() == schema.read_bytes(),
                f"installed {schema.name} bytes differ from the checkout")
    dexpi = package.joinpath(*DEXPI.split("/"))
    digests = dexpi_digests(dexpi.joinpath("SOURCE.md").read_text(encoding="utf-8"))
    for name, digest in digests.items():
        require(sha256(dexpi.joinpath(name).read_bytes()).hexdigest() == digest,
                f"installed {name} bytes differ from the reviewed digest")
    invalid = validate_dexpi_xml(b"<not-dexpi/>")
    require(invalid["xsd_ok"] is False and invalid["schema_sha256"] == digests["DEXPI_XML_Schema.xsd"],
            "installed validator did not load the pinned DEXPI schema and reject invalid XML")
    print(f"{cli.stdout.strip()} | installed {artifact.name} | SHA-256 {archive_sha256}")
    print(f"Loaded {len(digests)} DEXPI resources | XSD SHA-256 {invalid['schema_sha256']}")
    print("Verified installed JSON schemas: " + ", ".join(schema.name for schema in schemas))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    source = commands.add_parser("source", help="match the release event with a clean source checkout")
    source.add_argument("--repo", type=Path, required=True)
    source.add_argument("--event", type=Path, required=True)
    source.add_argument("--ref", required=True)
    source.add_argument("--sha", required=True)
    artifacts = commands.add_parser("artifacts", help="verify sdist and wheel and emit SHA-256 checksums")
    artifacts.add_argument("--repo", type=Path, required=True)
    artifacts.add_argument("--dist", type=Path, required=True)
    installed = commands.add_parser("installed", help="exercise the installed distribution in a clean venv")
    installed.add_argument("--repo", type=Path, required=True)
    archive = installed.add_mutually_exclusive_group(required=True)
    archive.add_argument("--wheel", type=Path)
    archive.add_argument("--sdist", type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve()
    try:
        if args.command == "source":
            check_source(repo, args.event, args.ref, args.sha)
        elif args.command == "artifacts":
            check_artifacts(repo, args.dist)
        else:
            check_installed(repo, args.wheel or args.sdist)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, SyntaxError,
            csv.Error, zipfile.BadZipFile, tarfile.TarError) as exc:
        parser.exit(1, f"Release admission refused: {exc}\n")


if __name__ == "__main__":
    main()
