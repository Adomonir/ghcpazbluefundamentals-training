import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "cli" / "rename.py"
SPEC = importlib.util.spec_from_file_location("rename_demo", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
rename = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rename)


def test_recursive_rename_and_symbol_boundaries(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    source = nested / "globex_service.py"
    source.write_bytes(
        b"def globex_add():\r\n"
        b"    return globex_value, other_globex_value, xglobex_value\r\n"
    )
    untouched = tmp_path / "test_globex_service.txt"
    untouched.write_text("unchanged", encoding="utf-8")

    assert rename.rename_tree(tmp_path) == (1, 1, 0)
    assert not source.exists()
    assert (nested / "chroma_service.py").read_bytes() == (
        b"def chroma_add():\r\n"
        b"    return chroma_value, other_globex_value, xglobex_value\r\n"
    )
    assert untouched.exists()
    assert rename.rename_tree(tmp_path) == (0, 0, 0)


def test_excluded_directories_and_binary_content(tmp_path):
    for name in (".git", "node_modules"):
        directory = tmp_path / "nested" / name
        directory.mkdir(parents=True)
        (directory / "globex_data.txt").write_bytes(b"globex_value")
    payloads = (b"\x00globex_data", b"\xffglobex_data")
    for index, data in enumerate(payloads):
        (tmp_path / f"globex_data{index}.bin").write_bytes(data)

    assert rename.rename_tree(tmp_path) == (0, 2, 2)
    for index, data in enumerate(payloads):
        assert (tmp_path / f"chroma_data{index}.bin").read_bytes() == data
    for name in (".git", "node_modules"):
        source = tmp_path / "nested" / name / "globex_data.txt"
        assert source.read_bytes() == b"globex_value"


def test_collision_aborts_before_modifications(tmp_path):
    original = tmp_path / "globex_data.txt"
    original.write_bytes(b"globex_value")
    target = tmp_path / "chroma_data.txt"
    target.write_bytes(b"keep")

    with pytest.raises(FileExistsError, match="target exists"):
        rename.rename_tree(tmp_path)
    assert original.read_bytes() == b"globex_value"
    assert target.read_bytes() == b"keep"


def test_cli_summary_and_self_preservation(tmp_path):
    script = tmp_path / "rename.py"
    script.write_bytes(SCRIPT.read_bytes())
    (tmp_path / "globex_data.txt").write_bytes(b"globex_value")

    result = subprocess.run(
        [sys.executable, "-B", str(script), "--path", str(tmp_path)],
        capture_output=True, text=True, check=True,
    )
    assert "1 text files updated, 1 files renamed" in result.stdout
    assert (tmp_path / "chroma_data.txt").read_bytes() == b"chroma_value"
    assert script.read_bytes() == SCRIPT.read_bytes()


def snapshot(root):
    return {
        path.relative_to(root): path.read_bytes()
        for path in sorted(root.rglob("*")) if path.is_file()
    }


def test_check_dry_run_makes_no_changes(tmp_path):
    (tmp_path / "globex_service.py").write_bytes(b"def globex_add(): pass\n")
    (tmp_path / "globex_blob.bin").write_bytes(b"\x00globex_data")
    before = snapshot(tmp_path)

    assert rename.rename_tree(tmp_path, check=True) == (1, 2, 1)
    assert snapshot(tmp_path) == before
    assert not (tmp_path / "chroma_service.py").exists()

    assert rename.rename_tree(tmp_path) == (1, 2, 1)
    assert (tmp_path / "chroma_service.py").read_bytes() == b"def chroma_add(): pass\n"


def test_cli_check_flag_reports_without_modifying(tmp_path):
    (tmp_path / "globex_data.txt").write_bytes(b"globex_value")
    before = snapshot(tmp_path)

    result = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "--path", str(tmp_path), "--check"],
        capture_output=True, text=True, check=True,
    )
    assert "Would update" in result.stdout
    assert "Would rename" in result.stdout
    assert "1 text files would be updated, 1 files would be renamed" in result.stdout
    assert snapshot(tmp_path) == before


def test_check_still_detects_collisions(tmp_path):
    (tmp_path / "globex_data.txt").write_bytes(b"globex_value")
    (tmp_path / "chroma_data.txt").write_bytes(b"keep")

    with pytest.raises(FileExistsError, match="target exists"):
        rename.rename_tree(tmp_path, check=True)


def test_cli_reports_missing_root(tmp_path):
    result = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "--path", str(tmp_path / "missing")],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "error:" in result.stderr
    assert "Traceback" not in result.stderr
