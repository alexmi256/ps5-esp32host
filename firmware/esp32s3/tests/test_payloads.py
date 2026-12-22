import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT = Path(__file__).resolve().parents[1]
PAYLOADS_PATH = PROJECT / "tools" / "payloads.py"
SPEC = importlib.util.spec_from_file_location("payloads", PAYLOADS_PATH)
payloads = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = payloads
SPEC.loader.exec_module(payloads)

LOGO_LINE = b'          <img class="project-logo" src="project-logo.png" alt="ElNino" />\n'


class PayloadsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.project = self.repo / "firmware" / "esp32s3"
        self.project.mkdir(parents=True)
        shutil.copyfile(PROJECT / "partitions.csv", self.project / "partitions.csv")

        self.root_index = b"root index"
        self.src_app = b"root app"
        self.offsets_js = b"root offsets"
        self._write(self.repo / "index.html", self.root_index)
        self._write(self.repo / "src" / "app.js", self.src_app)
        self._write(self.repo / "offsets" / "1.00.js", self.offsets_js)

        self.committed_payloads = {
            "elfldr-ps5-1360.elf": b"\x7fELF fixture ps5 elfldr",
            "kexp_2026_05_25.bin": b"fixture kexp",
        }
        self.upstream_payloads = {
            "nanodns.elf": b"\x7fELF fixture nanodns",
            "shadowmountplus.elf": b"\x7fELF fixture shadowmountplus",
            "kstuff.elf": b"\x7fELF fixture kstuff",
        }
        for name, data in {**self.committed_payloads, **self.upstream_payloads}.items():
            self._write(self.repo / "payloads" / name, data)

        self.elnino_index = (
            b"<!doctype html>\n<html>\n<body>\n" + LOGO_LINE +
            b"  <h1>ElNino</h1>\n</body>\n</html>\n"
        )
        self.elnino_static = {
            "index.html": self.elnino_index,
            "styles.css": b"body { color: white; }\n",
            "elfldr.elf": b"\x7fELF fixture elnino elfldr",
            "src/main.js": b"import './native/boot.fast.js';",
            "src/core.js": b"core",
            "src/native/arena.js": b"arena",
            "src/native/boot.fast.js": b"boot fast",
            "src/native/call.js": b"call",
            "src/native/rop.js": b"rop",
            "src/firmware/offsets/14.00.js": b"offsets",
            "src/firmware/calibration/14.00.js": b"calibration",
            "src/webkit/arw.js": b"arw",
        }
        elnino_excluded = {
            "project-logo.png": b"large logo bytes",
            "README.md": b"upstream readme",
            "src/native/boot.js": b"duplicate boot",
            "src/native/boot.original.js": b"original boot",
            "src/poc/payload.js": b"payload",
        }
        self.elnino = self.repo / "elnino"
        for relative, data in {**self.elnino_static, **elnino_excluded}.items():
            self._write(self.elnino / relative, data)
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                  "commit", "-q", "-m", "fixture")
        self.elnino_commit = self._git("rev-parse", "HEAD").decode().strip()

        self.expected_static = (
            len(self.root_index) + len(self.src_app) + len(self.offsets_js)
            + sum(len(data) for data in self.committed_payloads.values())
            + sum(len(data) for relative, data in self.elnino_static.items()
                  if relative != "index.html")
            + len(self.elnino_index) - len(LOGO_LINE)
        )

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode()
        path.write_bytes(data)

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.elnino), *args], check=True,
                              capture_output=True).stdout

    def test_static_bytes_includes_pruned_elnino(self):
        self.assertEqual(payloads.static_bytes(self.repo), self.expected_static)
        staged_elnino_bytes = self.expected_static - (
            len(self.root_index) + len(self.src_app) + len(self.offsets_js)
            + sum(len(data) for data in self.committed_payloads.values()))
        self.assertGreater(staged_elnino_bytes, 0)
        included = {path.relative_to(self.repo).as_posix()
                    for path in payloads.prepare.source_paths(self.repo)}
        for excluded in ("elnino/project-logo.png", "elnino/README.md",
                         "elnino/src/native/boot.js",
                         "elnino/src/native/boot.original.js",
                         "elnino/src/poc/payload.js"):
            self.assertNotIn(excluded, included)

    def test_summarize_tag_and_sources_include_elnino_short_sha(self):
        entries = [
            {"label": "nanoDNS", "tag": "0.4", "size": 132352},
            {"label": "kstuff-ng", "tag": "v1.04", "size": 1987896},
            {"label": "ShadowMountPlus", "tag": "1.7beta12", "size": 3626576},
        ]
        budget = 13565952
        shared = 12345
        tag, sources, used, limit, total = payloads.summarize(
            entries, budget, shared, self.elnino_commit)
        short = self.elnino_commit[:7]
        self.assertEqual(
            tag,
            "esp32-n16r8-nanodns-0.4-kstuff-ng-v1.04-shadowmountplus-1.7beta12"
            f"-elnino-{short}",
        )
        self.assertEqual(
            sources,
            "nanoDNS 0.4 + kstuff-ng v1.04 + ShadowMountPlus 1.7beta12"
            f" + ElNino {short}",
        )
        self.assertEqual(total, sum(entry["size"] for entry in entries))
        self.assertEqual(used, total + shared)
        self.assertEqual(limit, int(budget * payloads.SITE_BUDGET_FRACTION))

        text = payloads.summary_text(
            entries, tag, sources, used, limit, total, shared, self.elnino_commit)
        self.assertIn(tag, text)
        self.assertIn(f"ElNino commit: {short} ({self.elnino_commit})", text)
        self.assertIn(f"{used:,} / {limit:,}", text)

    def test_summarize_rejects_combined_budget_overrun(self):
        entries = [{"label": "nanoDNS", "tag": "0.4", "size": 1000}]
        with self.assertRaisesRegex(SystemExit, "budget"):
            payloads.summarize(entries, 1000, 0, self.elnino_commit)

    def test_existing_payload_tag_flags_still_parse(self):
        args = payloads.parse_args([
            "--nanodns", "v1", "--kstuff", "v2", "--shadowmountplus", "v3",
            "--summary", "/tmp/lock.json", "--print-json",
        ])
        self.assertEqual(args.nanodns, "v1")
        self.assertEqual(args.kstuffng, "v2")
        self.assertEqual(args.shadowmountplus, "v3")
        self.assertEqual(args.summary, "/tmp/lock.json")
        self.assertTrue(args.print_json)

    def test_main_records_elnino_commit_and_combined_tag_without_network(self):
        payload_dir = self.repo / "payloads-out"
        summary = self.repo / "out" / "payloads.lock.json"
        github_output = self.repo / "out" / "github-output.txt"

        def fake_fetch(pairs, token, directory):
            directory.mkdir(parents=True, exist_ok=True)
            entries = []
            for spec, tag in pairs:
                data = b"\x7fELF fake " + spec.filename.encode()
                payloads.write_atomic(directory / spec.filename, data)
                entries.append({
                    "file": spec.filename,
                    "label": spec.label,
                    "repo": spec.repo,
                    "tag": tag,
                    "asset": spec.asset,
                    "published_at": "2026-01-01T00:00:00Z",
                    "release_url": f"https://example.invalid/{spec.repo}/{tag}",
                    "url": f"https://example.invalid/{spec.filename}",
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "upstream_sha256": False,
                })
            return {"payloads": entries}

        stdout = io.StringIO()
        with mock.patch.object(payloads, "REPO", self.repo), \
                mock.patch.object(payloads, "PARTITIONS",
                                  self.project / "partitions.csv"), \
                mock.patch.object(payloads, "fetch", side_effect=fake_fetch), \
                contextlib.redirect_stdout(stdout):
            code = payloads.main([
                "--nanodns", "0.4",
                "--kstuff", "v1.04",
                "--shadowmountplus", "1.7beta12",
                "--payload-dir", str(payload_dir),
                "--summary", str(summary),
                "--github-output", str(github_output),
                "--print-json",
            ])
        self.assertEqual(code, 0)
        lock = json.loads(summary.read_text())
        expected_tag = (
            "esp32-n16r8-nanodns-0.4-kstuff-ng-v1.04-shadowmountplus-1.7beta12"
            f"-elnino-{self.elnino_commit[:7]}"
        )
        self.assertEqual(lock["elnino_commit"], self.elnino_commit)
        self.assertEqual(lock["static_bytes"], self.expected_static)
        self.assertEqual(lock["release_tag"], expected_tag)
        self.assertEqual(
            lock["payload_bytes"],
            sum(entry["size"] for entry in lock["payloads"]),
        )
        self.assertEqual(len(lock["payloads"]), 3)
        output = github_output.read_text()
        self.assertIn(f"tag={expected_tag}\n", output)
        self.assertIn(" + ElNino ", output)
        self.assertIn(expected_tag, stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
