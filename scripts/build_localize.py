#!/usr/bin/env python3
"""Build a Localized archive with JP_ prefixed filenames under Localize/cn/."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PREFIX = "JP_"
SOURCE_RELATIVE = Path("LimbusCompany_Data") / "Lang" / "LLC_zh-CN"
ARCHIVE_NAME_RE = re.compile(r"^LimbusLocalize_(?P<version>.+)\.zip$", re.IGNORECASE)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Add JP_ to every LLC_zh-CN filename and package it under Localize/cn/."
    )
    parser.add_argument("--source", type=Path, help="Extracted LLC_zh-CN directory or localization zip")
    parser.add_argument("--archive", type=Path, help="LimbusLocalize_<version>.zip to extract and process")
    parser.add_argument("--version", help="Release version, inferred from the archive name when omitted")
    parser.add_argument("--output", type=Path, help="Output zip path (default: 汉化<version>.zip)")
    return parser.parse_args()


def infer_version(archive: Path | None) -> str | None:
    if archive is None:
        return None
    match = ARCHIVE_NAME_RE.match(archive.name)
    return match.group("version") if match else None


def safe_extract(archive: Path, destination: Path) -> None:
    destination = destination.resolve()
    with zipfile.ZipFile(archive) as source_zip:
        for member in source_zip.infolist():
            target = (destination / member.filename).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"Unsafe path in archive: {member.filename}")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with source_zip.open(member) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def find_source(root: Path) -> Path:
    root = root.resolve()
    if root.is_dir() and root.name == "LLC_zh-CN":
        return root

    candidate = root / SOURCE_RELATIVE
    if candidate.is_dir():
        return candidate

    matches = [path for path in root.rglob("LLC_zh-CN") if path.is_dir()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(f"LLC_zh-CN was not found under {root}")
    raise RuntimeError(f"Multiple LLC_zh-CN directories found under {root}: {matches}")


def source_files(source: Path) -> list[Path]:
    files = sorted(path for path in source.rglob("*") if path.is_file())
    if not files:
        raise RuntimeError(f"No files found in {source}")
    return files


def prefixed_relative_path(relative_path: Path) -> PurePosixPath:
    filename = relative_path.name
    if not filename.startswith(PREFIX):
        filename = f"{PREFIX}{filename}"
    return PurePosixPath("Localize", "cn", *relative_path.parent.parts, filename)


def verify_archive(archive: Path, expected_files: list[Path], source: Path) -> None:
    expected_names = [prefixed_relative_path(path.relative_to(source)).as_posix() for path in expected_files]
    expected_sizes = {name: path.stat().st_size for name, path in zip(expected_names, expected_files)}

    with zipfile.ZipFile(archive) as built_zip:
        names = [info.filename for info in built_zip.infolist() if not info.is_dir()]
        if len(names) != len(expected_files):
            raise RuntimeError(f"Expected {len(expected_files)} files, found {len(names)} in {archive}")
        if set(names) != set(expected_names):
            missing = sorted(set(expected_names) - set(names))
            extra = sorted(set(names) - set(expected_names))
            raise RuntimeError(f"Archive paths do not match source files. Missing={missing}, extra={extra}")
        for info in built_zip.infolist():
            if info.is_dir():
                continue
            parts = PurePosixPath(info.filename).parts
            if parts[:2] != ("Localize", "cn") or not parts[-1].startswith(PREFIX):
                raise RuntimeError(f"Invalid archive path: {info.filename}")
            if info.file_size != expected_sizes[info.filename]:
                raise RuntimeError(f"Size mismatch for {info.filename}")


def main() -> int:
    args = parse_args()
    archive = args.archive.resolve() if args.archive else None
    source_arg = args.source.resolve() if args.source else None
    version = args.version or infer_version(archive)

    if source_arg is None and SOURCE_RELATIVE.is_dir():
        source = find_source(Path.cwd())
    elif source_arg is not None and source_arg.is_dir():
        source = find_source(source_arg)
    else:
        if archive is None:
            archive = source_arg
        if archive is None or not archive.is_file():
            raise FileNotFoundError("Provide --source or --archive")
        if version is None:
            version = infer_version(archive)
        with tempfile.TemporaryDirectory(prefix="limbus-localize-") as temp_dir:
            safe_extract(archive, Path(temp_dir))
            source = find_source(Path(temp_dir))
            return build_and_verify(source, version, args.output)

    return build_and_verify(source, version, args.output)


def build_and_verify(source: Path, version: str | None, output_arg: Path | None) -> int:
    if not version:
        raise ValueError("--version is required because it could not be inferred from the archive name")
    output = (output_arg or Path(f"汉化{version}.zip")).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    files = source_files(source)
    temporary_output = output.with_name(f".{output.name}.tmp")
    try:
        with zipfile.ZipFile(
            temporary_output, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as output_zip:
            for file_path in files:
                relative_path = file_path.relative_to(source)
                output_zip.write(file_path, prefixed_relative_path(relative_path).as_posix())

        verify_archive(temporary_output, files, source)
        os.replace(temporary_output, output)
    finally:
        temporary_output.unlink(missing_ok=True)

    print(f"Source: {source}")
    print(f"Files:  {len(files)}")
    print(f"Output: {output}")
    print("Layout: Localize/cn/<subdirectories>/JP_<filename>")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)