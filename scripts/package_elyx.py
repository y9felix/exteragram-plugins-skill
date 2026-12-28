#!/usr/bin/env python3
"""Package an unpacked Elyx plugin directory into a validated .elyx archive.

Features:
  - Runs validate_plugin.validate_elyx_dir() before writing the archive.
  - Emits explicit ZIP directory entries (e.g. 'assets/', 'wheels/', 'strings/')
    required by elyxcore/_plugin.py archive validation.
  - Excludes development clutter (.git, __pycache__, .pytest_cache, .DS_Store, etc.).
  - Re-validates the generated .elyx archive before returning success.
"""

from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path
from typing import List, Set

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import validate_plugin  # noqa: E402

EXCLUDED_DIRS = {
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".mypy_cache",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
}
EXCLUDED_FILES = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
}


def package_elyx(
    source_dir: Path,
    output_path: Path | None = None,
    *,
    force: bool = False,
) -> tuple[int, Path | None, List[validate_plugin.Finding]]:
    source_dir = source_dir.resolve()
    if not source_dir.is_dir():
        return 1, None, [validate_plugin.Finding("ERROR", 0, f"Source directory not found: {source_dir}")]

    findings, metadata = validate_plugin.validate_elyx_dir(source_dir)
    errors = [f for f in findings if f.severity == "ERROR"]
    if errors and not force:
        return 1, None, findings

    plugin_id = metadata.get("id") if isinstance(metadata.get("id"), str) and metadata.get("id") else source_dir.name
    target = (output_path if output_path is not None else source_dir.parent / f"{plugin_id}.elyx").resolve()
    target.parent.mkdir(parents=True, exist_ok=True)

    dir_entries: Set[str] = set()
    file_entries: List[tuple[str, Path]] = []

    for dirpath, dirnames, filenames in os.walk(source_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
        current = Path(dirpath)
        rel_dir = current.relative_to(source_dir).as_posix()
        if rel_dir != ".":
            dir_entries.add(rel_dir.rstrip("/") + "/")

        for fname in sorted(filenames):
            if fname in EXCLUDED_FILES:
                continue
            full_path = current / fname
            if full_path.resolve() == target:
                continue
            rel_file = full_path.relative_to(source_dir).as_posix()
            file_entries.append((rel_file, full_path))

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for d in sorted(dir_entries):
            zinfo = zipfile.ZipInfo(d)
            zinfo.external_attr = (0o755 << 16) | 0x10
            zf.writestr(zinfo, b"")
        for rel_file, full_path in sorted(file_entries, key=lambda item: item[0]):
            zf.write(full_path, rel_file)

    post_findings, _ = validate_plugin.validate_elyx_archive(target)
    post_errors = [f for f in post_findings if f.severity == "ERROR"]
    if post_errors and not force:
        target.unlink(missing_ok=True)
        return 1, None, post_findings

    return 0, target, post_findings


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate and package an unpacked Elyx plugin directory into a .elyx archive."
    )
    parser.add_argument("source_dir", type=Path, help="Path to the unpacked Elyx plugin directory")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output .elyx file path")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Write the archive even when validation reports ERROR findings",
    )
    args = parser.parse_args(argv)

    code, target, findings = package_elyx(args.source_dir, args.output, force=args.force)
    for f in findings:
        loc = f"{f.file}:L{f.line}" if f.file and f.line else (f.file or (f"L{f.line}" if f.line else "-"))
        print(f"[{f.severity}] ({loc}) {f.message}")

    if code != 0 or target is None:
        print("Packaging aborted due to validation errors.", file=sys.stderr)
        return 1

    size_bytes = target.stat().st_size
    print(f"Built {target} ({size_bytes} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
