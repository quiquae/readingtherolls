"""SHA-256 integrity manifest for the source corpus."""
import os

from etl import manifest as M


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)


def test_build_is_sorted_and_sha256sum_compatible(tmp_path):
    root = tmp_path / "corpus"
    _write(str(root / "b" / "second.txt"), "beta")
    _write(str(root / "a" / "first.txt"), "alpha")
    out, n = M.write_manifest(str(root))
    assert n == 2
    lines = open(out, encoding="utf-8").read().splitlines()
    # sorted by relpath; each line is "<64-hex>  <relpath>"
    assert lines[0].endswith("a/first.txt") and lines[1].endswith("b/second.txt")
    h, sep, rel = lines[0].partition("  ")
    assert len(h) == 64 and sep == "  " and rel == "a/first.txt"


def test_verify_detects_change_missing_and_extra(tmp_path):
    root = str(tmp_path / "corpus")
    _write(os.path.join(root, "keep.txt"), "one")
    _write(os.path.join(root, "gone.txt"), "two")
    M.write_manifest(root)

    # mutate one, delete one, add a new one
    _write(os.path.join(root, "keep.txt"), "one-CHANGED")
    os.remove(os.path.join(root, "gone.txt"))
    _write(os.path.join(root, "brand_new.txt"), "three")

    res = M.verify_manifest(root)
    assert "keep.txt" in res["changed"]
    assert "gone.txt" in res["missing"]
    assert "brand_new.txt" in res["extra"]
    # RAW_MANIFEST.sha256 itself is not a .txt, so it never self-includes


def test_verify_clean_roundtrip(tmp_path):
    root = str(tmp_path / "corpus")
    _write(os.path.join(root, "x.txt"), "stable bytes")
    M.write_manifest(root)
    res = M.verify_manifest(root)
    assert res["changed"] == [] and res["missing"] == []
    assert res["ok"] == ["x.txt"]
