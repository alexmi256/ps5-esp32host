#!/usr/bin/env python3
"""Report whether bundled upstream payloads have newer allowed updates.

Prints exactly three lines to stdout::

    ElNino: True
    ElKerninoStuff: True
    ShadowMountPlus: False

``True`` means a newer upstream update is available than what is packaged in
``payloads/payloads.lock.json``; ``False`` means the packaged pin already
matches the newest allowed upstream. Diagnostics and errors go to stderr and
the process exits nonzero on lock, API or network errors.

Release resolution reuses ``payloads.py``'s specs and ``select_release`` policy
so kstuff stays stable-only and ShadowMountPlus includes prerelease betas with
the same usable-asset rules as the firmware build.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import subprocess
import sys
import urllib.error
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
LOCK_FILE = REPO / "payloads" / "payloads.lock.json"
ELNINO_REPO = "BreadJS/elnino"
ELNINO_BRANCH = "main"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import payloads  # noqa: E402 - share specs and release selection with payloads.py

KSTUFF_FILE = "kstuff.elf"
SHADOWMOUNT_FILE = "shadowmountplus.elf"


class CheckUpdatesError(Exception):
    """A lock, API or network error that should fail the check."""


def github_token() -> str | None:
    """Return a GitHub token via payloads.py's env/``gh auth token`` fallback."""
    return payloads.github_token()


def load_lock(path: Path) -> dict:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise CheckUpdatesError(f"Cannot read payload lock {path}: {error}") from error
    try:
        lock = json.loads(text)
    except json.JSONDecodeError as error:
        raise CheckUpdatesError(f"Invalid JSON in payload lock {path}: {error}") from error
    if not isinstance(lock, dict):
        raise CheckUpdatesError(f"Payload lock {path} must contain a JSON object")
    return lock


def packaged_elnino_commit(lock: dict) -> str:
    """Return the packaged ElNino commit from the lock or the gitlink fallback."""
    commit = lock.get("elnino_commit")
    if isinstance(commit, str) and commit.strip():
        commit = commit.strip()
        if not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
            raise CheckUpdatesError(
                f"Payload lock has invalid elnino_commit: {commit!r}"
            )
        return commit
    try:
        result = subprocess.run(
            ["git", "ls-tree", "HEAD", "elnino"],
            check=True, capture_output=True, text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise CheckUpdatesError(
            f"Cannot determine packaged ElNino commit from the lock or "
            f"git ls-tree HEAD elnino: {error}"
        ) from error
    match = re.search(
        r"^160000\s+commit\s+([0-9a-fA-F]{40})\telnino$",
        result.stdout.strip(), re.MULTILINE,
    )
    if not match:
        raise CheckUpdatesError(
            "Cannot determine packaged ElNino commit from the lock or "
            "git ls-tree HEAD elnino"
        )
    return match.group(1)


def locked_payload(lock: dict, filename: str) -> dict:
    entries = lock.get("payloads")
    if not isinstance(entries, list):
        raise CheckUpdatesError("Payload lock payloads must be a list")
    matches = [
        entry for entry in entries
        if isinstance(entry, dict) and entry.get("file") == filename
    ]
    if len(matches) != 1:
        raise CheckUpdatesError(
            f"Payload lock does not pin {filename} "
            f"(found {len(matches)} matching entries)"
        )
    entry = matches[0]
    tag = entry.get("tag")
    if not isinstance(tag, str) or not tag.strip():
        raise CheckUpdatesError(f"Payload lock {filename} entry has no release tag")
    return entry


def spec_for(filename: str) -> payloads.Spec:
    for spec in payloads.SPECS:
        if spec.filename == filename:
            return spec
    raise CheckUpdatesError(f"payloads.py has no spec for {filename}")


def latest_elnino_commit(token: str | None) -> str:
    data = payloads.api_json(
        f"/repos/{ELNINO_REPO}/commits/{ELNINO_BRANCH}", token
    )
    sha = data.get("sha") if isinstance(data, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha.strip()):
        raise CheckUpdatesError(
            f"{ELNINO_REPO} {ELNINO_BRANCH} returned an invalid commit SHA: {sha!r}"
        )
    return sha.strip()


def latest_release(spec: payloads.Spec, token: str | None) -> dict:
    releases = payloads.api_json(f"/repos/{spec.repo}/releases?per_page=100", token)
    if not isinstance(releases, list):
        raise CheckUpdatesError(f"{spec.repo} releases response was not a list")
    try:
        # select_release prints informational skip messages to stdout; keep
        # stdout reserved for the three result lines and stderr clean.
        with contextlib.redirect_stdout(io.StringIO()):
            release, _asset = payloads.select_release(spec, releases)
    except SystemExit as error:
        raise CheckUpdatesError(str(error) or f"{spec.repo}: no usable release") from error
    tag = release.get("tag_name") if isinstance(release, dict) else None
    if not isinstance(tag, str) or not tag.strip():
        raise CheckUpdatesError(f"{spec.repo} selected release has no tag")
    return release


def check_updates(lock_or_path, token: str | None) -> list[tuple[str, bool]]:
    lock = (load_lock(Path(lock_or_path)) if isinstance(lock_or_path, (str, Path))
            else lock_or_path)
    elnino_commit = packaged_elnino_commit(lock)
    kstuff_entry = locked_payload(lock, KSTUFF_FILE)
    shadowmount_entry = locked_payload(lock, SHADOWMOUNT_FILE)

    upstream_elnino = latest_elnino_commit(token)
    upstream_kstuff = latest_release(spec_for(KSTUFF_FILE), token)
    upstream_shadowmount = latest_release(spec_for(SHADOWMOUNT_FILE), token)

    return [
        ("ElNino", elnino_commit.lower() != upstream_elnino.lower()),
        ("ElKerninoStuff",
         kstuff_entry["tag"].strip() != upstream_kstuff["tag_name"]),
        ("ShadowMountPlus",
         shadowmount_entry["tag"].strip() != upstream_shadowmount["tag_name"]),
    ]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--lock", default=str(LOCK_FILE),
        help="payload lock to compare (default: payloads/payloads.lock.json)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        results = check_updates(Path(args.lock), github_token())
    except CheckUpdatesError as error:
        print(f"check-updates: {error}", file=sys.stderr)
        return 1
    except SystemExit as error:
        code = error.code
        if isinstance(code, int) and not code:
            return 0
        message = str(code) if code not in (None, "") else "GitHub API request failed"
        print(f"check-updates: {message}", file=sys.stderr)
        return code if isinstance(code, int) and code else 1
    except (OSError, urllib.error.URLError, ValueError, TypeError, KeyError) as error:
        print(f"check-updates: {error}", file=sys.stderr)
        return 1
    for name, available in results:
        print(f"{name}: {available}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
