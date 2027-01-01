#!/usr/bin/env python3
"""Keep the bundled-versions block in README.md synced with payloads.lock.json.

The block between the HTML markers below is generated from the lock file:

    <!-- bundled-versions:start -->
    ...
    <!-- bundled-versions:end -->

Write mode (the default) rewrites the block deterministically without any
network access. ``--check`` verifies that the markers exist and the block is
up to date, exiting nonzero when it is stale.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
DEFAULT_LOCK = REPO / "payloads" / "payloads.lock.json"
DEFAULT_README = REPO / "README.md"

START_MARKER = "<!-- bundled-versions:start -->"
END_MARKER = "<!-- bundled-versions:end -->"
ELNINO_COMMIT_URL = "https://github.com/BreadJS/elnino/commit/{commit}"
ELNINO_REPO_URL = "https://github.com/BreadJS/elnino"


def _payload_entry(lock: dict, filename: str) -> dict:
    entries = lock.get("payloads")
    if not isinstance(entries, list):
        raise ValueError("lock file has no payloads list")
    for entry in entries:
        if isinstance(entry, dict) and entry.get("file") == filename:
            return entry
    raise ValueError(f"lock file is missing a payload entry for {filename}")


def _release_url(entry: dict) -> str:
    url = entry.get("release_url")
    if isinstance(url, str) and url:
        return url
    repo = entry.get("repo")
    tag = entry.get("tag")
    if not isinstance(repo, str) or not repo or not isinstance(tag, str) or not tag:
        raise ValueError("payload entry is missing release_url/repo/tag")
    return f"https://github.com/{repo}/releases/tag/{tag}"


def _repo_url(entry: dict) -> str:
    repo = entry.get("repo")
    if not isinstance(repo, str) or not repo:
        raise ValueError("payload entry is missing repo")
    return f"https://github.com/{repo}"


def _tag(entry: dict) -> str:
    tag = entry.get("tag")
    if not isinstance(tag, str) or not tag:
        raise ValueError("payload entry is missing tag")
    return tag


def render_block(lock: dict) -> str:
    """Return the deterministic Markdown table for the lock state."""
    commit = lock.get("elnino_commit")
    if not isinstance(commit, str) or not commit:
        raise ValueError("lock file is missing elnino_commit")
    kstuff = _payload_entry(lock, "kstuff.elf")
    shadow = _payload_entry(lock, "shadowmountplus.elf")

    rows = [
        "| Component | Version / commit | Upstream |",
        "| --- | --- | --- |",
        (
            f"| ElNino | [`{commit[:7]}`]({ELNINO_COMMIT_URL.format(commit=commit)}) "
            f"| [BreadJS/elnino]({ELNINO_REPO_URL}) |"
        ),
        (
            f"| ElKerninoStuff (`kstuff.elf`) | [`{_tag(kstuff)}`]({_release_url(kstuff)}) "
            f"| [{kstuff.get('repo', 'Fenix46/kstuff-ng-14.xx')}]({_repo_url(kstuff)}) |"
        ),
        (
            f"| ShadowMountPlus (`shadowmountplus.elf`) | [`{_tag(shadow)}`]({_release_url(shadow)}) "
            f"| [{shadow.get('repo', 'drakmor/ShadowMountPlus')}]({_repo_url(shadow)}) |"
        ),
    ]
    return "\n".join(rows)


def rewrite_readme(text: str, block: str) -> str:
    """Replace the marker block in ``text`` with ``block``."""
    if text.count(START_MARKER) != 1 or text.count(END_MARKER) != 1:
        raise ValueError(
            f"README must contain exactly one {START_MARKER} and one {END_MARKER}"
        )
    start = text.index(START_MARKER)
    end = text.index(END_MARKER)
    if end < start:
        raise ValueError("README bundled-versions markers are out of order")
    before = text[:start]
    after = text[end + len(END_MARKER):]
    return f"{before}{START_MARKER}\n{block}\n{END_MARKER}{after}"


def sync_readme(readme_path: Path, lock_path: Path, *, check: bool) -> bool:
    """Update or check the README block; return True when it was already fresh."""
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    block = render_block(lock)
    old_text = readme_path.read_text(encoding="utf-8")
    new_text = rewrite_readme(old_text, block)
    if old_text == new_text:
        return True
    if not check:
        readme_path.write_text(new_text, encoding="utf-8")
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK,
                        help="path to payloads.lock.json")
    parser.add_argument("--readme", type=Path, default=DEFAULT_README,
                        help="path to README.md")
    parser.add_argument("--check", action="store_true",
                        help="fail instead of writing when the block is stale")
    args = parser.parse_args(argv)

    try:
        fresh = sync_readme(args.readme, args.lock, check=args.check)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    if args.check:
        if fresh:
            print("Bundled versions in README.md are up to date.")
            return 0
        print(
            "ERROR: README.md bundled versions are stale; run "
            "python3 firmware/esp32s3/tools/update_doc_versions.py",
            file=sys.stderr,
        )
        return 1

    if fresh:
        print("Bundled versions in README.md are already up to date.")
    else:
        print(f"Updated bundled versions in {args.readme}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
