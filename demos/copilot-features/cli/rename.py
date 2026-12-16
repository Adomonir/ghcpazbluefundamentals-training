#!/usr/bin/env python3
"""Rename globex_ file and symbol prefixes to chroma_ in a directory tree."""

import argparse
import os
from pathlib import Path
import re
import sys


SOURCE_PREFIX = "globex_"
TARGET_PREFIX = "chroma_"
SYMBOL_PATTERN = re.compile(r"\b" + re.escape(SOURCE_PREFIX))
SKIP_DIRECTORIES = {".git", "node_modules"}


def rename_tree(root: Path, check: bool = False) -> tuple[int, int, int]:
    """Return counts of updated text files, renamed files, and skipped files.

    With check=True, report what would change without modifying anything.
    """
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")
    if root.name in SKIP_DIRECTORIES:
        raise ValueError(f"Excluded directory: {root}")

    script = Path(__file__).resolve()
    files: list[Path] = []
    skipped = 0

    def walk_error(error: OSError) -> None:
        raise error

    for directory, directories, filenames in os.walk(root, onerror=walk_error):
        directories[:] = sorted(
            name for name in directories
            if name not in SKIP_DIRECTORIES
            and not (Path(directory) / name).is_symlink()
        )
        for name in sorted(filenames):
            path = Path(directory) / name
            if path.is_symlink() or path.resolve() == script:
                skipped += 1
                continue
            files.append(path)

    renames = {
        path: path.with_name(TARGET_PREFIX + path.name[len(SOURCE_PREFIX):])
        for path in files if path.name.startswith(SOURCE_PREFIX)
    }
    for source, target in renames.items():
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Cannot rename {source}: target exists: {target}")

    updated = 0
    for path in files:
        data = path.read_bytes()
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is None or b"\0" in data:
            skipped += 1
            print(f"Skipped binary/non-UTF-8 content: {path}")
            continue
        replaced = SYMBOL_PATTERN.sub(TARGET_PREFIX, text)
        if replaced != text:
            if not check:
                path.write_bytes(replaced.encode("utf-8"))
            updated += 1
            print(f"{'Would update' if check else 'Updated'}: {path}")

    for source, target in renames.items():
        if not check:
            source.rename(target)
        print(f"{'Would rename' if check else 'Renamed'}: {source} -> {target}")

    return updated, len(renames), skipped


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=Path("."),
                        help="Directory to process (default: current directory)")
    parser.add_argument("--check", action="store_true",
                        help="Dry run: report changes without modifying files")
    args = parser.parse_args()
    try:
        updated, renamed, skipped = rename_tree(args.path, args.check)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: error: {exc}\n")
    verb = "would be " if args.check else ""
    print(
        f"Summary: {updated} text files {verb}updated, {renamed} files {verb}renamed, "
        f"{skipped} content updates/files skipped."
    )


if __name__ == "__main__":
    main()
