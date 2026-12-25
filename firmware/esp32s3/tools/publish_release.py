#!/usr/bin/env python3
"""Create a GitHub release and upload the packaged firmware files.

Uses only the standard library so CI needs no third-party action. Release notes
are generated from the payload lock (which upstream releases are baked in) and
the packaged ``SHA256SUMS``. The release is read back after upload and every
asset is checked for name and size before the script reports success.

An optional ``--variant-dist`` directory uploads the no-ShadowMountPlus package
from the same release run as renamed assets with its own checksum file and
release-notes section.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"
USER_AGENT = "ps5-esp32host-release"
PROJECT = Path(__file__).resolve().parents[1]
VARIANT_IMAGE = "ps5-host-n16r8.bin"
VARIANT_ARCHIVE = "ps5-host-n16r8.zip"
DEFAULT_VARIANT_NAME = "noshadowmount"
VARIANT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class Upload:
    def __init__(self, name: str, path: Path | None = None,
                 data: bytes | None = None):
        self.name = name
        self.path = path
        self.data = data

    def read(self) -> bytes:
        if self.data is not None:
            return self.data
        assert self.path is not None
        return self.path.read_bytes()

    def size(self) -> int:
        if self.data is not None:
            return len(self.data)
        assert self.path is not None
        return self.path.stat().st_size


class VariantPlan:
    def __init__(self, name: str, heading: str, uploads: tuple[Upload, ...],
                 bin_name: str, zip_name: str, bin_sha256: str,
                 zip_sha256: str, payload_bytes: int | None,
                 payload_count: int | None):
        self.name = name
        self.heading = heading
        self.uploads = uploads
        self.bin_name = bin_name
        self.zip_name = zip_name
        self.bin_sha256 = bin_sha256
        self.zip_sha256 = zip_sha256
        self.payload_bytes = payload_bytes
        self.payload_count = payload_count


def call(method: str, url: str, token: str, payload: dict | None = None,
         binary: bytes | None = None, content_type: str = "application/json",
         attempts: int = 3) -> dict:
    data = None
    headers = {"User-Agent": USER_AGENT, "Authorization": "Bearer " + token,
               "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if binary is not None:
        data = binary
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                body = response.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace").strip()
            if error.code in (422, 404) or attempt == attempts:
                raise SystemExit(f"{method} {url} -> {error.code}: {detail}")
            time.sleep(2 * attempt)
    raise AssertionError("unreachable")


def notes(lock: dict, checksums: str, repo: str, sha: str) -> str:
    rows = []
    for entry in lock.get("payloads", []):
        rows.append(f"| {entry['label']} | [{entry['tag']}]({entry['release_url']}) | "
                    f"`{entry['asset']}` | {entry['size']:,} | `{entry['sha256'][:16]}` |")
    image = checksums.split()[0] if checksums else "unknown"
    payload_bytes = lock.get("payload_bytes", 0)
    static_bytes = lock.get("static_bytes", 0)
    partition = lock.get("site_partition_bytes", 0)
    usage = (payload_bytes + static_bytes) / partition if partition else 0
    lines = [
        "Ready-to-flash ESP32-S3-WROOM-1 **N16R8** (16 MB flash, 8 MB PSRAM) image.",
        "",
        "## Flash it",
        "",
        "1. Download `ps5-host-n16r8.zip` and extract it.",
        "2. `py -m pip install \"esptool>=4.8,<5\"`",
        "3. `py flash.py --port COM5` (see `FLASHING.md` in the package).",
        "",
        "Or write `ps5-host-n16r8.bin` directly at offset `0x0` with the ESP-IDF",
        "flasher / `esptool merge_bin` output.",
        "",
        "## Bundled PS5 payloads",
        "",
        "| Payload | Upstream release | Asset | Bytes | SHA-256 |",
        "| --- | --- | --- | --- | --- |",
        *rows,
        "",
        f"Payload set: `{lock.get('release_tag', '')}`  ",
    ]
    elnino_commit = lock.get("elnino_commit")
    if elnino_commit:
        lines.append(f"ElNino commit: `{elnino_commit}`  ")
    lines.extend([
        f"Site partition usage: {payload_bytes + static_bytes:,} bytes "
        f"({payload_bytes:,} payload + {static_bytes:,} site/exploit) of "
        f"{partition:,} bytes, {usage:.0%}.",
        "",
        f"Image SHA-256: `{image}` (also in `SHA256SUMS`).",
        f"Built from `{repo}` commit `{sha}` with ESP-IDF 5.4.2.",
    ])
    return "\n".join(lines)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_variant_name(name: str) -> str:
    if not VARIANT_NAME_PATTERN.fullmatch(name):
        raise SystemExit(
            f"invalid variant name {name!r}; use letters, digits, '.', '_' or '-'")
    return name


def variant_heading(name: str) -> str:
    if name == DEFAULT_VARIANT_NAME:
        return "No-ShadowMountPlus variant"
    return f"{name} variant"


def variant_marker(name: str) -> str:
    return f"<!-- firmware-variant: {name} -->"


def variant_plan(variant_dist: Path, variant_name: str) -> VariantPlan:
    validate_variant_name(variant_name)
    if not variant_dist.is_dir():
        raise SystemExit(f"no variant package directory at {variant_dist}")
    missing = [name for name in (VARIANT_IMAGE, VARIANT_ARCHIVE)
               if not (variant_dist / name).is_file()]
    if missing:
        raise SystemExit(f"variant package {variant_dist} is missing "
                         + ", ".join(missing))
    image = variant_dist / VARIANT_IMAGE
    archive = variant_dist / VARIANT_ARCHIVE
    bin_name = f"ps5-host-n16r8-{variant_name}.bin"
    zip_name = f"ps5-host-n16r8-{variant_name}.zip"
    bin_sha256 = sha256_file(image)
    zip_sha256 = sha256_file(archive)
    sums = f"{bin_sha256}  {bin_name}\n{zip_sha256}  {zip_name}\n".encode("ascii")
    payload_bytes = None
    payload_count = None
    lock_path = variant_dist / "payloads.lock.json"
    if lock_path.is_file():
        try:
            lock = json.loads(lock_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise SystemExit(f"invalid variant payload lock {lock_path}: {error}") from error
        entries = lock.get("payloads") if isinstance(lock, dict) else None
        if isinstance(entries, list):
            payload_count = len(entries)
        value = lock.get("payload_bytes") if isinstance(lock, dict) else None
        if isinstance(value, int) and not isinstance(value, bool):
            payload_bytes = value
        elif isinstance(entries, list):
            sizes = [entry.get("size") for entry in entries if isinstance(entry, dict)]
            if all(isinstance(size, int) and not isinstance(size, bool) for size in sizes):
                payload_bytes = sum(sizes)
    uploads = (
        Upload(bin_name, path=image),
        Upload(zip_name, path=archive),
        Upload(f"SHA256SUMS-{variant_name}", data=sums),
    )
    return VariantPlan(
        name=variant_name,
        heading=variant_heading(variant_name),
        uploads=uploads,
        bin_name=bin_name,
        zip_name=zip_name,
        bin_sha256=bin_sha256,
        zip_sha256=zip_sha256,
        payload_bytes=payload_bytes,
        payload_count=payload_count,
    )


def variant_section(plan: VariantPlan) -> str:
    if plan.payload_bytes is not None:
        payload_note = f"`payload_bytes` {plan.payload_bytes:,}"
        if plan.payload_count is not None:
            suffix = "payload" if plan.payload_count == 1 else "payloads"
            payload_note += f", {plan.payload_count} {suffix}"
    else:
        payload_note = "its kstuff-only lock"
    lines = [
        f"### {plan.heading}",
        "",
        "Same firmware **without the bundled `shadowmountplus.elf`**; the ElNino "
        "auto-send loads only `kstuff.elf` (same 15 s wait, then kstuff; no "
        f"ShadowMountPlus request). Built with `variant={plan.name}` from the same "
        "commit and payload pins.",
        "",
        f"- `{plan.zip_name}` — extract and run `py flash.py --port COM5` (package "
        f"contains its own kstuff-only manifest/lock); SHA-256 `{plan.zip_sha256}`",
        f"- `{plan.bin_name}` — standalone 16 MB image at offset `0x0`, SHA-256 "
        f"`{plan.bin_sha256}`",
        f"- `SHA256SUMS-{plan.name}` — checksums for both; `payloads.lock.json` "
        f"inside the zip is kstuff-only ({payload_note}).",
        "",
        "Normal full image assets above still bundle `kstuff.elf` + "
        "`shadowmountplus.elf`.",
        "",
        variant_marker(plan.name),
    ]
    return "\n".join(lines)


def append_variant_section(body: str, plan: VariantPlan) -> str:
    marker = variant_marker(plan.name)
    heading = f"### {plan.heading}"
    if marker in body or heading in body:
        return body
    section = variant_section(plan)
    if body.strip():
        return body.rstrip() + "\n\n---\n\n" + section + "\n"
    return section + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
                        help="owner/name (default: $GITHUB_REPOSITORY)")
    parser.add_argument("--tag", required=True, help="release tag to create")
    parser.add_argument("--title", default="", help="release title (default: tag)")
    parser.add_argument("--dist", default=str(PROJECT / "dist"),
                        help="directory with the packaged files")
    parser.add_argument("--variant-dist", default="",
                        help="optional directory with the variant package to publish too")
    parser.add_argument("--variant-name", default=DEFAULT_VARIANT_NAME,
                        help="asset suffix for --variant-dist (default: noshadowmount)")
    parser.add_argument("--lock", default=str(PROJECT.parents[1] / "payloads" / "payloads.lock.json"),
                        help="payload lock file used for the release notes")
    parser.add_argument("--notes-file", default="", help="use this markdown instead")
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""),
                        help="commit the image was built from")
    parser.add_argument("--token-env", default="GITHUB_TOKEN",
                        help="environment variable holding a token with contents:write")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the release notes and files without publishing")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not args.repo or "/" not in args.repo:
        raise SystemExit("--repo owner/name is required")
    dist = Path(args.dist).resolve()
    if not dist.is_dir():
        raise SystemExit(f"no package directory at {dist}")
    files = sorted(path for path in dist.iterdir() if path.is_file())
    if not any(path.name.endswith(".bin") for path in files):
        raise SystemExit(f"no firmware image in {dist}; run tools/package.py first")
    checksums = ""
    checksum_file = dist / "SHA256SUMS"
    if checksum_file.is_file():
        checksums = checksum_file.read_text(encoding="utf-8").strip()
    variant = None
    if args.variant_dist:
        variant = variant_plan(Path(args.variant_dist).resolve(), args.variant_name)
    if args.notes_file:
        body = Path(args.notes_file).read_text(encoding="utf-8")
    else:
        lock = json.loads(Path(args.lock).read_text(encoding="utf-8"))
        body = notes(lock, checksums, args.repo, args.commit)
    if variant is not None:
        body = append_variant_section(body, variant)
    uploads = [Upload(path.name, path=path) for path in files]
    if variant is not None:
        uploads.extend(variant.uploads)
    uploads.sort(key=lambda upload: upload.name)
    title = args.title or args.tag
    if args.dry_run:
        print(f"tag: {args.tag}\ntitle: {title}\nfiles: "
              + ", ".join(f"{upload.name} ({upload.size():,})" for upload in uploads))
        print("\n" + body)
        return 0

    token = os.environ.get(args.token_env, "")
    if not token:
        raise SystemExit(f"{args.token_env} is not set")
    release = call("POST", f"{API}/repos/{args.repo}/releases", token,
                   {"tag_name": args.tag, "name": title, "body": body,
                    "draft": False, "prerelease": False, "make_latest": "true"})
    upload_url = release["upload_url"].split("{")[0]
    for upload in uploads:
        data = upload.read()
        content_type = mimetypes.guess_type(upload.name)[0] or "application/octet-stream"
        call("POST", f"{upload_url}?name={urllib.parse.quote(upload.name)}", token,
             binary=data, content_type=content_type)
        print(f"uploaded {upload.name} ({len(data):,} bytes)")
    # Read the release back: a 201 on upload is not proof the asset is correct.
    final = call("GET", f"{API}/repos/{args.repo}/releases/tags/{args.tag}", token)
    published = {asset["name"]: asset["size"] for asset in final.get("assets", [])}
    expected = {upload.name: upload.size() for upload in uploads}
    if published != expected:
        raise SystemExit(f"release assets mismatch: published {published}, expected {expected}")
    print(f"release {final['html_url']} verified with {len(published)} assets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
