#!/usr/bin/env python3
"""Download the PS5 payloads this firmware bundles from their upstream releases.

Every run resolves one release per payload (an explicit tag, or the newest
allowed release), downloads the console-side ELF, verifies it, and
records tag/size/SHA-256 in ``payloads/payloads.lock.json``. ``prepare.py``
refuses to stage payloads that disagree with that lock, so a flashed image can
always be traced back to exact upstream releases.

The lock is the only thing that changes when upstream publishes a new version;
run this script (or the "Build ESP32-S3 firmware" GitHub Action) and rebuild.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
PAYLOAD_DIR = REPO / "payloads"
LOCK_FILE = PAYLOAD_DIR / "payloads.lock.json"
PARTITIONS = PROJECT / "partitions.csv"
API = "https://api.github.com"
USER_AGENT = "ps5-esp32host-payload-fetch"
# A single payload above this is almost certainly the wrong asset (e.g. a
# Windows build or the release ZIP): the ESP32 SPIFFS site cannot hold it.
MAX_PAYLOAD_BYTES = 6 * 1024 * 1024
# Fraction of the site partition that may be used, matching tools/prepare.py.
SITE_BUDGET_FRACTION = 0.70

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare  # noqa: E402 - the staging list stays defined in one place


@dataclass(frozen=True)
class Spec:
    """One bundled payload: staged filename, upstream repo, release asset name.

    ``asset`` may contain ``{tag}`` and, when ``archive_member`` is set,
    names a ZIP archive from which that single member is extracted.
    """

    filename: str
    repo: str
    asset: str
    label: str
    archive_member: str | None = None
    allow_prerelease: bool = False


SPECS: tuple[Spec, ...] = (
    # Upstream ElKerninoStuff (formerly kstuff-ng) release, primary target
    # 14.23 no-TF. Fetch the release asset plus its .sha256 sidecar directly.
    # Releases are published by the canonical Fenix46/kstuff-ng-14.xx repo.
    Spec("kstuff.elf", "Fenix46/kstuff-ng-14.xx", "kstuff.elf", "kstuff-ng"),
    Spec("shadowmountplus.elf", "drakmor/ShadowMountPlus",
         "ShadowMountPlus_{tag}.zip", "ShadowMountPlus",
         archive_member="shadowmountplus.elf", allow_prerelease=True),
)


def github_token() -> str | None:
    """Return a GitHub token from the environment or ``gh auth token``."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    try:
        result = subprocess.run(["gh", "auth", "token"], capture_output=True,
                                text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    token = result.stdout.strip()
    return token or None


def request(url: str, token: str | None, accept: str = "application/vnd.github+json"):
    headers = {"User-Agent": USER_AGENT, "Accept": accept,
               "X-GitHub-Api-Version": "2022-11-28"}
    if token and url.startswith(API):
        headers["Authorization"] = "Bearer " + token
    return urllib.request.Request(url, headers=headers)


def api_json(path: str, token: str | None) -> dict:
    try:
        with urllib.request.urlopen(request(API + path, token), timeout=60) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        body = error.read().decode(errors="replace").strip()
        if error.code == 404:
            raise SystemExit(f"GitHub API 404 for {path}: {body}")
        if error.code in (403, 429):
            raise SystemExit(f"GitHub API rate limited ({error.code}) for {path}; "
                             "set GITHUB_TOKEN and retry.")
        raise SystemExit(f"GitHub API {error.code} for {path}: {body}")


def _matching_assets(spec: Spec, release: dict) -> list[dict]:
    assets = release.get("assets") or []
    wanted = spec.asset.format(tag=release["tag_name"]).lower()
    if spec.archive_member:
        return [asset for asset in assets if asset["name"].lower().endswith(".zip")]
    exact = [asset for asset in assets if asset["name"].lower() == wanted]
    if not exact:
        exact = [asset for asset in assets if asset["name"].lower().endswith(wanted)]
    return exact


def find_asset(spec: Spec, release: dict) -> tuple[dict | None, str | None]:
    """Return the unique asset for ``release``, or ``(None, reason)``."""
    assets = release.get("assets") or []
    if not assets:
        return None, "publishes no assets"
    matches = _matching_assets(spec, release)
    if not matches:
        wanted = spec.asset.format(tag=release["tag_name"])
        listing = ", ".join(asset["name"] for asset in assets)
        return None, f"has no matching asset for {wanted} (assets: {listing})"
    if len(matches) != 1:
        listing = ", ".join(asset["name"] for asset in matches)
        return None, f"has multiple matching assets ({listing})"
    return matches[0], None


def pick_asset(spec: Spec, release: dict) -> dict:
    assets = release.get("assets") or []
    if not assets:
        raise SystemExit(f"{spec.repo} {release['tag_name']} publishes no assets")
    exact = _matching_assets(spec, release)
    if len(exact) != 1:
        listing = ", ".join(a["name"] for a in assets)
        raise SystemExit(f"Cannot pick {spec.asset} from {spec.repo} "
                         f"{release['tag_name']} (assets: {listing})")
    return exact[0]


def select_release(spec: Spec, releases: list[dict]) -> tuple[dict, dict]:
    """Pick the newest allowed release that ships a usable asset."""
    candidates = [entry for entry in releases
                  if not entry.get("draft")
                  and (spec.allow_prerelease or not entry.get("prerelease"))]
    candidates.sort(key=lambda entry: entry.get("published_at") or "", reverse=True)
    if not candidates:
        raise SystemExit(f"{spec.repo} publishes no usable releases")
    skipped = []
    for release in candidates:
        asset, reason = find_asset(spec, release)
        if asset is not None:
            if skipped:
                print(f"{spec.label}: selected usable release {release['tag_name']} "
                      f"after skipping {len(skipped)} unusable release(s)",
                      flush=True)
            return release, asset
        message = (f"{spec.label}: skipping {spec.repo} {release.get('tag_name')}: "
                   f"{reason}")
        print(message, flush=True)
        skipped.append(message)
    raise SystemExit(f"{spec.repo} has no release with a usable asset: "
                     + "; ".join(skipped))


def resolve_release(spec: Spec, tag: str, token: str | None,
                    releases: list[dict] | None = None) -> dict:
    """Return release metadata for ``tag``, or the newest usable release.

    ``releases`` optionally supplies fixture release metadata for unpinned
    lookup; explicit tags always use the tag endpoint.
    """
    if tag and tag.lower() not in ("", "latest"):
        release = api_json(f"/repos/{spec.repo}/releases/tags/{urllib.parse.quote(tag)}",
                           token)
        if release.get("draft"):
            raise SystemExit(f"{spec.repo} {release['tag_name']} is a draft release")
        return release
    if releases is None:
        releases = api_json(f"/repos/{spec.repo}/releases?per_page=100", token)
    release, _ = select_release(spec, releases)
    return release


def download(url: str, token: str | None) -> bytes:
    with urllib.request.urlopen(request(url, token, "*/*"), timeout=300) as response:
        return response.read()


def extract_archive_member(archive_name: str, blob: bytes, member: str) -> bytes:
    """Safely extract exactly one ELF ``member`` from a ZIP release asset."""
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            infos = archive.infolist()
            matches = []
            for info in infos:
                name = info.filename
                if info.is_dir() or name.endswith("/"):
                    raise SystemExit(f"{archive_name}: archive contains a directory "
                                     f"entry {name!r}")
                if not name or "\x00" in name:
                    raise SystemExit(f"{archive_name}: invalid archive member name")
                normalized = name.replace("\\", "/")
                if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
                    raise SystemExit(f"{archive_name}: unsafe absolute archive member "
                                     f"{name!r}")
                parts = normalized.split("/")
                if any(part in ("", ".", "..") for part in parts):
                    raise SystemExit(f"{archive_name}: unsafe archive member path "
                                     f"{name!r}")
                if name == member:
                    matches.append(info)
            if not matches:
                raise SystemExit(f"{archive_name}: archive does not contain {member}")
            if len(matches) != 1:
                raise SystemExit(f"{archive_name}: archive contains {len(matches)} "
                                 f"entries named {member}")
            info = matches[0]
            if info.file_size > MAX_PAYLOAD_BYTES:
                raise SystemExit(f"{archive_name}: {member} is {info.file_size:,} bytes, "
                                 f"over the {MAX_PAYLOAD_BYTES:,}-byte payload limit")
            with archive.open(info) as stream:
                data = stream.read(MAX_PAYLOAD_BYTES + 1)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, OSError) as error:
        raise SystemExit(f"{archive_name}: invalid ZIP archive: {error}") from error
    if len(data) > MAX_PAYLOAD_BYTES:
        raise SystemExit(f"{archive_name}: {member} exceeds the "
                         f"{MAX_PAYLOAD_BYTES:,}-byte payload limit")
    if data[:4] != b"\x7fELF":
        raise SystemExit(f"{archive_name}: {member} is not an ELF image")
    return data


