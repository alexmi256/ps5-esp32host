#!/usr/bin/env python3
"""Verify the packaged ESP32-S3 firmware image, locks, and staged ElNino files.

CI runs this after ``tools/package.py``. It checks the flashable image size and
checksum, the archive member list, that the payload lock matches the staged
manifest, and that the ElNino lock, manifest entries, and staged site files all
agree on the same commit, file set, sizes, and hashes.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
IMAGE_NAME = "ps5-host-n16r8.bin"
IMAGE_SIZE = 16 * 1024 * 1024
ZIP_NAME = "ps5-host-n16r8.zip"
ZIP_MEMBERS = (
    IMAGE_NAME,
    "SHA256SUMS",
    "flash.py",
    "build-manifest.json",
    "FLASHING.md",
    "payloads.lock.json",
    "elnino.lock.json",
)
REQUIRED_ELNINO_FILES = (
    "index.html",
    "styles.css",
    "elfldr.elf",
    "src/native/boot.fast.js",
    "src/webkit/arw.js",
    "src/firmware/supported.js",
    "src/firmware/offsets/14.40.js",
    "src/firmware/calibration/14.40.js",
    "src/firmware/offsets/14.42.js",
    "src/firmware/calibration/14.42.js",
    "src/payload-sender.js",
)
REQUIRED_ELNINO_OVERLAY_FILES = (
    "elnino/src/payload-sender.js",
)
EXCLUDED_ELNINO_FILES = (
    "project-logo.png",
    "README.md",
    "LICENSE",
    "payloads/pldmgr_v0.6.6.elf",
    "src/native/boot.js",
    "src/native/boot.original.js",
    "src/poc/payload.js",
    "tools/host.js",
    "start.sh",
    "certs/localhost.pem",
)
VARIANTS = ("full", "noshadowmount")
SHADOWMOUNT_FILE = "shadowmountplus.elf"
REQUIRED_PAYLOAD_FILES = {
    "full": ("kstuff.elf", SHADOWMOUNT_FILE),
    "noshadowmount": ("kstuff.elf",),
}
FORBIDDEN_PAYLOAD_FILES = {
    "full": (),
    "noshadowmount": (SHADOWMOUNT_FILE,),
}
EXPECTED_AUTO_PAYLOADS = {
    "full": ["kstuff.elf", SHADOWMOUNT_FILE],
    "noshadowmount": ["kstuff.elf"],
}
ELNINO_AUTO_PAYLOADS_PREFIX = "const ELNINO_AUTO_PAYLOADS = "


class PackageVerificationError(Exception):
    """Raised when a package fails a verification check."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PackageVerificationError(message)


