import contextlib
import hashlib
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
PUBLISH_PATH = PROJECT / "tools" / "publish_release.py"
SPEC = importlib.util.spec_from_file_location("publish_release", PUBLISH_PATH)
publish = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publish)

BIN_NAME = "ps5-host-n16r8.bin"
ZIP_NAME = "ps5-host-n16r8.zip"


class PublishReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.dist = root / "dist"
        self.variant_dist = root / "variant"
        self.dist.mkdir()
        self.variant_dist.mkdir()
        self.lock_data = {
            "payloads": [
                {
                    "file": "kstuff.elf",
                    "label": "kstuff-ng",
                    "tag": "v0.1.6",
                    "asset": "kstuff.elf",
                    "release_url": "https://example.invalid/kstuff",
                    "size": 2101912,
                    "sha256": "1" * 64,
                },
                {
                    "file": "shadowmountplus.elf",
                    "label": "ShadowMountPlus",
                    "tag": "1.7beta14a",
                    "asset": "ShadowMountPlus.zip",
                    "release_url": "https://example.invalid/smp",
                    "size": 3667760,
                    "sha256": "2" * 64,
                },
            ],
            "payload_bytes": 5769672,
            "static_bytes": 2555072,
            "site_partition_bytes": 13565952,
            "elnino_commit": "e" * 40,
            "release_tag": "fixture-tag",
        }
        self.lock_file = root / "payloads.lock.json"
        self.lock_file.write_text(json.dumps(self.lock_data) + "\n")

        self.full_bin = b"full firmware image"
        self.full_zip = b"full package zip"
        self.variant_bin = b"variant firmware image"
        self.variant_zip = b"variant package zip"
        self._write(self.dist / BIN_NAME, self.full_bin)
        self._write(self.dist / ZIP_NAME, self.full_zip)
        full_sha = hashlib.sha256(self.full_bin).hexdigest()
        self._write(self.dist / "SHA256SUMS", f"{full_sha}  {BIN_NAME}\n")
        self._write(self.dist / "payloads.lock.json",
                    json.dumps(self.lock_data) + "\n")
        self._write(self.dist / "flash.py", b"# flash\n")

        self._write(self.variant_dist / BIN_NAME, self.variant_bin)
        self._write(self.variant_dist / ZIP_NAME, self.variant_zip)
        self.variant_lock = {
            "payloads": [self.lock_data["payloads"][0]],
            "payload_bytes": 2101912,
            "static_bytes": 2555072,
            "elnino_commit": "e" * 40,
            "release_tag": "fixture-tag",
        }
        self._write(self.variant_dist / "payloads.lock.json",
                    json.dumps(self.variant_lock) + "\n")
        self._write(self.variant_dist / "build-manifest.json", b"[]\n")

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode()
        path.write_bytes(data)

    def _run(self, argv):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            status = publish.main(argv)
        return status, stdout.getvalue()

    def test_variant_plan_renames_assets_and_generates_checksums(self):
        plan = publish.variant_plan(self.variant_dist, "noshadowmount")
        self.assertEqual(
            [asset.name for asset in plan.uploads],
            ["ps5-host-n16r8-noshadowmount.bin",
             "ps5-host-n16r8-noshadowmount.zip",
             "SHA256SUMS-noshadowmount"],
        )
        bin_sha = hashlib.sha256(self.variant_bin).hexdigest()
        zip_sha = hashlib.sha256(self.variant_zip).hexdigest()
        sums = plan.uploads[2].data.decode()
        self.assertEqual(
            sums,
            f"{bin_sha}  ps5-host-n16r8-noshadowmount.bin\n"
            f"{zip_sha}  ps5-host-n16r8-noshadowmount.zip\n",
        )
        self.assertEqual(plan.payload_bytes, 2101912)
        self.assertEqual(plan.uploads[0].size(), len(self.variant_bin))
        self.assertEqual(plan.uploads[1].size(), len(self.variant_zip))
        self.assertEqual(plan.uploads[2].size(), len(sums.encode()))

    def test_variant_plan_requires_bin_and_zip(self):
        (self.variant_dist / BIN_NAME).unlink()
        with self.assertRaises(SystemExit) as error:
            publish.variant_plan(self.variant_dist, "noshadowmount")
        self.assertIn(BIN_NAME, str(error.exception))
        self._write(self.variant_dist / BIN_NAME, self.variant_bin)
        (self.variant_dist / ZIP_NAME).unlink()
        with self.assertRaises(SystemExit) as error:
            publish.variant_plan(self.variant_dist, "noshadowmount")
        self.assertIn(ZIP_NAME, str(error.exception))

    def test_variant_plan_rejects_bad_name(self):
        with self.assertRaises(SystemExit):
            publish.variant_plan(self.variant_dist, "../escape")

    def test_notes_section_contains_assets_hashes_and_payload_bytes(self):
        plan = publish.variant_plan(self.variant_dist, "noshadowmount")
        body = publish.append_variant_section("Full notes", plan)
        bin_sha = hashlib.sha256(self.variant_bin).hexdigest()
        zip_sha = hashlib.sha256(self.variant_zip).hexdigest()
        self.assertIn("### No-ShadowMountPlus variant", body)
        self.assertIn("ps5-host-n16r8-noshadowmount.zip", body)
        self.assertIn("ps5-host-n16r8-noshadowmount.bin", body)
        self.assertIn("SHA256SUMS-noshadowmount", body)
        self.assertIn(bin_sha, body)
        self.assertIn(zip_sha, body)
        self.assertIn("`payload_bytes` 2,101,912", body)
        self.assertIn("kstuff-only", body)
        self.assertIn("kstuff.elf", body)
        self.assertIn("shadowmountplus.elf", body)
        self.assertIn("firmware-variant: noshadowmount", body)

    def test_notes_section_is_not_duplicated(self):
        plan = publish.variant_plan(self.variant_dist, "noshadowmount")
        body = publish.append_variant_section("Full notes", plan)
        again = publish.append_variant_section(body, plan)
        self.assertEqual(again, body)
        self.assertEqual(again.count("### No-ShadowMountPlus variant"), 1)

    def test_dry_run_full_only_unchanged(self):
        args = ["--repo", "alexmi256/ps5-esp32host", "--tag", "test-tag",
                "--dist", str(self.dist), "--lock", str(self.lock_file),
                "--dry-run"]
        status, output = self._run(args)
        self.assertEqual(status, 0)
        self.assertIn("files: ", output)
        self.assertIn(BIN_NAME, output)
        self.assertIn(ZIP_NAME, output)
        self.assertNotIn("noshadowmount", output)
        self.assertNotIn("No-ShadowMountPlus variant", output)

    def test_dry_run_lists_variant_assets_and_notes(self):
        args = ["--repo", "alexmi256/ps5-esp32host", "--tag", "test-tag",
                "--dist", str(self.dist), "--lock", str(self.lock_file),
                "--variant-dist", str(self.variant_dist),
                "--variant-name", "noshadowmount", "--dry-run"]
        status, output = self._run(args)
        self.assertEqual(status, 0)
        files_line = output.splitlines()[2]
        self.assertIn("ps5-host-n16r8-noshadowmount.bin", files_line)
        self.assertIn("ps5-host-n16r8-noshadowmount.zip", files_line)
        self.assertIn("SHA256SUMS-noshadowmount", files_line)
        self.assertIn(f"({len(self.variant_bin):,})", files_line)
        self.assertIn("No-ShadowMountPlus variant", output)
        self.assertIn("`payload_bytes` 2,101,912", output)

    def test_notes_file_gets_variant_section_unless_already_present(self):
        notes_file = Path(self.tmp.name) / "notes.md"
        notes_file.write_text("Custom full notes\n")
        args = ["--repo", "alexmi256/ps5-esp32host", "--tag", "test-tag",
                "--dist", str(self.dist), "--lock", str(self.lock_file),
                "--notes-file", str(notes_file),
                "--variant-dist", str(self.variant_dist), "--dry-run"]
        status, output = self._run(args)
        self.assertEqual(status, 0)
        self.assertIn("Custom full notes", output)
        self.assertEqual(output.count("### No-ShadowMountPlus variant"), 1)

        notes_file.write_text("Custom notes\n\n### No-ShadowMountPlus variant\nalready\n")
        status, output = self._run(args)
        self.assertEqual(status, 0)
        self.assertEqual(output.count("### No-ShadowMountPlus variant"), 1)

    def test_upload_verifies_full_and_variant_assets(self):
        uploaded = []
        created = {}
        readback = {}

        def fake_call(method, url, token, payload=None, binary=None,
                      content_type="application/json", attempts=3):
            if method == "POST" and url.endswith("/releases"):
                created.update(payload)
                self.assertIn("### No-ShadowMountPlus variant", payload["body"])
                return {"upload_url": "https://uploads.invalid/assets{?name,label}"}
            if method == "POST":
                uploaded.append((url, binary, content_type))
                return {}
            if method == "GET":
                return {"html_url": "https://example.invalid/release",
                        "assets": [{"name": name, "size": size}
                                   for name, size in readback.items()]}
            raise AssertionError(method)

        # First run to discover names/sizes for the simulated read-back.
        plan = publish.variant_plan(self.variant_dist, "noshadowmount")
        expected = {p.name: p.stat().st_size for p in self.dist.iterdir()}
        for asset in plan.uploads:
            expected[asset.name] = asset.size()
        readback.update(expected)

        with mock.patch.object(publish, "call", side_effect=fake_call), \
                mock.patch.dict(publish.os.environ, {"GITHUB_TOKEN": "token"}):
            status = publish.main([
                "--repo", "alexmi256/ps5-esp32host", "--tag", "test-tag",
                "--dist", str(self.dist), "--lock", str(self.lock_file),
                "--variant-dist", str(self.variant_dist),
            ])
        self.assertEqual(status, 0)
        names = {url.split("name=")[1]: binary for url, binary, _ in uploaded}
        self.assertIn("ps5-host-n16r8-noshadowmount.bin", names)
        self.assertIn("ps5-host-n16r8-noshadowmount.zip", names)
        self.assertIn("SHA256SUMS-noshadowmount", names)
        self.assertNotIn("build-manifest.json-noshadowmount", names)
        self.assertEqual(names["ps5-host-n16r8-noshadowmount.bin"],
                         self.variant_bin)
        self.assertEqual(names["ps5-host-n16r8-noshadowmount.zip"],
                         self.variant_zip)
        bin_sha = hashlib.sha256(self.variant_bin).hexdigest()
        self.assertIn(bin_sha, names["SHA256SUMS-noshadowmount"].decode())
        self.assertEqual(len(uploaded), len(expected))

    def test_upload_readback_mismatch_includes_variant_assets(self):
        plan = publish.variant_plan(self.variant_dist, "noshadowmount")
        expected = {p.name: p.stat().st_size for p in self.dist.iterdir()}
        for asset in plan.uploads:
            expected[asset.name] = asset.size()
        readback = dict(expected)
        readback["SHA256SUMS-noshadowmount"] -= 1

        def fake_call(method, url, token, payload=None, binary=None,
                      content_type="application/json", attempts=3):
            if method == "POST" and url.endswith("/releases"):
                return {"upload_url": "https://uploads.invalid/assets{?name,label}"}
            if method == "POST":
                return {}
            if method == "GET":
                return {"html_url": "https://example.invalid/release",
                        "assets": [{"name": name, "size": size}
                                   for name, size in readback.items()]}
            raise AssertionError(method)

        with mock.patch.object(publish, "call", side_effect=fake_call), \
                mock.patch.dict(publish.os.environ, {"GITHUB_TOKEN": "token"}):
            with self.assertRaises(SystemExit) as error:
                publish.main([
                    "--repo", "alexmi256/ps5-esp32host", "--tag", "test-tag",
                    "--dist", str(self.dist), "--lock", str(self.lock_file),
                    "--variant-dist", str(self.variant_dist),
                ])
        self.assertIn("SHA256SUMS-noshadowmount", str(error.exception))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workflow = (REPO / ".github" / "workflows" /
                         "build-firmware.yml").read_text()

    def test_publish_full_builds_and_publishes_variant(self):
        self.assertIn("cp -a dist dist-full", self.workflow)
        self.assertIn("python tools/prepare.py --variant noshadowmount",
                      self.workflow)
        self.assertIn("idf.py build", self.workflow)
        self.assertIn("python tools/package.py --variant noshadowmount",
                      self.workflow)
        self.assertIn("python tools/verify_package.py --variant noshadowmount",
                      self.workflow)
        self.assertIn("--dist dist-full", self.workflow)
        self.assertIn("--variant-dist dist", self.workflow)
        self.assertIn("--variant-name noshadowmount", self.workflow)
        self.assertIn("ps5-host-n16r8-${{ github.sha }}-noshadowmount",
                      self.workflow)

    def test_variant_publish_guard_still_present(self):
        self.assertIn("Refuse publishing non-full variant", self.workflow)
        self.assertIn("inputs.variant != 'full'", self.workflow)

    def test_push_to_main_runs_dual_variant_publish_path(self):
        publish_condition = (
            "(github.event_name == 'workflow_dispatch' && "
            "inputs.publish == true && inputs.variant == 'full') || "
            "github.event_name == 'push'"
        )
        self.assertEqual(self.workflow.count(f"if: {publish_condition}"), 7)
        self.assertNotIn("pull_request", publish_condition)
        for name in (
            "Preserve full package for release",
            "Stage no-ShadowMountPlus variant",
            "Build no-ShadowMountPlus variant",
            "Package no-ShadowMountPlus variant",
            "Verify the no-ShadowMountPlus package",
            "Upload no-ShadowMountPlus workflow artifact",
            "Publish release",
        ):
            with self.subTest(step=name):
                match = re.search(
                    rf"(?ms)^      - name: {re.escape(name)}\n"
                    rf"(?P<body>.*?)(?=^      - |\Z)",
                    self.workflow,
                )
                self.assertIsNotNone(match)
                self.assertIn(f"if: {publish_condition}", match.group(0))

    def test_push_publish_never_forces_and_skips_existing_tag(self):
        self.assertIn(
            "FORCE: ${{ github.event_name == 'workflow_dispatch' && "
            "inputs.force || 'false' }}",
            self.workflow,
        )
        self.assertIn("is already released; nothing to do", self.workflow)
        self.assertIn('if [ "$FORCE" != "true" ]; then', self.workflow)
        self.assertIn("branches: [main]", self.workflow)
        # The non-full variant refusal remains workflow_dispatch-only.
        match = re.search(
            r"(?ms)^      - name: Refuse publishing non-full variant\n"
            r"(?P<body>.*?)(?=^      - |\Z)",
            self.workflow,
        )
        self.assertIsNotNone(match)
        self.assertNotIn("push", match.group(0))

    def test_non_publish_dispatches_still_skip_variant_and_release(self):
        # publish=false and pull_request runs must not hit the release path.
        self.assertIn("inputs.publish == true", self.workflow)
        self.assertNotIn("github.event_name == 'pull_request' &&", self.workflow)
        self.assertIn("VARIANT: ${{ inputs.variant || 'full' }}", self.workflow)


if __name__ == "__main__":
    unittest.main()