def sidecar_digest(release: dict, asset: dict, token: str | None) -> str | None:
    """Return the upstream-declared SHA-256 for ``asset`` if the release ships one."""
    for candidate in release.get("assets") or []:
        if candidate["name"].lower() == (asset["name"] + ".sha256").lower():
            text = download(candidate["browser_download_url"], None).decode(errors="replace")
            match = re.search(r"\b([0-9a-fA-F]{64})\b", text)
            if not match:
                raise SystemExit(f"{candidate['name']} has no SHA-256 digest")
            return match.group(1).lower()
    return None


def web_partition_bytes() -> int:
    for line in PARTITIONS.read_text(encoding="utf-8").splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) >= 5 and fields[0] == "web":
            return int(fields[4], 0)
    raise SystemExit("partitions.csv has no 'web' SPIFFS partition")


def static_bytes(repo: Path | None = None) -> int:
    """Bytes staged into the site partition that are not fetched payloads.

    Uses prepare.py's source list so the committed site, exploit payloads and
    the pruned ElNino submodule stay in sync. CI runs this before prepare.py,
    so sizes come straight from the source tree, not elnino.lock.json.
    """
    repo = REPO if repo is None else repo
    total = 0
    for path in prepare.source_paths(repo):
        relative = path.relative_to(repo).as_posix()
        if relative.startswith("payloads/") and path.name in prepare.UPSTREAM:
            continue
        total += len(prepare.staged_file_data(path, repo))
    return total


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def sanitize(tag: str) -> str:
    """Make an upstream tag safe for a git ref and asset filename."""
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", ".", tag.strip())
    return cleaned.strip(".") or "unknown"