def read_json(path: Path, label: str):
    require(path.is_file(), f"missing {label}: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise PackageVerificationError(f"invalid JSON in {label} {path}: {error}") from error


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_image(dist: Path) -> None:
    image = dist / IMAGE_NAME
    require(image.is_file(), f"missing firmware image: {image}")
    size = image.stat().st_size
    require(size == IMAGE_SIZE,
            f"{image} is {size} bytes, expected {IMAGE_SIZE}")
    digest = sha256(image.read_bytes())

    sums_file = dist / "SHA256SUMS"
    require(sums_file.is_file(), f"missing checksum file: {sums_file}")
    checksums = {}
    for line_number, line in enumerate(
            sums_file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split(None, 1)
        require(len(fields) == 2, f"malformed SHA256SUMS line {line_number}: {line!r}")
        checksum, name = fields
        checksums[name.lstrip("*")] = checksum
    require(IMAGE_NAME in checksums, f"SHA256SUMS does not list {IMAGE_NAME}")
    require(checksums[IMAGE_NAME] == digest,
            f"SHA256SUMS mismatch for {IMAGE_NAME}: "
            f"recorded {checksums[IMAGE_NAME]}, actual {digest}")


def check_zip(dist: Path) -> None:
    archive_path = dist / ZIP_NAME
    require(archive_path.is_file(), f"missing package archive: {archive_path}")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = sorted(archive.namelist())
    except zipfile.BadZipFile as error:
        raise PackageVerificationError(f"invalid zip archive {archive_path}: {error}") from error
    expected = sorted(ZIP_MEMBERS)
    require(names == expected,
            f"zip members differ: expected {expected}, got {names}")


def check_auto_payloads(overlay: bytes, variant: str) -> None:
    try:
        text = overlay.decode("utf-8")
    except UnicodeDecodeError as error:
        raise PackageVerificationError(
            f"staged ElNino overlay is not UTF-8: {error}"
        ) from error
    matches = [line.strip() for line in text.splitlines()
               if line.strip().startswith(ELNINO_AUTO_PAYLOADS_PREFIX)]
    require(len(matches) == 1,
            "staged ElNino overlay must contain exactly one "
            "ELNINO_AUTO_PAYLOADS line")
    line = matches[0]
    require(line.endswith(";"),
            "staged ElNino overlay ELNINO_AUTO_PAYLOADS line must end with ';'")
    literal = line[len(ELNINO_AUTO_PAYLOADS_PREFIX):-1].strip()
    try:
        parsed = ast.literal_eval(literal)
    except (SyntaxError, ValueError) as error:
        raise PackageVerificationError(
            f"staged ElNino overlay has an invalid ELNINO_AUTO_PAYLOADS list: {line!r}"
        ) from error
    require(isinstance(parsed, list)
            and all(isinstance(name, str) for name in parsed),
            f"staged ElNino overlay ELNINO_AUTO_PAYLOADS is not a string list: {line!r}")
    expected = EXPECTED_AUTO_PAYLOADS[variant]
    require(parsed == expected,
            f"{variant} variant ElNino auto payloads {parsed!r} do not match "
            f"expected {expected!r}")
    if variant == "noshadowmount":
        require(SHADOWMOUNT_FILE not in text,
                "noshadowmount variant staged ElNino overlay still references "
                f"{SHADOWMOUNT_FILE}")


def verify(project: Path | None = None, variant: str = "full") -> None:
    require(variant in VARIANTS,
            f"unknown firmware variant {variant!r}; expected one of {VARIANTS}")
    project = PROJECT if project is None else Path(project)
    dist = project / "dist"
    site = project / "site"

    check_image(dist)
    check_zip(dist)

    lock = read_json(dist / "payloads.lock.json", "payloads lock")
    manifest = read_json(dist / "build-manifest.json", "build manifest")
    require(isinstance(manifest, list), "build-manifest.json must contain a list")
    staged = {entry["path"]: entry for entry in manifest}
    payload_entries = lock.get("payloads", [])
    require(isinstance(payload_entries, list),
            "payloads.lock.json must contain a payloads list")
    for entry in payload_entries:
        require(isinstance(entry, dict) and isinstance(entry.get("file"), str),
                "payloads.lock.json contains a malformed payloads entry")
    locked_names = {entry["file"] for entry in payload_entries}
    for required in REQUIRED_PAYLOAD_FILES[variant]:
        require(required in locked_names,
                f"payloads.lock.json is missing required payload {required} "
                f"for variant {variant}")
    for forbidden in FORBIDDEN_PAYLOAD_FILES[variant]:
        require(forbidden not in locked_names,
                f"payloads.lock.json must not include {forbidden} "
                f"for variant {variant}")
    for entry in payload_entries:
        path = "payloads/" + entry["file"]
        require(path in staged, f"payload {path} is missing from build-manifest.json")
        require(staged[path]["sha256"] == entry["sha256"],
                f"payload {path} sha256 does not match payloads.lock.json")
    for required in REQUIRED_PAYLOAD_FILES[variant]:
        path = "payloads/" + required
        require(path in staged, f"payload {path} is missing from build-manifest.json")
        require((site / path).is_file(), f"missing staged payload file: {path}")
    for forbidden in FORBIDDEN_PAYLOAD_FILES[variant]:
        path = "payloads/" + forbidden
        require(path not in staged,
                f"build-manifest.json must not include {path} for variant {variant}")
        require(not (site / path).exists(),
                f"staged site must not include {path} for variant {variant}")

    elnino_commit = lock.get("elnino_commit", "")
    require(isinstance(elnino_commit, str) and len(elnino_commit) == 40
            and all(char in "0123456789abcdef" for char in elnino_commit),
            f"invalid elnino_commit in payloads.lock.json: {elnino_commit!r}")
    elnino_lock = read_json(dist / "elnino.lock.json", "ElNino lock")
    require(elnino_lock.get("commit") == elnino_commit,
            f"ElNino lock commit {elnino_lock.get('commit')!r} does not match "
            f"payloads.lock.json {elnino_commit!r}")

    elnino_files = {entry["path"]: entry for entry in elnino_lock.get("files", [])}
    require(len(elnino_files) > 0, "elnino.lock.json lists no ElNino files")

    overlay_list = elnino_lock.get("overlay_files")
    require(isinstance(overlay_list, list),
            "elnino.lock.json must contain an overlay_files list")
    overlay_files = {}
    for entry in overlay_list:
        require(isinstance(entry, dict) and isinstance(entry.get("path"), str),
                "elnino.lock.json contains a malformed overlay_files entry")
        path = entry["path"]
        require(path in elnino_files,
                f"overlay file {path} is missing from elnino.lock.json files")
        locked = elnino_files[path]
        require(entry.get("bytes") == locked["bytes"]
                and entry.get("sha256") == locked["sha256"],
                f"{path}: overlay_files entry does not match elnino.lock.json files")
        overlay_files[path] = entry
    for required in REQUIRED_ELNINO_OVERLAY_FILES:
        require(required in overlay_files,
                f"missing required overlay file in elnino.lock.json: {required}")

    staged_elnino = {path: entry for path, entry in staged.items()
                     if path.startswith("elnino/")}
    missing_staged = sorted(set(elnino_files) - set(staged_elnino))
    extra_staged = sorted(set(staged_elnino) - set(elnino_files))
    require(not missing_staged and not extra_staged,
            "ElNino files in build-manifest.json differ from elnino.lock.json "
            f"(missing: {missing_staged}, extra: {extra_staged})")

    elnino_site = site / "elnino"
    require(elnino_site.is_dir(), f"missing staged ElNino directory: {elnino_site}")
    on_disk = {path.relative_to(site).as_posix() for path in elnino_site.rglob("*")
               if path.is_file()}
    missing_disk = sorted(set(elnino_files) - on_disk)
    extra_disk = sorted(on_disk - set(elnino_files))
    require(not missing_disk and not extra_disk,
            "staged site/elnino files differ from elnino.lock.json "
            f"(missing: {missing_disk}, extra: {extra_disk})")

    for path, entry in sorted(elnino_files.items()):
        staged_entry = staged_elnino[path]
        require(staged_entry["bytes"] == entry["bytes"],
                f"{path}: build-manifest.json bytes {staged_entry['bytes']} "
                f"do not match elnino.lock.json {entry['bytes']}")
        require(staged_entry["sha256"] == entry["sha256"],
                f"{path}: build-manifest.json sha256 does not match elnino.lock.json")
        data = (site / path).read_bytes()
        require(len(data) == entry["bytes"],
                f"{path}: staged file is {len(data)} bytes, "
                f"expected {entry['bytes']}")
        require(sha256(data) == entry["sha256"],
                f"{path}: staged file sha256 does not match elnino.lock.json")

    for required in REQUIRED_ELNINO_FILES:
        require((site / "elnino" / required).is_file(),
                f"missing required ElNino file: elnino/{required}")
    for excluded in EXCLUDED_ELNINO_FILES:
        require(not (site / "elnino" / excluded).exists(),
                f"excluded ElNino file is present: elnino/{excluded}")

    overlay_path = site / "elnino" / "src" / "payload-sender.js"
    require(overlay_path.is_file(),
            "missing required ElNino file: elnino/src/payload-sender.js")
    check_auto_payloads(overlay_path.read_bytes(), variant)

    print(f"Variant: {variant}")
    print("payload lock matches staged files:", lock.get("release_tag"))
    print("ElNino lock matches staged files:", elnino_commit[:7],
          f"({len(elnino_files)} files)")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=str(PROJECT),
                        help="firmware project directory containing dist/ and site/")
    parser.add_argument("--variant", choices=VARIANTS, default="full",
                        help="firmware variant to verify (default: full)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        verify(Path(args.project), args.variant)
    except PackageVerificationError as error:
        print(f"package verification failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
