import hashlib
import importlib.util
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
VERIFY_PATH = PROJECT / "tools" / "verify_package.py"
SPEC = importlib.util.spec_from_file_location("verify_package", VERIFY_PATH)
verify_package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_package)


class VerifyPackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "firmware" / "esp32s3"
        self.dist = self.project / "dist"
        self.site = self.project / "site"
        self.dist.mkdir(parents=True)
        self.site.mkdir(parents=True)
        image = self.dist / verify_package.IMAGE_NAME
        with image.open("wb") as handle:
            handle.truncate(verify_package.IMAGE_SIZE)
        self.elnino_files = {
            relative: ("fixture " + relative).encode()
            for relative in verify_package.REQUIRED_ELNINO_FILES
        }
        self.elnino_files["src/main.js"] = b"fixture main"
        self.elnino_files["src/payload-sender.js"] = (
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];\n"
        )
        self.payloads = {
            "kstuff.elf": b"\x7fELF fixture payload",
            "shadowmountplus.elf": b"\x7fELF fixture shadow payload",
        }
        self.committed_payloads = {
            "hello_world.elf": b"\x7fELF fixture hello world ioctl",
        }
        self.elnino_commit = "a" * 40
        self.rebuild()

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode()
        path.write_bytes(data)

    def _sha(self, data):
        return hashlib.sha256(data).hexdigest()

    def rebuild(self):
        elnino_site = self.site / "elnino"
        if elnino_site.exists():
            shutil.rmtree(elnino_site)
        payloads_site = self.site / "payloads"
        if payloads_site.exists():
            shutil.rmtree(payloads_site)
        manifest = []
        elnino_lock_files = []
        for relative, data in self.elnino_files.items():
            path = "elnino/" + relative
            self._write(self.site / path, data)
            entry = {"path": path, "bytes": len(data), "sha256": self._sha(data)}
            manifest.append(entry)
            elnino_lock_files.append(dict(entry))

        payload_lock_entries = []
        for name, data in self.payloads.items():
            path = "payloads/" + name
            self._write(self.site / path, data)
            digest = self._sha(data)
            manifest.append({"path": path, "bytes": len(data), "sha256": digest})
            payload_lock_entries.append({"file": name, "sha256": digest})

        for name, data in self.committed_payloads.items():
            path = "payloads/" + name
            self._write(self.site / path, data)
            manifest.append({"path": path, "bytes": len(data),
                             "sha256": self._sha(data)})

        image = self.dist / verify_package.IMAGE_NAME
        (self.dist / "SHA256SUMS").write_text(
            f"{self._sha(image.read_bytes())}  {verify_package.IMAGE_NAME}\n",
            encoding="ascii")
        (self.dist / "build-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        payload_lock = {
            "payloads": payload_lock_entries,
            "elnino_commit": self.elnino_commit,
            "release_tag": "fixture-tag",
        }
        (self.dist / "payloads.lock.json").write_text(
            json.dumps(payload_lock, indent=2) + "\n", encoding="utf-8")
        overlay_paths = set(verify_package.REQUIRED_ELNINO_OVERLAY_FILES)
        elnino_lock = {
            "commit": self.elnino_commit,
            "files": sorted(elnino_lock_files, key=lambda entry: entry["path"]),
            "overlay_files": sorted(
                (dict(entry) for entry in elnino_lock_files
                 if entry["path"] in overlay_paths),
                key=lambda entry: entry["path"]),
        }
        (self.dist / "elnino.lock.json").write_text(
            json.dumps(elnino_lock, indent=2) + "\n", encoding="utf-8")
        self._write(self.dist / "flash.py", "# fixture flash helper\n")
        self._write(self.dist / "FLASHING.md", "# fixture flashing notes\n")
        self._write_zip()

    def _write_zip(self):
        with zipfile.ZipFile(self.dist / verify_package.ZIP_NAME, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            for name in verify_package.ZIP_MEMBERS:
                archive.write(self.dist / name, name)

    def _make_noshadowmount(self):
        del self.payloads["shadowmountplus.elf"]
        self.elnino_files["src/payload-sender.js"] = (
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf'];\n"
        )
        self.rebuild()

    def test_passing_fixture(self):
        verify_package.verify(self.project)

    def test_noshadowmount_package_passes(self):
        self._make_noshadowmount()
        verify_package.verify(self.project, variant="noshadowmount")

    def test_full_missing_shadow_lock_fails(self):
        self._make_noshadowmount()
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"payloads\.lock\.json is missing required payload "
                r"shadowmountplus\.elf for variant full"):
            verify_package.verify(self.project)

    def test_full_shadow_missing_from_manifest_fails(self):
        manifest_path = self.dist / "build-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = [entry for entry in manifest
                    if entry["path"] != "payloads/shadowmountplus.elf"]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n",
                                 encoding="utf-8")
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"payload payloads/shadowmountplus\.elf is missing from "
                r"build-manifest\.json"):
            verify_package.verify(self.project)

    def test_noshadowmount_shadow_in_dist_lock_fails(self):
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"payloads\.lock\.json must not include shadowmountplus\.elf "
                r"for variant noshadowmount"):
            verify_package.verify(self.project, variant="noshadowmount")

    def test_noshadowmount_shadow_in_manifest_fails(self):
        self._make_noshadowmount()
        manifest_path = self.dist / "build-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest.append({"path": "payloads/shadowmountplus.elf", "bytes": 1,
                         "sha256": "0" * 64})
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n",
                                 encoding="utf-8")
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"build-manifest\.json must not include "
                r"payloads/shadowmountplus\.elf for variant noshadowmount"):
            verify_package.verify(self.project, variant="noshadowmount")

    def test_noshadowmount_shadow_in_site_fails(self):
        self._make_noshadowmount()
        self._write(self.site / "payloads" / "shadowmountplus.elf",
                    b"\x7fELF stray shadow")
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"staged site must not include "
                r"payloads/shadowmountplus\.elf for variant noshadowmount"):
            verify_package.verify(self.project, variant="noshadowmount")

    def test_noshadowmount_overlay_auto_sends_shadow_fails(self):
        del self.payloads["shadowmountplus.elf"]
        self.elnino_files["src/payload-sender.js"] = (
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf', 'shadowmountplus.elf'];\n"
        )
        self.rebuild()
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"noshadowmount variant ElNino auto payloads"):
            verify_package.verify(self.project, variant="noshadowmount")

    def test_full_overlay_missing_shadow_auto_send_fails(self):
        self.elnino_files["src/payload-sender.js"] = (
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf'];\n"
        )
        self.rebuild()
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"full variant ElNino auto payloads"):
            verify_package.verify(self.project)

    def test_noshadowmount_missing_payload_sender_fails(self):
        del self.elnino_files["src/payload-sender.js"]
        del self.payloads["shadowmountplus.elf"]
        self.rebuild()
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"missing required overlay file in "
                r"elnino\.lock\.json: elnino/src/payload-sender\.js"):
            verify_package.verify(self.project, variant="noshadowmount")

    def test_noshadowmount_missing_required_elnino_file_fails(self):
        del self.elnino_files["src/native/boot.fast.js"]
        del self.payloads["shadowmountplus.elf"]
        self.elnino_files["src/payload-sender.js"] = (
            b"const ELNINO_AUTO_PAYLOADS = ['kstuff.elf'];\n"
        )
        self.rebuild()
        with self.assertRaisesRegex(
                verify_package.PackageVerificationError,
                r"missing required ElNino file: "
                r"elnino/src/native/boot\.fast\.js"):
            verify_package.verify(self.project, variant="noshadowmount")

    def test_missing_elnino_file_fails(self):
        (self.site / "elnino" / "src" / "main.js").unlink()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"missing: \['elnino/src/main\.js'\]"):
            verify_package.verify(self.project)

    def test_extra_elnino_file_fails(self):
        self._write(self.site / "elnino" / "src" / "extra.js", b"extra")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"extra: \['elnino/src/extra\.js'\]"):
            verify_package.verify(self.project)

    def test_wrong_elnino_hash_fails(self):
        relative = "styles.css"
        path = self.site / "elnino" / relative
        data = path.read_bytes()
        path.write_bytes(bytes([data[0] ^ 0xFF]) + data[1:])
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"elnino/styles\.css: staged file sha256"):
            verify_package.verify(self.project)

    def test_wrong_elnino_bytes_in_manifest_fails(self):
        manifest_path = self.dist / "build-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest:
            if entry["path"] == "elnino/index.html":
                entry["bytes"] += 1
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n",
                                 encoding="utf-8")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"elnino/index\.html: build-manifest\.json bytes"):
            verify_package.verify(self.project)

    def test_excluded_elnino_file_present_fails(self):
        self.elnino_files["project-logo.png"] = b"large logo bytes"
        self.rebuild()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"excluded ElNino file is present: "
                                    r"elnino/project-logo\.png"):
            verify_package.verify(self.project)

    def test_missing_required_elnino_file_fails(self):
        del self.elnino_files["src/native/boot.fast.js"]
        self.rebuild()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"missing required ElNino file: "
                                    r"elnino/src/native/boot\.fast\.js"):
            verify_package.verify(self.project)

    def test_missing_payload_sender_fails(self):
        del self.elnino_files["src/payload-sender.js"]
        self.rebuild()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"missing required overlay file in "
                                    r"elnino\.lock\.json: elnino/src/payload-sender\.js"):
            verify_package.verify(self.project)

    def test_missing_overlay_files_list_fails(self):
        lock_path = self.dist / "elnino.lock.json"
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        del lock["overlay_files"]
        lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"must contain an overlay_files list"):
            verify_package.verify(self.project)

    def test_required_overlay_entry_missing_fails(self):
        lock_path = self.dist / "elnino.lock.json"
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        lock["overlay_files"] = []
        lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"missing required overlay file in "
                                    r"elnino\.lock\.json: elnino/src/payload-sender\.js"):
            verify_package.verify(self.project)

    def test_overlay_entry_hash_mismatch_fails(self):
        lock_path = self.dist / "elnino.lock.json"
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        lock["overlay_files"][0]["sha256"] = "0" * 64
        lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"overlay_files entry does not match"):
            verify_package.verify(self.project)

    def test_empty_elnino_lock_fails(self):
        self.elnino_files = {}
        self.rebuild()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"lists no ElNino files"):
            verify_package.verify(self.project)

    def test_missing_elnino_lock_fails(self):
        (self.dist / "elnino.lock.json").unlink()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"missing ElNino lock"):
            verify_package.verify(self.project)

    def test_missing_payload_lock_fails(self):
        (self.dist / "payloads.lock.json").unlink()
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"missing payloads lock"):
            verify_package.verify(self.project)

    def test_wrong_zip_members_fails(self):
        with zipfile.ZipFile(self.dist / verify_package.ZIP_NAME, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            for name in verify_package.ZIP_MEMBERS:
                if name != "FLASHING.md":
                    archive.write(self.dist / name, name)
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"zip members differ"):
            verify_package.verify(self.project)

    def test_payload_lock_mismatch_fails(self):
        lock_path = self.dist / "payloads.lock.json"
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        lock["payloads"][0]["sha256"] = "0" * 64
        lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"payloads/kstuff\.elf sha256 does not match"):
            verify_package.verify(self.project)

    def test_wrong_image_size_fails(self):
        image = self.dist / verify_package.IMAGE_NAME
        with image.open("r+b") as handle:
            handle.truncate(verify_package.IMAGE_SIZE - 1)
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"expected 16777216"):
            verify_package.verify(self.project)

    def test_sha256sums_mismatch_fails(self):
        (self.dist / "SHA256SUMS").write_text(
            f"{'0' * 64}  {verify_package.IMAGE_NAME}\n", encoding="ascii")
        with self.assertRaisesRegex(verify_package.PackageVerificationError,
                                    r"SHA256SUMS mismatch"):
            verify_package.verify(self.project)


if __name__ == "__main__":
    unittest.main()