def fetch(specs_and_tags, token: str | None, directory: Path) -> dict:
    entries = []
    for spec, tag in specs_and_tags:
        release = resolve_release(spec, tag, token)
        asset = pick_asset(spec, release)
        print(f"{spec.label}: {release['tag_name']} -> {asset['name']} "
              f"({asset['size']:,} bytes)", flush=True)
        if asset["size"] > MAX_PAYLOAD_BYTES:
            raise SystemExit(f"{spec.repo} {asset['name']} is {asset['size']:,} bytes, "
                             f"over the {MAX_PAYLOAD_BYTES:,}-byte payload limit")
        blob = download(asset["browser_download_url"], token)
        if len(blob) != asset["size"]:
            raise SystemExit(f"{asset['name']}: downloaded {len(blob):,} of "
                             f"{asset['size']:,} bytes")
        declared = sidecar_digest(release, asset, token)
        archive_sha256 = None
        if spec.archive_member:
            archive_sha256 = hashlib.sha256(blob).hexdigest()
            if declared and declared != archive_sha256:
                raise SystemExit(f"{asset['name']}: SHA-256 {archive_sha256} does not "
                                 f"match the upstream {declared}")
            payload = extract_archive_member(asset["name"], blob, spec.archive_member)
        else:
            if blob[:4] != b"\x7fELF":
                raise SystemExit(f"{asset['name']}: not an ELF image")
            payload = blob
        digest = hashlib.sha256(payload).hexdigest()
        if not spec.archive_member and declared and declared != digest:
            raise SystemExit(f"{asset['name']}: SHA-256 {digest} does not match the "
                             f"upstream {declared}")
        write_atomic(directory / spec.filename, payload)
        entry = {
            "file": spec.filename,
            "label": spec.label,
            "repo": spec.repo,
            "tag": release["tag_name"],
            "asset": asset["name"],
            "published_at": release.get("published_at"),
            "release_url": release.get("html_url"),
            "url": asset["browser_download_url"],
            "size": len(payload),
            "sha256": digest,
            "upstream_sha256": declared is not None,
        }
        if spec.archive_member:
            entry["member"] = spec.archive_member
            entry["archive_sha256"] = archive_sha256
        entries.append(entry)
    return {"payloads": entries}


