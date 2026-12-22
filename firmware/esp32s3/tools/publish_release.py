#!/usr/bin/env python3
"""Create a GitHub release and upload the packaged firmware files.

Uses only the standard library so CI needs no third-party action. Release notes
are generated from the payload lock (which upstream releases are baked in) and
the packaged ``SHA256SUMS``. The release is read back after upload and every
asset is checked for name and size before the script reports success.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"
USER_AGENT = "ps5-esp32host-release"
PROJECT = Path(__file__).resolve().parents[1]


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


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
                        help="owner/name (default: $GITHUB_REPOSITORY)")
    parser.add_argument("--tag", required=True, help="release tag to create")
    parser.add_argument("--title", default="", help="release title (default: tag)")
    parser.add_argument("--dist", default=str(PROJECT / "dist"),
                        help="directory with the packaged files")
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
    if args.notes_file:
        body = Path(args.notes_file).read_text(encoding="utf-8")
    else:
        lock = json.loads(Path(args.lock).read_text(encoding="utf-8"))
        body = notes(lock, checksums, args.repo, args.commit)
    title = args.title or args.tag
    if args.dry_run:
        print(f"tag: {args.tag}\ntitle: {title}\nfiles: "
              + ", ".join(f"{path.name} ({path.stat().st_size:,})" for path in files))
        print("\n" + body)
        return 0

    token = os.environ.get(args.token_env, "")
    if not token:
        raise SystemExit(f"{args.token_env} is not set")
    release = call("POST", f"{API}/repos/{args.repo}/releases", token,
                   {"tag_name": args.tag, "name": title, "body": body,
                    "draft": False, "prerelease": False, "make_latest": "true"})
    upload_url = release["upload_url"].split("{")[0]
    for path in files:
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        call("POST", f"{upload_url}?name={urllib.parse.quote(path.name)}", token,
             binary=path.read_bytes(), content_type=content_type)
        print(f"uploaded {path.name} ({path.stat().st_size:,} bytes)")
    # Read the release back: a 201 on upload is not proof the asset is correct.
    final = call("GET", f"{API}/repos/{args.repo}/releases/tags/{args.tag}", token)
    published = {asset["name"]: asset["size"] for asset in final.get("assets", [])}
    expected = {path.name: path.stat().st_size for path in files}
    if published != expected:
        raise SystemExit(f"release assets mismatch: published {published}, expected {expected}")
    print(f"release {final['html_url']} verified with {len(published)} assets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
