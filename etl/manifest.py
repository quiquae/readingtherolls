#!/usr/bin/env python3
"""Integrity manifest for the source corpus (the system of record).

``REF/**/*.txt`` is what the whole edition is rebuilt from, yet nothing today
proves those bytes are unchanged since capture. This writes and checks a
SHA-256 manifest — ported from Galleria Borghese's ``gb/common.py:record_raw`` +
``gb/verify.py``, where it is what lets a 25 GB capture be declared preserved
byte-for-byte.

    python3 -m etl.manifest build              # -> REF/RAW_MANIFEST.sha256
    python3 -m etl.manifest verify             # recompute & compare (drift => exit 1)

The manifest is plain ``sha256sum`` format ("<hash>  <relpath>"), so
``cd REF && sha256sum -c RAW_MANIFEST.sha256`` also works. Paths are stored
relative to the corpus root and sorted, so the file is deterministic and diffs
cleanly in git.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ROOT = os.path.join(_ROOT, "REF")
MANIFEST_NAME = "RAW_MANIFEST.sha256"


def sha256_file(path: str, _bufsize: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_bufsize), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_files(root: str, suffix: str = ".txt"):
    """Yield (relpath, abspath) for every matching file under root, sorted."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            if name == MANIFEST_NAME:          # never hash the manifest itself
                continue
            if suffix and not name.endswith(suffix):
                continue
            ap = os.path.join(dirpath, name)
            yield os.path.relpath(ap, root), ap


def build_manifest(root: str, suffix: str = ".txt") -> dict[str, str]:
    return {rel: sha256_file(ap) for rel, ap in iter_files(root, suffix)}


def write_manifest(root: str, out: str | None = None, suffix: str = ".txt") -> tuple[str, int]:
    out = out or os.path.join(root, MANIFEST_NAME)
    entries = build_manifest(root, suffix)
    lines = [f"{entries[rel]}  {rel}\n" for rel in sorted(entries)]
    with open(out, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return out, len(lines)


def read_manifest(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            h, _, rel = line.partition("  ")   # sha256sum uses two spaces
            if rel:
                out[rel] = h                    # last wins (a re-fetched file re-appends)
    return out


def verify_manifest(root: str, manifest_path: str | None = None,
                    suffix: str = ".txt") -> dict[str, list[str]]:
    """Return {'ok':[...], 'changed':[...], 'missing':[...], 'extra':[...]}.

    missing/changed = a recorded file is gone or its bytes differ (integrity
    failure). extra = a file on disk not yet in the manifest (a new capture;
    reported, not a failure).
    """
    manifest_path = manifest_path or os.path.join(root, MANIFEST_NAME)
    recorded = read_manifest(manifest_path)
    on_disk = dict(iter_files(root, suffix))
    res: dict[str, list[str]] = {"ok": [], "changed": [], "missing": [], "extra": []}
    for rel, want in recorded.items():
        ap = on_disk.get(rel)
        if ap is None:
            res["missing"].append(rel)
        elif sha256_file(ap) == want:
            res["ok"].append(rel)
        else:
            res["changed"].append(rel)
    for rel in on_disk:
        if rel not in recorded:
            res["extra"].append(rel)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.manifest", description=__doc__)
    ap.add_argument("action", choices=["build", "verify"])
    ap.add_argument("--root", default=DEFAULT_ROOT, help="corpus root (default REF/)")
    ap.add_argument("--suffix", default=".txt")
    ap.add_argument("--manifest", default=None, help="manifest path (default <root>/RAW_MANIFEST.sha256)")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.root):
        print(f"root not found: {args.root}", file=sys.stderr)
        return 2

    if args.action == "build":
        out, n = write_manifest(args.root, args.manifest, args.suffix)
        print(f"wrote {n} entries -> {out}")
        return 0

    res = verify_manifest(args.root, args.manifest, args.suffix)
    print(f"ok={len(res['ok'])}  changed={len(res['changed'])}  "
          f"missing={len(res['missing'])}  extra={len(res['extra'])}")
    for rel in res["changed"][:20]:
        print(f"  CHANGED  {rel}")
    for rel in res["missing"][:20]:
        print(f"  MISSING  {rel}")
    if res["extra"]:
        print(f"  ({len(res['extra'])} new file(s) not yet in manifest — run `build` to record)")
    drift = res["changed"] or res["missing"]
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