def summarize(entries: list[dict], budget: int, shared: int,
              elnino_commit: str | None = None):
    """Check the shared partition budget and derive release identifiers."""
    if elnino_commit is None:
        elnino_commit = prepare.elnino_commit(REPO / "elnino")
    total = sum(entry["size"] for entry in entries)
    used = total + shared
    limit = int(budget * SITE_BUDGET_FRACTION)
    if used > limit:
        raise SystemExit(f"Bundled payloads plus site use {used:,} of the {limit:,}-byte "
                         f"budget on a {budget:,}-byte SPIFFS partition; drop or shrink a "
                         "payload.")
    versions = "-".join(f"{entry['label'].lower()}-{sanitize(entry['tag'])}"
                        for entry in entries)
    short = elnino_commit[:7]
    tag = f"esp32-n16r8-{versions}-elnino-{short}"
    sources = " + ".join(f"{entry['label']} {entry['tag']}" for entry in entries)
    sources += f" + ElNino {short}"
    return tag, sources, used, limit, total


def summary_text(entries, tag, sources, used, limit, total, shared,
                 elnino_commit: str | None = None) -> str:
    lines = [f"Bundled payloads ({len(entries)}): {total:,} bytes",
             f"Committed site + exploit files: {shared:,} bytes"]
    if elnino_commit:
        lines.append(f"ElNino commit: {elnino_commit[:7]} ({elnino_commit})")
    lines.extend([
        f"SPIFFS site partition usage: {used:,} / {limit:,} bytes budget "
        f"({used / limit:.1%})",
        f"Release tag: {tag}",
        f"Sources: {sources}",
    ])
    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    for spec in SPECS:
        flag = "--" + spec.label.lower().replace("-", "")
        default = ("newest release (prereleases included)" if spec.allow_prerelease
                   else "newest stable release")
        parser.add_argument(flag, default="", metavar="TAG",
                            help=f"{spec.repo} release tag (default: {default})")
    parser.add_argument("--payload-dir", default=str(PAYLOAD_DIR),
                        help="directory to write the payload ELFs into")
    parser.add_argument("--summary", default=str(LOCK_FILE),
                        help="lock file to write (default: payloads/payloads.lock.json)")
    parser.add_argument("--github-output", default="",
                        help="append 'tag=', 'sources=' and 'total=' to this file")
    parser.add_argument("--print-json", action="store_true", help="print the lock to stdout")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    token = github_token()
    directory = Path(args.payload_dir).expanduser().resolve()
    pairs = [(spec, getattr(args, spec.label.lower().replace("-", ""))) for spec in SPECS]
    lock = fetch(pairs, token, directory)
    entries = lock["payloads"]
    budget = web_partition_bytes()
    elnino_commit = prepare.elnino_commit(REPO / "elnino")
    shared = static_bytes(REPO)
    tag, sources, used, limit, total = summarize(entries, budget, shared, elnino_commit)
    lock.update({"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "site_partition_bytes": budget, "static_bytes": shared,
                 "payload_bytes": total, "elnino_commit": elnino_commit,
                 "release_tag": tag})
    write_atomic(Path(args.summary), (json.dumps(lock, indent=2) + "\n").encode())
    print(summary_text(entries, tag, sources, used, limit, total, shared, elnino_commit))
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as output:
            output.write(f"tag={tag}\nsources={sources}\nversions={tag[len('esp32-n16r8-'):]}\n"
                         f"total={total}\n")
    if args.print_json:
        print(json.dumps(lock, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
