import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
SCRIPT = PROJECT / "tools" / "update_doc_versions.py"

SPEC = importlib.util.spec_from_file_location("update_doc_versions", SCRIPT)
update_doc_versions = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = update_doc_versions
SPEC.loader.exec_module(update_doc_versions)


class UpdateDocVersionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.readme = Path(self.tmp.name) / "README.md"
        self.lock = Path(self.tmp.name) / "payloads.lock.json"
        self.commit = "0123456789abcdef0123456789abcdef01234567"
        self.write_lock()
        self.write_readme(
            "# Title\n\nBefore.\n\n"
            "<!-- bundled-versions:start -->\n"
            "old stale content v0.1.7\n"
            "<!-- bundled-versions:end -->\n\nAfter.\n"
        )

    def write_lock(self, *, kstuff_tag="v0.2.0",
                   shadow_tag="1.7beta14a", elnino_commit=None):
        lock = {
            "payloads": [
                {
                    "file": "kstuff.elf",
                    "label": "kstuff-ng",
                    "repo": "Fenix46/kstuff-ng-14.xx",
                    "tag": kstuff_tag,
                    "release_url": (
                        "https://github.com/Fenix46/kstuff-ng-14.xx/"
                        f"releases/tag/{kstuff_tag}"
                    ),
                },
                {
                    "file": "shadowmountplus.elf",
                    "label": "ShadowMountPlus",
                    "repo": "drakmor/ShadowMountPlus",
                    "tag": shadow_tag,
                    "release_url": (
                        "https://github.com/drakmor/ShadowMountPlus/"
                        f"releases/tag/{shadow_tag}"
                    ),
                },
            ],
            "elnino_commit": self.commit if elnino_commit is None else elnino_commit,
        }
        self.lock.write_text(json.dumps(lock), encoding="utf-8")

    def write_readme(self, text):
        self.readme.write_text(text, encoding="utf-8")

    def run_main(self, *args):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = update_doc_versions.main([
                "--lock", str(self.lock),
                "--readme", str(self.readme),
                *args,
            ])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_write_rewrites_block_with_current_versions_and_links(self):
        code, stdout, stderr = self.run_main()
        self.assertEqual(code, 0, stderr)
        self.assertIn("Updated bundled versions", stdout)
        text = self.readme.read_text(encoding="utf-8")
        self.assertIn(
            f"[`0123456`](https://github.com/BreadJS/elnino/commit/{self.commit})",
            text,
        )
        self.assertIn(
            "[`v0.2.0`](https://github.com/Fenix46/kstuff-ng-14.xx/"
            "releases/tag/v0.2.0)",
            text,
        )
        self.assertIn(
            "[`1.7beta14a`](https://github.com/drakmor/ShadowMountPlus/"
            "releases/tag/1.7beta14a)",
            text,
        )
        self.assertNotIn("v0.1.7", text)
        self.assertTrue(text.startswith("# Title\n\nBefore.\n\n"))
        self.assertTrue(text.endswith("\n\nAfter.\n"))
        self.assertEqual(text.count("<!-- bundled-versions:start -->"), 1)
        self.assertEqual(text.count("<!-- bundled-versions:end -->"), 1)

    def test_write_is_deterministic_and_idempotent(self):
        self.assertEqual(self.run_main()[0], 0)
        first = self.readme.read_text(encoding="utf-8")
        code, stdout, stderr = self.run_main()
        self.assertEqual(code, 0, stderr)
        self.assertIn("already up to date", stdout)
        self.assertEqual(self.readme.read_text(encoding="utf-8"), first)
        # Starting from a stale file produces the exact same output.
        self.write_readme(
            "prefix\n<!-- bundled-versions:start -->\nstale\n"
            "<!-- bundled-versions:end -->\nsuffix\n"
        )
        self.assertEqual(self.run_main()[0], 0)
        rewritten = self.readme.read_text(encoding="utf-8")
        self.assertEqual(
            rewritten,
            "prefix\n" + first[first.index("<!-- bundled-versions:start -->"):
                                first.index("<!-- bundled-versions:end -->")
                                + len("<!-- bundled-versions:end -->")]
            + "\nsuffix\n",
        )

    def test_check_passes_when_current_and_fails_when_stale(self):
        code, _, stderr = self.run_main("--check")
        self.assertNotEqual(code, 0)
        self.assertIn("stale", stderr)
        stale_text = self.readme.read_text(encoding="utf-8")
        self.assertIn("old stale content v0.1.7", stale_text)

        self.assertEqual(self.run_main()[0], 0)
        code, stdout, stderr = self.run_main("--check")
        self.assertEqual(code, 0, stderr)
        self.assertIn("up to date", stdout)

        self.write_lock(kstuff_tag="v0.3.0")
        code, _, stderr = self.run_main("--check")
        self.assertNotEqual(code, 0)
        self.assertIn("stale", stderr)
        self.assertIn("v0.2.0", self.readme.read_text(encoding="utf-8"))

    def test_missing_markers_fail_without_modifying_readme(self):
        cases = (
            "no markers at all\n",
            "<!-- bundled-versions:start -->\nonly start\n",
            "only end\n<!-- bundled-versions:end -->\n",
            "<!-- bundled-versions:end -->\nreversed\n"
            "<!-- bundled-versions:start -->\n",
            "<!-- bundled-versions:start -->\na\n"
            "<!-- bundled-versions:end -->\n"
            "<!-- bundled-versions:start -->\nb\n"
            "<!-- bundled-versions:end -->\n",
        )
        for original in cases:
            for args in ((), ("--check",)):
                with self.subTest(original=original, args=args):
                    self.write_readme(original)
                    code, _, stderr = self.run_main(*args)
                    self.assertNotEqual(code, 0)
                    self.assertIn("ERROR:", stderr)
                    self.assertEqual(
                        self.readme.read_text(encoding="utf-8"), original)

    def test_missing_lock_fields_fail_without_modifying_readme(self):
        original = self.readme.read_text(encoding="utf-8")
        self.lock.write_text(json.dumps({"payloads": []}), encoding="utf-8")
        code, _, stderr = self.run_main()
        self.assertNotEqual(code, 0)
        self.assertIn("elnino_commit", stderr)
        self.assertEqual(self.readme.read_text(encoding="utf-8"), original)

    def test_release_url_falls_back_to_repo_and_tag(self):
        lock = json.loads(self.lock.read_text(encoding="utf-8"))
        del lock["payloads"][0]["release_url"]
        self.lock.write_text(json.dumps(lock), encoding="utf-8")
        self.assertEqual(self.run_main()[0], 0)
        self.assertIn(
            "https://github.com/Fenix46/kstuff-ng-14.xx/releases/tag/v0.2.0",
            self.readme.read_text(encoding="utf-8"),
        )

    def test_repository_readme_matches_lock(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = update_doc_versions.main([
                "--lock", str(REPO / "payloads" / "payloads.lock.json"),
                "--readme", str(REPO / "README.md"),
                "--check",
            ])
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertIn("up to date", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
