import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import importlib.util

PROJECT = Path(__file__).resolve().parents[1]
PACKAGE_PATH = PROJECT / "tools" / "package.py"
SPEC = importlib.util.spec_from_file_location("package", PACKAGE_PATH)
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.project = self.repo / "firmware" / "esp32s3"
        self.build = self.project / "build"
        self._write(self.project / "tools" / "flash.py", b"# flash helper\n")
        self._write(self.project / "FLASHING.md", b"# flashing\n")
        self._write(self.project / "build-manifest.json", b"[]\n")
        self._write(self.project / "elnino.lock.json",
                    json.dumps({"commit": "e" * 40, "files": [],
                                "overlay_files": []}) + "\n")
        self.lock_entries = [
            {
                "file": "kstuff.elf",
                "label": "kstuff-ng",
                "tag": "v0.1.4-151f3d3",
                "size": 2031528,
                "sha256": "1" * 64,
            },
            {
                "file": "shadowmountplus.elf",
                "label": "ShadowMountPlus",
                "tag": "1.7beta14a",
                "size": 3643120,
                "sha256": "2" * 64,
            },
        ]
        self.lock_data = {
            "payloads": self.lock_entries,
            "static_bytes": 2255402,
            "payload_bytes": 2031528 + 3643120,
            "elnino_commit": "e" * 40,
            "release_tag": "fixture-release",
        }
        self._write(self.repo / "payloads" / "payloads.lock.json",
                    json.dumps(self.lock_data, indent=2) + "\n")
        self._write(self.build / "bootloader.bin", b"boot")
        self._write(self.build / "app.bin", b"app")
        config = {
            "flash_settings": {
                "flash_mode": "dio",
                "flash_freq": "80m",
                "flash_size": "16MB",
            },
            "extra_esptool_args": {"chip": "esp32s3"},
            "flash_files": {"0x0": "bootloader.bin", "0x10000": "app.bin"},
        }
        self._write(self.build / "flasher_args.json",
                    json.dumps(config) + "\n")

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode()
        path.write_bytes(data)

    def _fake_run(self, args, check=False):
        output = Path(args[args.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"fake merged image")
        return mock.Mock(returncode=0)

    def _package(self, variant):
        stdout = io.StringIO()
        with mock.patch.object(package, "PROJECT", self.project), \
                mock.patch.object(package.subprocess, "run",
                                  side_effect=self._fake_run) as run, \
                contextlib.redirect_stdout(stdout):
            package.package(build=self.build, variant=variant)
        return stdout.getvalue(), run

    def test_full_package_copies_payload_lock_and_prints_variant(self):
        output, _ = self._package("full")
        dist = self.project / "dist"
        copied = json.loads((dist / "payloads.lock.json").read_text())
        self.assertEqual(copied, self.lock_data)
        self.assertIn("Variant: full", output)
        self.assertTrue((dist / "ps5-host-n16r8.bin").is_file())
        with zipfile.ZipFile(dist / "ps5-host-n16r8.zip") as archive:
            self.assertEqual(sorted(archive.namelist()),
                             sorted(["ps5-host-n16r8.bin", "SHA256SUMS",
                                     "flash.py", "build-manifest.json",
                                     "FLASHING.md", "payloads.lock.json",
                                     "elnino.lock.json"]))

    def test_noshadowmount_package_filters_shadow_from_dist_lock(self):
        output, _ = self._package("noshadowmount")
        dist = self.project / "dist"
        lock = json.loads((dist / "payloads.lock.json").read_text())
        self.assertEqual([entry["file"] for entry in lock["payloads"]],
                         ["kstuff.elf"])
        self.assertEqual(lock["payload_bytes"], 2031528)
        self.assertEqual(lock["static_bytes"], 2255402)
        self.assertEqual(lock["elnino_commit"], "e" * 40)
        self.assertEqual(lock["release_tag"], "fixture-release")
        self.assertIn("Variant: noshadowmount", output)
        self.assertTrue((dist / "ps5-host-n16r8.bin").is_file())
        self.assertTrue((dist / "ps5-host-n16r8.zip").is_file())
        with zipfile.ZipFile(dist / "ps5-host-n16r8.zip") as archive:
            self.assertIn("payloads.lock.json", archive.namelist())
        source = json.loads(
            (self.repo / "payloads" / "payloads.lock.json").read_text())
        self.assertEqual([entry["file"] for entry in source["payloads"]],
                         ["kstuff.elf", "shadowmountplus.elf"])

    def test_noshadowmount_accepts_already_filtered_source_lock(self):
        self.lock_data["payloads"] = [self.lock_entries[0]]
        self.lock_data["payload_bytes"] = 2031528
        self._write(self.repo / "payloads" / "payloads.lock.json",
                    json.dumps(self.lock_data) + "\n")
        output, _ = self._package("noshadowmount")
        lock = json.loads(
            (self.project / "dist" / "payloads.lock.json").read_text())
        self.assertEqual([entry["file"] for entry in lock["payloads"]],
                         ["kstuff.elf"])
        self.assertEqual(lock["payload_bytes"], 2031528)
        self.assertIn("Variant: noshadowmount", output)

    def test_cli_accepts_variant_and_build_directory(self):
        args = package.parse_args([str(self.build), "--variant", "noshadowmount"])
        self.assertEqual(args.build, str(self.build))
        self.assertEqual(args.variant, "noshadowmount")
        args = package.parse_args([])
        self.assertEqual(args.variant, "full")


if __name__ == "__main__":
    unittest.main()
