import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

PROJECT = Path(__file__).resolve().parents[1]
TOOLS = PROJECT / "tools"
ROOT = PROJECT.parents[1]
JUSTFILE = ROOT / "justfile"
CHECK_UPDATES_PATH = TOOLS / "check_updates.py"
SPEC = importlib.util.spec_from_file_location("check_updates", CHECK_UPDATES_PATH)
check_updates = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = check_updates
SPEC.loader.exec_module(check_updates)
payloads = check_updates.payloads

KSTUFF_PATH = "/repos/Fenix46/kstuff-ng-14.xx/releases?per_page=100"
SHADOW_PATH = "/repos/drakmor/ShadowMountPlus/releases?per_page=100"
ELNINO_PATH = "/repos/BreadJS/elnino/commits/main"


def release(tag, published, *, asset="auto", draft=False, prerelease=False):
    if asset == "auto":
        if tag.startswith("v"):
            asset = "kstuff.elf"
        else:
            asset = f"ShadowMountPlus_{tag}.zip"
    assets = [] if asset is None else [
        {"name": asset, "size": 1, "browser_download_url": f"https://example.invalid/{asset}"}
    ]
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "published_at": published,
        "html_url": f"https://example.invalid/releases/{tag}",
        "assets": assets,
    }


def find_just():
    found = shutil.which("just")
    if found:
        return found
    cargo_just = Path.home() / ".cargo" / "bin" / "just"
    if cargo_just.is_file() and os.access(cargo_just, os.X_OK):
        return str(cargo_just)
    return None


class CheckUpdatesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lock_path = Path(self.tmp.name) / "payloads.lock.json"
        self.elnino_sha = "a" * 40
        self.kstuff_releases = [
            release("v0.1.7", "2026-12-28T14:32:41Z"),
            release("v0.1.6", "2026-12-27T10:57:24Z"),
        ]
        self.shadow_releases = [
            release("1.17beta13b", "2026-12-23T17:28:46Z", prerelease=False),
            release("1.7beta14a", "2026-12-23T20:47:47Z", prerelease=True),
        ]

    def write_lock(self, *, kstuff_tag="v0.1.7", shadow_tag="1.7beta14a",
                   elnino_commit=None, include_elnino=True):
        lock = {
            "payloads": [
                {"file": "kstuff.elf", "label": "kstuff-ng",
                 "repo": "Fenix46/kstuff-ng-14.xx", "tag": kstuff_tag},
                {"file": "shadowmountplus.elf", "label": "ShadowMountPlus",
                 "repo": "drakmor/ShadowMountPlus", "tag": shadow_tag},
            ],
        }
        if include_elnino:
            lock["elnino_commit"] = self.elnino_sha if elnino_commit is None else elnino_commit
        self.lock_path.write_text(json.dumps(lock), encoding="utf-8")
        return lock

    def api_mock(self, *, elnino_sha=None, kstuff_releases=None,
                 shadow_releases=None, calls=None):
        elnino_sha = self.elnino_sha if elnino_sha is None else elnino_sha
        kstuff_releases = (self.kstuff_releases if kstuff_releases is None
                           else kstuff_releases)
        shadow_releases = (self.shadow_releases if shadow_releases is None
                           else shadow_releases)

        def fake_api(path, token):
            if calls is not None:
                calls.append((path, token))
            if path == ELNINO_PATH:
                return {"sha": elnino_sha}
            if path == KSTUFF_PATH:
                return kstuff_releases
            if path == SHADOW_PATH:
                return shadow_releases
            raise AssertionError(f"unexpected API path {path!r}")

        return fake_api

    def run_main(self, *args, **kwargs):
        stdout = io.StringIO()
        stderr = io.StringIO()
        api = self.api_mock(**kwargs)
        with mock.patch.object(payloads, "api_json", side_effect=api), \
                mock.patch.object(payloads, "github_token", return_value="test-token"), \
                contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = check_updates.main(["--lock", str(self.lock_path), *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_all_false_when_packaged_matches_latest_usable(self):
        self.write_lock()
        # A newer draft and an asset-less beta must both be ignored/skipped;
        # the usable 1.7beta14a remains newest by publish time.
        kstuff = self.kstuff_releases + [
            release("v0.2.0", "2026-12-28T00:00:00Z", draft=True),
        ]
        shadow = self.shadow_releases + [
            release("1.7beta15", "2026-12-24T00:00:00Z", asset=None, prerelease=True),
            release("1.7beta16", "2026-12-25T00:00:00Z", draft=True, prerelease=True),
        ]
        calls = []
        code, stdout, stderr = self.run_main(
            kstuff_releases=kstuff, shadow_releases=shadow, calls=calls)
        self.assertEqual(code, 0)
        self.assertEqual(
            stdout,
            "ElNino: False\n"
            "ElKerninoStuff: False\n"
            "ShadowMountPlus: False\n",
        )
        self.assertEqual(stderr, "")
        # Informational skip messages from select_release are suppressed.
        self.assertNotIn("skipping", stdout + stderr)
        self.assertEqual([path for path, _ in calls],
                         [ELNINO_PATH, KSTUFF_PATH, SHADOW_PATH])
        self.assertTrue(all(token == "test-token" for _, token in calls))

    def test_each_package_reports_true_individually(self):
        cases = [
            ("ElNino", {"elnino_sha": "b" * 40}),
            ("ElKerninoStuff", {"kstuff_releases": [
                release("v0.1.8", "2026-12-28T15:00:00Z"),
                *self.kstuff_releases,
            ]}),
            ("ShadowMountPlus", {"shadow_releases": [
                *self.shadow_releases,
                release("1.7beta15", "2026-12-28T14:40:00Z", prerelease=True),
            ]}),
        ]
        for expected_true, kwargs in cases:
            with self.subTest(package=expected_true):
                self.write_lock()
                code, stdout, stderr = self.run_main(**kwargs)
                self.assertEqual(code, 0)
                self.assertEqual(stderr, "")
                lines = stdout.splitlines()
                self.assertEqual(len(lines), 3)
                parsed = dict(line.split(": ", 1) for line in lines)
                self.assertEqual(set(parsed), {
                    "ElNino", "ElKerninoStuff", "ShadowMountPlus"})
                for name, value in parsed.items():
                    self.assertEqual(value, str(name == expected_true),
                                     (name, parsed))

    def test_shadowmountplus_order_uses_publish_time_not_tag_order(self):
        # Upstream lists 1.17beta13b (non-prerelease) before the later
        # 1.7beta14a prerelease. Published time must win, not stable/tag sort.
        self.shadow_releases = [
            release("1.17beta13b", "2026-12-23T17:28:46Z", prerelease=False),
            release("1.7beta14a", "2026-12-23T20:47:25Z", prerelease=True),
        ]
        def results_for(tag):
            self.write_lock(shadow_tag=tag)
            with mock.patch.object(payloads, "api_json",
                                   side_effect=self.api_mock()):
                return dict(check_updates.check_updates(self.lock_path, None))

        self.assertEqual(results_for("1.7beta14a"), {
            "ElNino": False, "ElKerninoStuff": False, "ShadowMountPlus": False})
        self.assertEqual(results_for("1.17beta13b"), {
            "ElNino": False, "ElKerninoStuff": False, "ShadowMountPlus": True})
        self.shadow_releases.append(
            release("1.7beta15", "2026-12-28T12:00:00Z", prerelease=True))
        self.assertEqual(results_for("1.7beta14a"), {
            "ElNino": False, "ElKerninoStuff": False, "ShadowMountPlus": True})

    def test_assetless_drafts_and_prerelease_policy(self):
        # kstuff is stable-only; drafts, prereleases, asset-less releases and
        # wrong assets are skipped. ShadowMountPlus includes usable betas.
        self.kstuff_releases = [
            release("v0.2.0", "2026-12-29T04:00:00Z", draft=True),
            release("v0.1.11", "2026-12-29T03:00:00Z", prerelease=True),
            release("v0.1.10", "2026-12-29T02:00:00Z", asset=None),
            release("v0.1.8", "2026-12-29T01:00:00Z", asset="notes.txt"),
            release("v0.1.7", "2026-12-28T14:32:41Z"),
            release("v0.1.6", "2026-12-27T10:57:24Z"),
        ]
        self.shadow_releases = [
            release("1.7beta16", "2026-12-28T04:00:00Z", draft=True, prerelease=True),
            release("1.7beta15", "2026-12-28T03:00:00Z", asset=None, prerelease=True),
            release("1.7beta14a", "2026-12-23T20:47:25Z", prerelease=True),
            release("1.17beta13b", "2026-12-23T17:28:46Z", prerelease=False),
        ]
        self.write_lock(kstuff_tag="v0.1.7", shadow_tag="1.7beta14a")
        code, stdout, stderr = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(stdout, (
            "ElNino: False\n"
            "ElKerninoStuff: False\n"
            "ShadowMountPlus: False\n"
        ))
        self.write_lock(kstuff_tag="v0.1.6", shadow_tag="1.17beta13b")
        code, stdout, stderr = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(stdout, (
            "ElNino: False\n"
            "ElKerninoStuff: True\n"
            "ShadowMountPlus: True\n"
        ))

    def test_errors_are_nonzero_and_do_not_print_results(self):
        self.write_lock()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(payloads, "api_json",
                               side_effect=SystemExit("GitHub API rate limited")), \
                mock.patch.object(payloads, "github_token", return_value=None), \
                contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = check_updates.main(["--lock", str(self.lock_path)])
        self.assertNotEqual(code, 0)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("rate limited", stderr.getvalue())

        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(payloads, "api_json",
                               side_effect=urllib.error.URLError("offline")), \
                mock.patch.object(payloads, "github_token", return_value=None), \
                contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = check_updates.main(["--lock", str(self.lock_path)])
        self.assertNotEqual(code, 0)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("offline", stderr.getvalue())

        for content, expected in (
            (None, "Cannot read payload lock"),
            ("{not json", "Invalid JSON"),
            (json.dumps({"elnino_commit": self.elnino_sha, "payloads": []}),
             "does not pin kstuff.elf"),
        ):
            with self.subTest(content=content):
                path = Path(self.tmp.name) / "bad-lock.json"
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_text(content, encoding="utf-8")
                stdout = io.StringIO()
                stderr = io.StringIO()
                with mock.patch.object(payloads, "github_token", return_value=None), \
                        contextlib.redirect_stdout(stdout), \
                        contextlib.redirect_stderr(stderr):
                    code = check_updates.main(["--lock", str(path)])
                self.assertNotEqual(code, 0)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn(expected, stderr.getvalue())

    def test_malformed_elnino_commit_is_lock_error(self):
        self.write_lock(elnino_commit="garbage")
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(payloads, "github_token", return_value=None), \
                contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = check_updates.main(["--lock", str(self.lock_path)])
        self.assertNotEqual(code, 0)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("invalid elnino_commit", stderr.getvalue())

    def test_malformed_upstream_elnino_sha_is_error(self):
        self.write_lock()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(payloads, "api_json",
                               return_value={"sha": "not-a-sha"}), \
                mock.patch.object(payloads, "github_token", return_value=None), \
                contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = check_updates.main(["--lock", str(self.lock_path)])
        self.assertNotEqual(code, 0)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("invalid commit SHA", stderr.getvalue())

    def test_elnino_commit_falls_back_to_git_ls_tree(self):
        self.write_lock(include_elnino=False)
        result = subprocess.CompletedProcess(
            ["git"], 0, f"160000 commit {self.elnino_sha}\telnino\n", "")
        with mock.patch.object(check_updates.subprocess, "run", return_value=result):
            self.assertEqual(
                check_updates.packaged_elnino_commit(
                    {"payloads": []}),
                self.elnino_sha,
            )

    def test_github_token_prefers_env_then_gh_fallback(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "env-token",
                                          "GH_TOKEN": "gh-env-token"}, clear=False):
            with mock.patch.object(payloads.subprocess, "run") as run:
                self.assertEqual(payloads.github_token(), "env-token")
                run.assert_not_called()
        with mock.patch.dict(os.environ, {"GH_TOKEN": "gh-env-token"}, clear=False):
            os.environ.pop("GITHUB_TOKEN", None)
            with mock.patch.object(payloads.subprocess, "run") as run:
                self.assertEqual(payloads.github_token(), "gh-env-token")
                run.assert_not_called()
        env = {key: value for key, value in os.environ.items()
               if key not in ("GITHUB_TOKEN", "GH_TOKEN")}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(payloads.subprocess, "run",
                                   return_value=subprocess.CompletedProcess(
                                       ["gh"], 0, "gh-token\n", "")):
                self.assertEqual(payloads.github_token(), "gh-token")
            with mock.patch.object(payloads.subprocess, "run",
                                   return_value=subprocess.CompletedProcess(
                                       ["gh"], 1, "", "not logged in")):
                self.assertIsNone(payloads.github_token())
            with mock.patch.object(payloads.subprocess, "run",
                                   side_effect=FileNotFoundError("gh")):
                self.assertIsNone(payloads.github_token())


class JustfileTests(unittest.TestCase):
    REQUIRED_RECIPES = (
        "default", "check", "check-updates", "payloads", "update",
        "build", "release",
    )

    def test_justfile_defines_required_recipes_and_helpers(self):
        text = JUSTFILE.read_text(encoding="utf-8")
        self.assertIn("set shell :=", text)
        for recipe in self.REQUIRED_RECIPES:
            with self.subTest(recipe=recipe):
                self.assertRegex(
                    text,
                    rf"(?m)^{re.escape(recipe)}(?:\s[^:\n]*)?:",
                )
        for expected in (
            "bash tools/check.sh",
            "@python3 firmware/esp32s3/tools/check_updates.py",
            "tools/payloads.py",
            "tools/update_doc_versions.py",
            "tools/prepare.py --variant",
            "idf.py build",
            "tools/package.py --variant",
            "tools/verify_package.py --variant",
            "gh workflow run",
            "publish=true",
            "git -C elnino fetch",
            "--no-wait",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_payload_and_update_recipes_sync_readme_versions(self):
        text = JUSTFILE.read_text(encoding="utf-8")
        payloads = re.search(
            r"(?ms)^payloads(?:\s[^:\n]*)?:\n(?P<body>.*?)(?=\n\S|\Z)",
            text,
        )
        update = re.search(
            r"(?ms)^update:\n(?P<body>.*?)(?=\n\S|\Z)",
            text,
        )
        for name, match in (("payloads", payloads), ("update", update)):
            with self.subTest(recipe=name):
                self.assertIsNotNone(match)
                body = match.group("body")
                self.assertIn("tools/update_doc_versions.py", body)
                self.assertLess(
                    body.index("tools/payloads.py"),
                    body.index("tools/update_doc_versions.py"),
                )
        self.assertIn("git add README.md elnino payloads/payloads.lock.json",
                      update.group("body"))

    def test_just_list_and_dry_run_if_just_installed(self):
        just = find_just()
        if not just:
            self.skipTest("just is not installed")
        listed = subprocess.run(
            [just, "--justfile", str(JUSTFILE), "--list"],
            cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        for recipe in self.REQUIRED_RECIPES + ("clean", "flash"):
            with self.subTest(recipe=recipe):
                self.assertRegex(listed.stdout, rf"(?m)^\s+{re.escape(recipe)}\b")
        invocations = (
            ["--dry-run", "default"],
            ["--dry-run", "check"],
            ["--dry-run", "check-updates"],
            ["--dry-run", "payloads"],
            ["--dry-run", "update"],
            ["--dry-run", "build"],
            ["--dry-run", "build", "noshadowmount"],
            ["--dry-run", "release"],
            ["--dry-run", "release", "v0.1.7", "1.7beta14a", "true", "--no-wait"],
            ["--dry-run", "release", "--no-wait"],
            ["--dry-run", "clean"],
            ["--dry-run", "flash"],
        )
        for args in invocations:
            with self.subTest(args=args):
                result = subprocess.run(
                    [just, "--justfile", str(JUSTFILE), *args],
                    cwd=ROOT, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0,
                                 (args, result.stdout, result.stderr))


if __name__ == "__main__":
    unittest.main()
