import stat
import zipfile

import pytest

from scripts.normalize_wheel import normalize


def wheel(path, mode, name="pipinggraph/module.py"):
    member = zipfile.ZipInfo(name, (2024, 1, 1, 0, 0, 0))
    member.create_system = 3
    member.external_attr = mode << 16
    member.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, b"value = 1\n")


def test_normalization_is_mode_independent_and_idempotent(tmp_path):
    first, second = tmp_path / "first.whl", tmp_path / "second.whl"
    wheel(first, stat.S_IFREG | 0o777)
    wheel(second, stat.S_IFREG | 0o644)
    normalize(first)
    normalize(second)
    assert first.read_bytes() == second.read_bytes()
    before = first.read_bytes()
    normalize(first)
    assert first.read_bytes() == before


@pytest.mark.parametrize("name,mode", [("../escape", stat.S_IFREG | 0o644),
                                      ("link", stat.S_IFLNK | 0o777)])
def test_normalization_refuses_unsafe_members_without_changing_input(tmp_path, name, mode):
    path = tmp_path / "unsafe.whl"
    wheel(path, mode, name)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unsafe"):
        normalize(path)
    assert path.read_bytes() == before
