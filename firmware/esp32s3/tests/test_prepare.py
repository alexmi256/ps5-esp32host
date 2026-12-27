import hashlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PREPARE_PATH = PROJECT / "tools" / "prepare.py"
SPEC = importlib.util.spec_from_file_location("prepare", PREPARE_PATH)
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)

LOGO_LINE = b'          <img class="project-logo" src="project-logo.png" alt="ElNino" />\n'


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.project = self.repo / "firmware" / "esp32s3"
        self.project.mkdir(parents=True)
        shutil.copyfile(PROJECT / "partitions.csv", self.project / "partitions.csv")
        self.overlay = (
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];\n"
            b"async function elnino_send_payloads() {}\n"
        )
        self._write(self.project / "elnino-overlay" / "payload-sender.js",
                    self.overlay)

        self._write(self.repo / "index.html", b"root index")
        self._write(self.repo / "src" / "app.js", b"root app")
        self._write(self.repo / "offsets" / "1.00.js", b"root offsets")

        payloads = {
            "elfldr-ps5-1360.elf": b"\x7fELF fixture ps5 elfldr",
            "kexp_2026_05_25.bin": b"fixture kexp",
            "hello_world.elf": b"\x7fELF fixture hello world",
            "shadowmountplus.elf": b"\x7fELF fixture shadowmountplus",
            "kstuff.elf": b"\x7fELF fixture kstuff",
        }
        for name, data in payloads.items():
            self._write(self.repo / "payloads" / name, data)
        lock = {"payloads": []}
        for name in prepare.UPSTREAM:
            data = payloads[name]
            lock["payloads"].append({
                "file": name,
                "label": name,
                "repo": "fixture/" + name,
                "tag": "v1",
                "asset": name,
                "release_url": "https://example.invalid/" + name,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            })
        self._write(self.repo / "payloads" / "payloads.lock.json",
                    (json.dumps(lock) + "\n").encode())

        self.elnino = self.repo / "elnino"
        self.elnino_index = (
            b"<!doctype html>\n<html>\n<body>\n" + LOGO_LINE +
            b"  <h1>ElNino</h1>\n</body>\n</html>\n"
        )
        self.elnino_files = {
            "index.html": self.elnino_index,
            "styles.css": b"body { color: white; }\n",
            "elfldr.elf": b"\x7fELF fixture elnino elfldr",
            "project-logo.png": b"large logo bytes",
            "README.md": b"upstream readme",
            "src/main.js": (
                b"async function main() {\r\n"
                b"  await load_script('src/core.js');\r\n"
                b"  await load_script('src/userland.js');\r\n"
                b"  await load_script('src/webkit/fontranges-entry.js');\r\n"
                b"  const result = await fontranges_main();\r\n"
                b"  show_success();\r\n"
                b"  logger.info(`pid = ${result.verdict}`);\r\n"
                b"  const pmUrl = 'https://raw.githubusercontent.com/BreadJS/elnino/main/payloads/pldmgr_v0.6.6.elf';\r\n"
                b"  window.location.href = 'http://127.0.0.1:9021/?uri=' + encodeURIComponent(pmUrl);\r\n"
                b"}\r\n"
            ),
            "src/core.js": b"core",
            "src/native/boot.fast.js": b"boot fast",
            "src/native/boot.js": b"duplicate boot",
            "src/native/boot.original.js": b"original boot",
            "src/poc/payload.js": b"payload",
            "src/firmware/offsets/14.00.js": b"offsets",
            "src/firmware/calibration/14.00.js": b"calibration",
            "src/firmware/offsets/14.40.js": b"offsets 14.40",
            "src/firmware/calibration/14.40.js": b"calibration 14.40",
            "src/firmware/offsets/14.42.js": b"offsets 14.42",
            "src/firmware/calibration/14.42.js": b"calibration 14.42",
            "src/webkit/arw.js": b"arw",
            "src/webkit/fontranges-entry.js": b"fontranges",
            "LICENSE": b"upstream license",
            "payloads/pldmgr_v0.6.6.elf": b"\x7fELF fixture pldmgr",
            "tools/host.js": b"upstream local host helper",
            "start.sh": b"#!/usr/bin/env bash\n",
            "certs/localhost.pem": b"local node host certificate",
        }
        for relative, data in self.elnino_files.items():
            self._write(self.elnino / relative, data)
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                  "commit", "-q", "-m", "fixture")
        self.elnino_commit = self._git("rev-parse", "HEAD").decode().strip()

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode()
        path.write_bytes(data)

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.elnino), *args], check=True,
                              capture_output=True).stdout

    def test_stages_pruned_elnino_with_stripped_logo(self):
        prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        site = self.project / "site"

        staged = {path.relative_to(site).as_posix()
                  for path in site.rglob("*") if path.is_file()}
        self.assertEqual(staged, {
            "index.html",
            "src/app.js",
            "offsets/1.00.js",
            "payloads/elfldr-ps5-1360.elf",
            "payloads/kexp_2026_05_25.bin",
            "payloads/hello_world.elf",
            "payloads/shadowmountplus.elf",
            "payloads/kstuff.elf",
            "elnino/index.html",
            "elnino/styles.css",
            "elnino/elfldr.elf",
            "elnino/src/main.js",
            "elnino/src/core.js",
            "elnino/src/native/boot.fast.js",
            "elnino/src/firmware/offsets/14.00.js",
            "elnino/src/firmware/calibration/14.00.js",
            "elnino/src/firmware/offsets/14.40.js",
            "elnino/src/firmware/calibration/14.40.js",
            "elnino/src/firmware/offsets/14.42.js",
            "elnino/src/firmware/calibration/14.42.js",
            "elnino/src/webkit/arw.js",
            "elnino/src/webkit/fontranges-entry.js",
            "elnino/src/payload-sender.js",
        })
        for omitted in ("project-logo.png", "README.md", "LICENSE",
                        "payloads/pldmgr_v0.6.6.elf", "src/native/boot.js",
                        "src/native/boot.original.js", "src/poc/payload.js",
                        "tools/host.js", "start.sh", "certs/localhost.pem"):
            self.assertFalse((site / "elnino" / omitted).exists(), omitted)

        staged_index = (site / "elnino" / "index.html").read_bytes()
        self.assertNotIn(b"project-logo", staged_index)
        self.assertNotIn(LOGO_LINE, staged_index)
        self.assertEqual(staged_index, self.elnino_index.replace(LOGO_LINE, b""))
        self.assertEqual((self.elnino / "index.html").read_bytes(), self.elnino_index)
        self.assertEqual((site / "elnino" / "elfldr.elf").read_bytes(),
                         b"\x7fELF fixture elnino elfldr")
        self.assertEqual((site / "elnino" / "src" / "native" / "boot.fast.js").read_bytes(),
                         b"boot fast")
        self.assertEqual((site / "elnino" / "src" / "payload-sender.js").read_bytes(),
                         self.overlay)
        self.assertEqual((self.project / "elnino-overlay" / "payload-sender.js").read_bytes(),
                         self.overlay)

        elnino_main = self.elnino_files["src/main.js"]
        expected_main = elnino_main.replace(
            b"  await load_script('src/userland.js');\r\n",
            b"  await load_script('src/userland.js');\r\n"
            b"  await load_script('src/payload-sender.js');\r\n",
        ).replace(
            b"  logger.info(`pid = ${result.verdict}`);\r\n",
            b"  logger.info(`pid = ${result.verdict}`);\r\n"
            b"  await elnino_send_payloads();\r\n"
            b"  // Offline ESP32 host: skip upstream Payload Manager autoload\r\n"
            b"  // (raw.githubusercontent.com is unreachable); keep our relay overlay active.\r\n"
            b"  return;\r\n",
        )
        staged_main = (site / "elnino" / "src" / "main.js").read_bytes()
        self.assertEqual(staged_main, expected_main)
        self.assertLess(staged_main.index(b"await elnino_send_payloads();"),
                        staged_main.index(b"return;"))
        self.assertLess(staged_main.index(b"return;"),
                        staged_main.index(b"raw.githubusercontent.com/BreadJS/elnino"))
        self.assertEqual((self.elnino / "src" / "main.js").read_bytes(),
                         elnino_main)

        manifest = json.loads((self.project / "build-manifest.json").read_text())
        self.assertIsInstance(manifest, list)
        self.assertEqual({entry["path"] for entry in manifest}, staged)
        for entry in manifest:
            data = (site / entry["path"]).read_bytes()
            self.assertEqual(entry["bytes"], len(data), entry["path"])
            self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest(),
                             entry["path"])

        elnino_manifest = {
            entry["path"]: {"path": entry["path"], "bytes": entry["bytes"],
                            "sha256": entry["sha256"]}
            for entry in manifest if entry["path"].startswith("elnino/")
        }
        elnino_lock = json.loads((self.project / "elnino.lock.json").read_text())
        self.assertEqual(set(elnino_lock), {"commit", "files", "overlay_files"})
        self.assertEqual(elnino_lock["commit"], self.elnino_commit)
        self.assertEqual(len(elnino_lock["commit"]), 40)
        self.assertEqual({entry["path"]: entry for entry in elnino_lock["files"]},
                         elnino_manifest)
        self.assertEqual(elnino_lock["overlay_files"],
                         [elnino_manifest["elnino/src/payload-sender.js"]])
        index_entry = elnino_manifest["elnino/index.html"]
        self.assertEqual(index_entry["sha256"], hashlib.sha256(staged_index).hexdigest())
        self.assertNotEqual(index_entry["sha256"],
                            hashlib.sha256(self.elnino_index).hexdigest())

    def test_missing_elnino_index_raises_clear_error(self):
        (self.elnino / "index.html").unlink()
        with self.assertRaisesRegex(SystemExit, r"elnino/index\.html.*submodule"):
            prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        self.assertFalse((self.project / "site").exists())

    def test_missing_logo_line_raises_clear_error(self):
        changed = self.elnino_index.replace(LOGO_LINE, b"")
        self._write(self.elnino / "index.html", changed)
        with self.assertRaisesRegex(SystemExit, "ElNino logo line"):
            prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        self.assertFalse((self.project / "site").exists())

    def test_missing_main_js_anchor_raises_clear_error(self):
        changed = self.elnino_files["src/main.js"].replace(
            b"  await load_script('src/userland.js');\r\n", b"")
        self._write(self.elnino / "src" / "main.js", changed)
        with self.assertRaisesRegex(
                SystemExit, r"elnino/src/main\.js.*upstream layout changed"):
            prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        self.assertFalse((self.project / "site").exists())

    def test_missing_main_js_success_anchor_raises_clear_error(self):
        changed = self.elnino_files["src/main.js"].replace(
            b"  logger.info(`pid = ${result.verdict}`);\r\n", b"")
        self._write(self.elnino / "src" / "main.js", changed)
        with self.assertRaisesRegex(
                SystemExit, r"elnino/src/main\.js.*upstream layout changed"):
            prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        self.assertFalse((self.project / "site").exists())

    def test_missing_main_js_pldmgr_anchor_raises_clear_error(self):
        changed = self.elnino_files["src/main.js"].replace(
            b"raw.githubusercontent.com/BreadJS/elnino", b"example.invalid")
        self._write(self.elnino / "src" / "main.js", changed)
        with self.assertRaisesRegex(
                SystemExit, r"Payload Manager autoload.*upstream layout changed"):
            prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        self.assertFalse((self.project / "site").exists())

    def test_missing_overlay_source_raises_clear_error(self):
        (self.project / "elnino-overlay" / "payload-sender.js").unlink()
        with self.assertRaisesRegex(SystemExit, "Missing or symlinked source"):
            prepare.prepare(project=self.project, repo=self.repo, generate_cert=False)
        self.assertFalse((self.project / "site").exists())

    def test_repository_overlay_sends_expected_sequence(self):
        overlay = (PROJECT / "elnino-overlay" / "payload-sender.js").read_text(
            encoding="utf-8")
        for forbidden in ("native_syscall", "SYSCALL", "send_network", "arena_",
                          "malloc(", "write_buffer", "socket"):
            self.assertNotIn(forbidden, overlay)
        self.assertIn("ELNINO_INITIAL_DELAY_MS = 15000;", overlay)
        self.assertIn("ELNINO_PAYLOAD_PAUSE_MS = 10000;", overlay)
        self.assertIn("ELNINO_RELAY_POLL_INTERVAL_MS = 1000;", overlay)
        self.assertIn("ELNINO_RELAY_POLL_TIMEOUT_MS = 60000;", overlay)
        self.assertIn(
            "const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];",
            overlay)
        self.assertIn(
            "await fetch('/send-payloads?file=' + encodeURIComponent(name), "
            "{cache: 'no-store'})", overlay)
        self.assertIn("'/relay-status?file=' + encodeURIComponent(name)", overlay)
        self.assertIn("status.file === name", overlay)
        self.assertIn("status.state === 'done' || status.state === 'error'", overlay)
        self.assertNotIn("elnino_wait_for_elfldr", overlay)
        body = overlay[overlay.index("async function elnino_send_payloads()"):]
        initial = body.index("await elnino_sleep(ELNINO_INITIAL_DELAY_MS);")
        loop = body.index(
            "for (let index = 0; index < ELNINO_AUTO_PAYLOADS.length; index++)")
        name = body.index("const name = ELNINO_AUTO_PAYLOADS[index];")
        request = body.index("await elnino_request_payload(name);")
        wait = body.index("await elnino_wait_for_relay(name);")
        pause_if = body.index("if (index + 1 < ELNINO_AUTO_PAYLOADS.length)")
        pause = body.index("await elnino_sleep(ELNINO_PAYLOAD_PAUSE_MS);")
        self.assertLess(initial, loop)
        self.assertLess(loop, name)
        self.assertLess(name, request)
        self.assertLess(request, wait)
        self.assertLess(wait, pause_if)
        self.assertLess(pause_if, pause)
        self.assertEqual(body.count("await elnino_request_payload("), 1)
        self.assertEqual(body.count("await elnino_wait_for_relay("), 1)
        self.assertEqual(body.count("await elnino_sleep(ELNINO_PAYLOAD_PAUSE_MS);"), 1)
        self.assertNotIn("elnino_request_payload('hello_world.elf')", overlay)
        self.assertNotIn("elnino_wait_for_relay('hello_world.elf')", overlay)
        self.assertIn("hello_world.elf", overlay)
        self.assertIn("shadowmountplus.elf", overlay)
        self.assertNotIn("nanodns", overlay.lower())
        self.assertIn("await response.text()", overlay)
        self.assertIn("logger.error(elnino_error_text(error));", overlay)
        self.assertNotIn("Failed to queue kstuff.elf: ${", overlay)

    def test_noshadowmount_omits_shadow_and_rewrites_overlay_list(self):
        prepare.prepare(project=self.project, repo=self.repo, generate_cert=False,
                        variant="noshadowmount")
        site = self.project / "site"

        staged = {path.relative_to(site).as_posix()
                  for path in site.rglob("*") if path.is_file()}
        self.assertEqual(staged, {
            "index.html",
            "src/app.js",
            "offsets/1.00.js",
            "payloads/elfldr-ps5-1360.elf",
            "payloads/kexp_2026_05_25.bin",
            "payloads/hello_world.elf",
            "payloads/kstuff.elf",
            "elnino/index.html",
            "elnino/styles.css",
            "elnino/elfldr.elf",
            "elnino/src/main.js",
            "elnino/src/core.js",
            "elnino/src/native/boot.fast.js",
            "elnino/src/firmware/offsets/14.00.js",
            "elnino/src/firmware/calibration/14.00.js",
            "elnino/src/firmware/offsets/14.40.js",
            "elnino/src/firmware/calibration/14.40.js",
            "elnino/src/firmware/offsets/14.42.js",
            "elnino/src/firmware/calibration/14.42.js",
            "elnino/src/webkit/arw.js",
            "elnino/src/webkit/fontranges-entry.js",
            "elnino/src/payload-sender.js",
        })
        self.assertFalse((site / "payloads" / "shadowmountplus.elf").exists())
        self.assertEqual((site / "payloads" / "kstuff.elf").read_bytes(),
                         b"\x7fELF fixture kstuff")
        self.assertEqual((site / "payloads" / "hello_world.elf").read_bytes(),
                         b"\x7fELF fixture hello world")

        staged_overlay = (site / "elnino" / "src" / "payload-sender.js").read_bytes()
        expected_overlay = self.overlay.replace(
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];",
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf'];",
        )
        self.assertEqual(staged_overlay, expected_overlay)
        self.assertNotIn(b"shadowmountplus.elf", staged_overlay)
        self.assertEqual(
            (self.project / "elnino-overlay" / "payload-sender.js").read_bytes(),
            self.overlay)

        manifest = json.loads((self.project / "build-manifest.json").read_text())
        paths = {entry["path"] for entry in manifest}
        self.assertEqual(paths, staged)
        self.assertNotIn("payloads/shadowmountplus.elf", paths)
        for entry in manifest:
            data = (site / entry["path"]).read_bytes()
            self.assertEqual(entry["bytes"], len(data), entry["path"])
            self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest(),
                             entry["path"])
        elnino_lock = json.loads((self.project / "elnino.lock.json").read_text())
        overlay_entry = [entry for entry in elnino_lock["overlay_files"]
                         if entry["path"] == "elnino/src/payload-sender.js"]
        self.assertEqual(len(overlay_entry), 1)
        self.assertEqual(overlay_entry[0]["sha256"],
                         hashlib.sha256(staged_overlay).hexdigest())
        self.assertEqual(overlay_entry[0]["bytes"], len(staged_overlay))

    def test_noshadowmount_missing_overlay_anchor_fails_clear_error(self):
        self._write(self.project / "elnino-overlay" / "payload-sender.js",
                    b"async function elnino_send_payloads() {}\n")
        with self.assertRaisesRegex(
                SystemExit, r"ELNINO_AUTO_PAYLOADS.*payload-sender overlay"):
            prepare.prepare(project=self.project, repo=self.repo,
                            generate_cert=False, variant="noshadowmount")
        self.assertFalse((self.project / "site").exists())

    def test_unknown_variant_raises_clear_error(self):
        with self.assertRaisesRegex(SystemExit, r"Unknown firmware variant"):
            prepare.prepare(project=self.project, repo=self.repo,
                            generate_cert=False, variant="bogus")
        self.assertFalse((self.project / "site").exists())

    def test_noshadowmount_overlay_patch_preserves_indent_and_eol(self):
        data = (
            b"class X {\r\n"
            b"  const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];\r\n"
            b"}\r\n"
        )
        patched = prepare.patch_elnino_overlay_auto_payloads(data)
        self.assertEqual(
            patched,
            b"class X {\r\n"
            b"  const ELNINO_AUTO_PAYLOADS = ['kstuff.elf'];\r\n"
            b"}\r\n",
        )

    def test_committed_and_upstream_payload_lists_omit_nanodns(self):
        self.assertNotIn("nanodns.elf", prepare.PAYLOADS)
        self.assertNotIn("nanodns.elf", prepare.UPSTREAM)
        self.assertEqual(set(prepare.UPSTREAM),
                         {"shadowmountplus.elf", "kstuff.elf"})


if __name__ == "__main__":
    unittest.main()
