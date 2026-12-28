"""Normalize wheel ZIP permissions before computing the release digest."""

import argparse
from pathlib import Path, PurePosixPath
import stat
import tempfile
import zipfile


def normalize(path: Path) -> None:
    if path.suffix != ".whl" or not path.is_file() or path.is_symlink():
        raise ValueError("Expected a regular wheel file")
    scratch = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as output:
            scratch = Path(output.name)
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(scratch, "w") as target:
            seen = set()
            for member in source.infolist():
                name = member.filename
                parts = PurePosixPath(name)
                if (name in seen or parts.is_absolute() or ".." in parts.parts or "\\" in name
                        or member.is_dir() or member.flag_bits & 1
                        or stat.S_IFMT(member.external_attr >> 16) not in (0, stat.S_IFREG)):
                    raise ValueError("Wheel contains an unsafe or duplicate member")
                seen.add(name)
                member.create_system = 3
                member.external_attr = (stat.S_IFREG | 0o644) << 16
                target.writestr(member, source.read(name))
        if not seen:
            raise ValueError("Wheel is empty")
        scratch.replace(path)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    normalize(parser.parse_args().wheel)
