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
import warnings
import zipfile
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
        self.elnino_overlay = b"async function elnino_send_payloads() {}\n"
        self._write(self.project / "elnino-overlay" / "payload-sender.js",
                    self.elnino_overlay)

        self.root_index = b"root index"
        self.src_app = b"root app"
        self.offsets_js = b"root offsets"
        self._write(self.repo / "index.html", self.root_index)
        self._write(self.repo / "src" / "app.js", self.src_app)
        self._write(self.repo / "offsets" / "1.00.js", self.offsets_js)

        self.committed_payloads = {
            "elfldr-ps5-1360.elf": b"\x7fELF fixture ps5 elfldr",
            "kexp_2026_05_25.bin": b"fixture kexp",
            "hello_world.elf": b"\x7fELF fixture hello world",
        }
        self.upstream_payloads = {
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
            "src/main.js": (
                b"async function main() {\n"
                b"  await load_script('src/userland.js');\n"
                b"  show_success();\n"
                b"  logger.info(`pid = ${result.verdict}`);\n"
                b"  const pmUrl = 'https://raw.githubusercontent.com/BreadJS/elnino/main/payloads/pldmgr_v0.6.6.elf';\n"
                b"  window.location.href = 'http://127.0.0.1:9021/?uri=' + encodeURIComponent(pmUrl);\n"
                b"}\n"
            ),
            "src/core.js": b"core",
            "src/native/arena.js": b"arena",
            "src/native/boot.fast.js": b"boot fast",
            "src/native/call.js": b"call",
            "src/native/rop.js": b"rop",
            "src/firmware/offsets/14.00.js": b"offsets",
            "src/firmware/calibration/14.00.js": b"calibration",
            "src/firmware/offsets/14.40.js": b"offsets 14.40",
            "src/firmware/calibration/14.40.js": b"calibration 14.40",
            "src/firmware/offsets/14.42.js": b"offsets 14.42",
            "src/firmware/calibration/14.42.js": b"calibration 14.42",
            "src/webkit/arw.js": b"arw",
            "src/webkit/fontranges-entry.js": b"fontranges",
        }
        elnino_excluded = {
            "project-logo.png": b"large logo bytes",
            "README.md": b"upstream readme",
            "src/native/boot.js": b"duplicate boot",
            "src/native/boot.original.js": b"original boot",
            "src/poc/payload.js": b"payload",
            "LICENSE": b"upstream license",
            "payloads/pldmgr_v0.6.6.elf": b"\x7fELF fixture pldmgr",
            "tools/host.js": b"upstream local host helper",
            "start.sh": b"#!/usr/bin/env bash\n",
            "certs/localhost.pem": b"local node host certificate",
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
            + len(self.elnino_overlay)
            + len(b"  await load_script('src/payload-sender.js');\n"
                  b"  await elnino_send_payloads();\n"
                  b"  // Offline ESP32 host: skip upstream Payload Manager autoload\n"
                  b"  // (raw.githubusercontent.com is unreachable); keep our relay overlay active.\n"
                  b"  return;\n")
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
                         "elnino/LICENSE",
                         "elnino/payloads/pldmgr_v0.6.6.elf",
                         "elnino/src/native/boot.js",
                         "elnino/src/native/boot.original.js",
                         "elnino/src/poc/payload.js",
                         "elnino/tools/host.js",
                         "elnino/start.sh",
                         "elnino/certs/localhost.pem"):
            self.assertNotIn(excluded, included)

    def test_committed_hello_world_payload_is_static_not_upstream(self):
        self.assertIn("hello_world.elf", payloads.prepare.PAYLOADS)
        self.assertNotIn("hello_world.elf", payloads.prepare.UPSTREAM)
        self.assertGreater(len(self.committed_payloads["hello_world.elf"]), 0)
        self.assertIn("payloads/hello_world.elf", {
            path.relative_to(self.repo).as_posix()
            for path in payloads.prepare.source_paths(self.repo)
        })

    def test_specs_omit_nanodns_and_pin_upstream_kstuff(self):
        files = [spec.filename for spec in payloads.SPECS]
        self.assertEqual(files, ["kstuff.elf", "shadowmountplus.elf"])
        self.assertNotIn("nanodns.elf", files)
        kstuff = payloads.SPECS[0]
        self.assertEqual(kstuff.repo, "Fenix46/kstuff-ng-14.xx")
        self.assertEqual(kstuff.asset, "kstuff.elf")
        self.assertFalse(kstuff.allow_prerelease)
        self.assertIsNone(kstuff.archive_member)
        self.assertTrue(payloads.SPECS[1].allow_prerelease)

    def _assert_valid_repository_lock(self, lock):
        entries = {entry["file"]: entry for entry in lock["payloads"]}
        self.assertEqual(set(entries), {"kstuff.elf", "shadowmountplus.elf"})
        self.assertNotIn("nanodns", json.dumps(lock).lower())

        kstuff = entries["kstuff.elf"]
        self.assertEqual(kstuff["repo"], "Fenix46/kstuff-ng-14.xx")
        self.assertEqual(kstuff["asset"], "kstuff.elf")
        self.assertTrue(kstuff["tag"])
        self.assertTrue(kstuff["upstream_sha256"])
        self.assertRegex(kstuff["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(
            kstuff["release_url"],
            f"https://github.com/Fenix46/kstuff-ng-14.xx/releases/tag/{kstuff['tag']}",
        )
        self.assertGreater(kstuff["size"], 0)

        shadow = entries["shadowmountplus.elf"]
        self.assertEqual(shadow["repo"], "drakmor/ShadowMountPlus")
        self.assertTrue(shadow["tag"])
        self.assertTrue(shadow["asset"].endswith(".zip"))
        self.assertEqual(shadow["member"], "shadowmountplus.elf")
        self.assertFalse(shadow["upstream_sha256"])
        self.assertRegex(shadow["sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(shadow["archive_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(
            shadow["release_url"],
            f"https://github.com/drakmor/ShadowMountPlus/releases/tag/{shadow['tag']}",
        )
        self.assertGreater(shadow["size"], 0)

        self.assertEqual(
            lock["payload_bytes"],
            sum(entry["size"] for entry in lock["payloads"]),
        )
        self.assertGreater(lock["static_bytes"], 0)
        self.assertRegex(lock["elnino_commit"], r"^[0-9a-f]{40}$")
        self.assertIn(f"kstuff-ng-{kstuff['tag']}", lock["release_tag"])
        self.assertIn(f"shadowmountplus-{shadow['tag']}", lock["release_tag"])
        self.assertIn(f"elnino-{lock['elnino_commit'][:7]}",
                      lock["release_tag"])

    def test_repository_lock_excludes_nanodns_and_pins_kstuff_release(self):
        lock = json.loads((PROJECT.parents[1] / "payloads" / "payloads.lock.json")
                          .read_text(encoding="utf-8"))
        self._assert_valid_repository_lock(lock)

    def test_repository_lock_validator_accepts_refreshed_upstream_tags(self):
        lock = json.loads((PROJECT.parents[1] / "payloads" / "payloads.lock.json")
                          .read_text(encoding="utf-8"))
        kstuff = next(entry for entry in lock["payloads"]
                      if entry["file"] == "kstuff.elf")
        shadow = next(entry for entry in lock["payloads"]
                      if entry["file"] == "shadowmountplus.elf")
        kstuff.update({
            "tag": "v0.1.8",
            "release_url": "https://github.com/Fenix46/kstuff-ng-14.xx/releases/tag/v0.1.8",
            "size": kstuff["size"] + 128,
            "sha256": "a" * 64,
        })
        shadow.update({
            "tag": "1.8",
            "asset": "ShadowMountPlus_1.8.zip",
            "release_url": "https://github.com/drakmor/ShadowMountPlus/releases/tag/1.8",
        })
        lock["payload_bytes"] = sum(entry["size"] for entry in lock["payloads"])
        lock["elnino_commit"] = "b" * 40
        lock["release_tag"] = (
            "esp32-n16r8-kstuff-ng-v0.1.8-shadowmountplus-1.8-elnino-bbbbbbb"
        )
        self._assert_valid_repository_lock(lock)

    def test_summarize_tag_and_sources_include_elnino_short_sha(self):
        entries = [
            {"label": "kstuff-ng", "tag": "v0.1.7", "size": 2093736},
            {"label": "ShadowMountPlus", "tag": "1.7beta14a", "size": 3667760},
        ]
        budget = 13565952
        shared = 12345
        tag, sources, used, limit, total = payloads.summarize(
            entries, budget, shared, self.elnino_commit)
        short = self.elnino_commit[:7]
        self.assertEqual(
            tag,
            "esp32-n16r8-kstuff-ng-v0.1.7-shadowmountplus-1.7beta14a"
            f"-elnino-{short}",
        )
        self.assertEqual(
            sources,
            "kstuff-ng v0.1.7 + ShadowMountPlus 1.7beta14a"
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
        entries = [{"label": "kstuff-ng", "tag": "v0.1.7", "size": 1000}]
        with self.assertRaisesRegex(SystemExit, "budget"):
            payloads.summarize(entries, 1000, 0, self.elnino_commit)

    def _zip_bytes(self, members):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        return stream.getvalue()

    def _fetch_archive(self, blob, spec=None, asset_name=None, size=None):
        spec = spec or payloads.Spec(
            "shadowmountplus.elf", "drakmor/ShadowMountPlus",
            "ShadowMountPlus_{tag}.zip", "ShadowMountPlus",
            archive_member="shadowmountplus.elf")
        asset_name = asset_name or "ShadowMountPlus_1.7beta14a.zip"
        release = {
            "tag_name": "1.7beta14a",
            "published_at": "2026-12-22T00:00:00Z",
            "html_url": "https://example.invalid/release",
            "assets": [{
                "name": asset_name,
                "size": len(blob) if size is None else size,
                "browser_download_url": "https://example.invalid/" + asset_name,
            }],
        }
        directory = self.repo / "payloads-out"
        with mock.patch.object(payloads, "resolve_release", return_value=release), \
                mock.patch.object(payloads, "download", return_value=blob), \
                mock.patch.object(payloads, "sidecar_digest", return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            return payloads.fetch([(spec, "1.7beta14a")], None, directory), directory

    def test_zip_spec_extracts_member_and_records_metadata(self):
        elf = b"\x7fELF fixture shadowmountplus from zip"
        blob = self._zip_bytes({
            "shadowmountplus.elf": elf,
            "README.md": b"docs",
            "web/index.html": b"<html></html>",
        })
        lock, directory = self._fetch_archive(blob)
        self.assertEqual((directory / "shadowmountplus.elf").read_bytes(), elf)
        entry = lock["payloads"][0]
        self.assertEqual(entry["file"], "shadowmountplus.elf")
        self.assertEqual(entry["asset"], "ShadowMountPlus_1.7beta14a.zip")
        self.assertEqual(entry["url"],
                         "https://example.invalid/ShadowMountPlus_1.7beta14a.zip")
        self.assertEqual(entry["member"], "shadowmountplus.elf")
        self.assertEqual(entry["archive_sha256"], hashlib.sha256(blob).hexdigest())
        self.assertEqual(entry["size"], len(elf))
        self.assertEqual(entry["sha256"], hashlib.sha256(elf).hexdigest())
        self.assertFalse(entry["upstream_sha256"])

    def test_zip_spec_picks_release_zip_by_suffix(self):
        blob = self._zip_bytes({"shadowmountplus.elf": b"\x7fELF fixture"})
        release = {"tag_name": "1.7beta14", "assets": [
            {"name": "notes.txt", "size": 3},
            {"name": "ShadowMountPlus_1.7beta14.zip", "size": len(blob),
             "browser_download_url": "https://example.invalid/archive.zip"},
        ]}
        spec = payloads.SPECS[1]
        self.assertEqual(payloads.pick_asset(spec, release)["name"],
                         "ShadowMountPlus_1.7beta14.zip")
        release["assets"][1]["name"] = "ShadowMountPlus.zip"
        self.assertEqual(payloads.pick_asset(spec, release)["name"],
                         "ShadowMountPlus.zip")

    def test_zip_spec_missing_member_fails(self):
        blob = self._zip_bytes({"README.md": b"not the payload"})
        with self.assertRaisesRegex(SystemExit, "does not contain shadowmountplus.elf"):
            self._fetch_archive(blob)

    def test_zip_spec_multiple_matching_members_fails(self):
        stream = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("shadowmountplus.elf", b"\x7fELF first")
                archive.writestr("shadowmountplus.elf", b"\x7fELF second")
        with self.assertRaisesRegex(SystemExit, "contains 2 entries named"):
            self._fetch_archive(stream.getvalue())

    def test_zip_spec_multiple_zip_asset_candidates_fails(self):
        release = {"tag_name": "1.7beta14", "assets": [
            {"name": "ShadowMountPlus_1.7beta14.zip", "size": 1},
            {"name": "ShadowMountPlus_extra.zip", "size": 1},
        ]}
        with self.assertRaisesRegex(SystemExit, "Cannot pick"):
            payloads.pick_asset(payloads.SPECS[1], release)

    def test_zip_spec_directory_member_fails(self):
        blob = self._zip_bytes({"docs/": b""})
        with self.assertRaisesRegex(SystemExit, "directory entry"):
            self._fetch_archive(blob)

    def test_zip_spec_non_elf_member_fails(self):
        blob = self._zip_bytes({"shadowmountplus.elf": b"not an elf"})
        with self.assertRaisesRegex(SystemExit, "not an ELF image"):
            self._fetch_archive(blob)
        self.assertFalse((self.repo / "payloads-out" / "shadowmountplus.elf").exists())

    def test_zip_spec_rejects_path_traversal_and_absolute_members(self):
        elf = b"\x7fELF fixture"
        for name in ("../shadowmountplus.elf", "/shadowmountplus.elf",
                     "sub/../shadowmountplus.elf", "..\\shadowmountplus.elf"):
            blob = self._zip_bytes({name: elf})
            with self.subTest(name=name):
                with self.assertRaisesRegex(SystemExit, "unsafe (?:absolute )?archive member"):
                    self._fetch_archive(blob)

    def test_zip_spec_archive_size_limit(self):
        blob = self._zip_bytes({"shadowmountplus.elf": b"\x7fELF fixture"})
        with self.assertRaisesRegex(SystemExit, "payload limit"):
            self._fetch_archive(blob, size=payloads.MAX_PAYLOAD_BYTES + 1)

    def test_zip_spec_extracted_member_size_limit(self):
        elf = b"\x7fELF" + b"\0" * 1000
        blob = self._zip_bytes({"shadowmountplus.elf": elf})
        with mock.patch.object(payloads, "MAX_PAYLOAD_BYTES", 500):
            self.assertLess(len(blob), 500)
            with self.assertRaisesRegex(SystemExit, "payload limit"):
                self._fetch_archive(blob)
        self.assertFalse((self.repo / "payloads-out" / "shadowmountplus.elf").exists())

    def test_direct_elf_spec_behaviour_unchanged(self):
        self.assertEqual(len(payloads.SPECS), 2)
        self.assertIsNone(payloads.SPECS[0].archive_member)
        self.assertIsNotNone(payloads.SPECS[1].archive_member)
        elf = b"\x7fELF fixture direct"
        spec = payloads.SPECS[0]
        release = {"tag_name": "v0.1.1", "published_at": "2026-12-23T20:25:01Z",
                   "html_url": "https://example.invalid/release",
                   "assets": [{"name": "kstuff.elf", "size": len(elf),
                               "browser_download_url": "https://example.invalid/kstuff.elf"}]}
        directory = self.repo / "direct-out"
        with mock.patch.object(payloads, "resolve_release", return_value=release), \
                mock.patch.object(payloads, "download", return_value=elf), \
                mock.patch.object(payloads, "sidecar_digest", return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            lock = payloads.fetch([(spec, "v0.1.1")], None, directory)
        self.assertEqual((directory / "kstuff.elf").read_bytes(), elf)
        entry = lock["payloads"][0]
        self.assertEqual(set(entry), {
            "file", "label", "repo", "tag", "asset", "published_at",
            "release_url", "url", "size", "sha256", "upstream_sha256",
        })

    def test_sidecar_digest_parses_upstream_sha256_asset(self):
        digest = "53eafcda618a825c5e55a9c19a18eee2d8f9741a0256631288cf9d3cd579e1cd"
        release = {"assets": [
            {"name": "kstuff.elf", "browser_download_url": "https://example.invalid/kstuff.elf"},
            {"name": "kstuff.elf.sha256",
             "browser_download_url": "https://example.invalid/kstuff.elf.sha256"},
        ]}
        asset = release["assets"][0]
        with mock.patch.object(payloads, "download",
                               return_value=f"{digest}  kstuff.elf\n".encode()) as download:
            result = payloads.sidecar_digest(release, asset, None)
        self.assertEqual(result, digest)
        download.assert_called_once_with("https://example.invalid/kstuff.elf.sha256", None)

    def test_sidecar_digest_missing_returns_none_and_malformed_raises(self):
        asset = {"name": "kstuff.elf", "browser_download_url":
                 "https://example.invalid/kstuff.elf"}
        self.assertIsNone(payloads.sidecar_digest({"assets": [asset]}, asset, None))
        bad_release = {"assets": [asset,
            {"name": "kstuff.elf.sha256",
             "browser_download_url": "https://example.invalid/kstuff.elf.sha256"},
        ]}
        with mock.patch.object(payloads, "download", return_value=b"not a digest\n"):
            with self.assertRaisesRegex(SystemExit, "has no SHA-256 digest"):
                payloads.sidecar_digest(bad_release, asset, None)

    def _fetch_direct_with_sidecar(self, sidecar_text):
        elf = b"\x7fELF fixture direct kstuff"
        spec = payloads.SPECS[0]
        release = {"tag_name": "v0.1.1", "published_at": "2026-12-23T20:25:01Z",
                   "html_url": "https://example.invalid/release",
                   "assets": [
                       {"name": "kstuff.elf", "size": len(elf),
                        "browser_download_url": "https://example.invalid/kstuff.elf"},
                       {"name": "kstuff.elf.sha256",
                        "browser_download_url": "https://example.invalid/kstuff.elf.sha256"},
                   ]}
        def fake_download(url, token):
            if url.endswith(".sha256"):
                return sidecar_text
            return elf
        directory = self.repo / "direct-sidecar-out"
        with mock.patch.object(payloads, "resolve_release", return_value=release), \
                mock.patch.object(payloads, "download", side_effect=fake_download), \
                contextlib.redirect_stdout(io.StringIO()):
            lock = payloads.fetch([(spec, "v0.1.1")], None, directory)
        return lock, directory, elf

    def test_direct_spec_records_matching_sidecar_digest(self):
        elf = b"\x7fELF fixture direct kstuff"
        digest = hashlib.sha256(elf).hexdigest()
        lock, directory, _ = self._fetch_direct_with_sidecar(
            f"{digest}  kstuff.elf\n".encode())
        entry = lock["payloads"][0]
        self.assertEqual(entry["sha256"], digest)
        self.assertTrue(entry["upstream_sha256"])
        self.assertEqual((directory / "kstuff.elf").read_bytes(), elf)

    def test_direct_spec_rejects_mismatched_sidecar_digest(self):
        with self.assertRaisesRegex(SystemExit, "does not match the upstream"):
            self._fetch_direct_with_sidecar(("0" * 64 + "  kstuff.elf\n").encode())
        self.assertFalse((self.repo / "direct-sidecar-out" / "kstuff.elf").exists())

    def test_resolve_release_allows_prerelease_for_zip_spec(self):
        releases = [
            {"tag_name": "1.7beta14a", "draft": True, "prerelease": True,
             "published_at": "2026-12-24T00:00:00Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta14a.zip", "size": 1}]},
            {"tag_name": "1.7beta14", "draft": False, "prerelease": True,
             "published_at": "2026-12-23T19:38:55Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta14.zip", "size": 1}]},
            {"tag_name": "1.7beta11", "draft": False, "prerelease": False,
             "published_at": "2026-10-29T21:22:45Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta11.zip", "size": 1}]},
        ]
        with mock.patch.object(payloads, "api_json", return_value=releases) as api:
            release = payloads.resolve_release(payloads.SPECS[1], "", None)
        self.assertEqual(release["tag_name"], "1.7beta14")
        api.assert_called_once_with(
            "/repos/drakmor/ShadowMountPlus/releases?per_page=100", None)

    def test_resolve_release_skips_newest_assetless_release(self):
        releases = [
            {"tag_name": "1.7beta14a", "draft": False, "prerelease": True,
             "published_at": "2026-12-24T00:00:00Z", "assets": []},
            {"tag_name": "1.7beta14", "draft": False, "prerelease": True,
             "published_at": "2026-12-23T19:38:55Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta14.zip", "size": 1}]},
        ]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            release = payloads.resolve_release(payloads.SPECS[1], "", None,
                                               releases=releases)
        self.assertEqual(release["tag_name"], "1.7beta14")
        output = stdout.getvalue()
        self.assertIn("skipping drakmor/ShadowMountPlus 1.7beta14a", output)
        self.assertIn("publishes no assets", output)
        self.assertIn("selected usable release 1.7beta14", output)

    def test_resolve_release_skips_mismatched_asset_release(self):
        releases = [
            {"tag_name": "1.7beta14a", "draft": False, "prerelease": True,
             "published_at": "2026-12-24T00:00:00Z",
             "assets": [{"name": "notes.txt", "size": 3}]},
            {"tag_name": "1.7beta14", "draft": False, "prerelease": True,
             "published_at": "2026-12-23T19:38:55Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta14.zip", "size": 1}]},
        ]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            release = payloads.resolve_release(payloads.SPECS[1], "", None,
                                               releases=releases)
        self.assertEqual(release["tag_name"], "1.7beta14")
        self.assertIn("has no matching asset", stdout.getvalue())

    def test_resolve_release_skips_release_with_ambiguous_assets(self):
        releases = [
            {"tag_name": "1.7beta14a", "draft": False, "prerelease": True,
             "published_at": "2026-12-24T00:00:00Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta14a.zip", "size": 1},
                        {"name": "ShadowMountPlus_extra.zip", "size": 1}]},
            {"tag_name": "1.7beta14", "draft": False, "prerelease": True,
             "published_at": "2026-12-23T19:38:55Z",
             "assets": [{"name": "ShadowMountPlus_1.7beta14.zip", "size": 1}]},
        ]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            release = payloads.resolve_release(payloads.SPECS[1], "", None,
                                               releases=releases)
        self.assertEqual(release["tag_name"], "1.7beta14")
        self.assertIn("has multiple matching assets", stdout.getvalue())

    def test_resolve_release_errors_when_no_release_has_usable_asset(self):
        releases = [
            {"tag_name": "1.7beta14a", "draft": False, "prerelease": True,
             "published_at": "2026-12-24T00:00:00Z", "assets": []},
            {"tag_name": "1.7beta13", "draft": False, "prerelease": True,
             "published_at": "2026-12-22T16:50:10Z",
             "assets": [{"name": "README.md", "size": 1}]},
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "no release with a usable asset"):
                payloads.resolve_release(payloads.SPECS[1], "", None,
                                         releases=releases)

    def test_pinned_assetless_tag_still_errors(self):
        release = {"tag_name": "1.7beta14", "draft": False, "prerelease": True,
                   "assets": []}
        directory = self.repo / "pinned-out"
        with mock.patch.object(payloads, "api_json", return_value=release) as api:
            with self.assertRaisesRegex(SystemExit, "publishes no assets"):
                payloads.fetch([(payloads.SPECS[1], "1.7beta14")], None, directory)
        api.assert_called_once_with(
            "/repos/drakmor/ShadowMountPlus/releases/tags/1.7beta14", None)

    def test_resolve_release_uses_latest_stable_for_direct_spec(self):
        spec = payloads.SPECS[0]
        releases = [
            {"tag_name": "v0.1.2-rc1", "draft": False, "prerelease": True,
             "published_at": "2026-12-24T00:00:00Z",
             "assets": [{"name": "kstuff.elf", "size": 1}]},
            {"tag_name": "v0.1.1", "draft": False, "prerelease": False,
             "published_at": "2026-12-23T20:25:01Z",
             "assets": [{"name": "kstuff.elf", "size": 1}]},
        ]
        with mock.patch.object(payloads, "api_json", return_value=releases) as api:
            result = payloads.resolve_release(spec, "", None)
        self.assertEqual(result["tag_name"], "v0.1.1")
        api.assert_called_once_with(
            "/repos/Fenix46/kstuff-ng-14.xx/releases?per_page=100", None)

    def test_direct_spec_skips_release_with_wrong_asset(self):
        releases = [
            {"tag_name": "v0.1.2", "draft": False, "prerelease": False,
             "published_at": "2026-12-24T00:00:00Z",
             "assets": [{"name": "kstuff-windows.exe", "size": 1}]},
            {"tag_name": "v0.1.1", "draft": False, "prerelease": False,
             "published_at": "2026-12-23T20:25:01Z",
             "assets": [{"name": "kstuff.elf", "size": 1}]},
        ]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            result = payloads.resolve_release(payloads.SPECS[0], "", None,
                                              releases=releases)
        self.assertEqual(result["tag_name"], "v0.1.1")
        self.assertIn("skipping Fenix46/kstuff-ng-14.xx v0.1.2", stdout.getvalue())

    def test_resolve_release_explicit_tag_uses_tag_endpoint(self):
        release = {"tag_name": "1.7beta14", "draft": False, "prerelease": True}
        with mock.patch.object(payloads, "api_json", return_value=release) as api:
            result = payloads.resolve_release(payloads.SPECS[1], "1.7beta14", None)
        self.assertEqual(result, release)
        api.assert_called_once_with(
            "/repos/drakmor/ShadowMountPlus/releases/tags/1.7beta14", None)

    def test_existing_payload_tag_flags_still_parse(self):
        args = payloads.parse_args([
            "--kstuff", "v2", "--shadowmountplus", "v3",
            "--summary", "/tmp/lock.json", "--print-json",
        ])
        self.assertFalse(hasattr(args, "nanodns"))
        self.assertEqual(args.kstuffng, "v2")
        self.assertEqual(args.shadowmountplus, "v3")
        self.assertEqual(args.summary, "/tmp/lock.json")
        self.assertTrue(args.print_json)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                payloads.parse_args(["--nanodns", "0.4"])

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
                "--kstuff", "v0.1.7",
                "--shadowmountplus", "1.7beta14a",
                "--payload-dir", str(payload_dir),
                "--summary", str(summary),
                "--github-output", str(github_output),
                "--print-json",
            ])
        self.assertEqual(code, 0)
        lock = json.loads(summary.read_text())
        expected_tag = (
            "esp32-n16r8-kstuff-ng-v0.1.7-shadowmountplus-1.7beta14a"
            f"-elnino-{self.elnino_commit[:7]}"
        )
        self.assertEqual(lock["elnino_commit"], self.elnino_commit)
        self.assertEqual(lock["static_bytes"], self.expected_static)
        self.assertEqual(lock["release_tag"], expected_tag)
        self.assertEqual(
            lock["payload_bytes"],
            sum(entry["size"] for entry in lock["payloads"]),
        )
        self.assertEqual(len(lock["payloads"]), 2)
        self.assertEqual({entry["file"] for entry in lock["payloads"]},
                         set(payloads.prepare.UPSTREAM))
        output = github_output.read_text()
        self.assertIn(f"tag={expected_tag}\n", output)
        self.assertIn(" + ElNino ", output)
        self.assertIn(expected_tag, stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
