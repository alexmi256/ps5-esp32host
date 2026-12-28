import re
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
WORKFLOW_PATH = REPO / ".github" / "workflows" / "build-firmware.yml"


def step_section(workflow, name):
    """Return the YAML text for the job step with the given name."""
    match = re.search(
        rf"(?ms)^      - name: {re.escape(name)}\n(?P<body>.*?)(?=^      - |\Z)",
        workflow,
    )
    if not match:
        raise AssertionError(f"workflow step not found: {name}")
    return match.group(0)


class BuildFirmwareWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workflow = WORKFLOW_PATH.read_text(encoding="utf-8")

    def test_push_reads_committed_lock_tags_and_snapshots_lock(self):
        read_lock = step_section(self.workflow, "Read committed payload lock tags")
        self.assertIn("id: lock", read_lock)
        self.assertIn("if: github.event_name == 'push'", read_lock)
        self.assertIn("payloads/payloads.lock.json", read_lock)
        for expected in (
            "kstuff.elf",
            "shadowmountplus.elf",
            "$GITHUB_OUTPUT",
            "kstuff={values['kstuff']}",
            "shadowmountplus={values['shadowmountplus']}",
            "release_tag={lock['release_tag']}",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, read_lock)

    def test_push_payload_step_uses_explicit_locked_tags(self):
        payloads = step_section(
            self.workflow, "Resolve and download bundled PS5 payloads")
        self.assertIn("id: payloads", payloads)
        for expected in (
            "EVENT_NAME: ${{ github.event_name }}",
            "INPUT_KSTUFF: ${{ inputs.kstuff }}",
            "INPUT_SHADOWMOUNT: ${{ inputs.shadowmountplus }}",
            "LOCKED_KSTUFF: ${{ steps.lock.outputs.kstuff }}",
            "LOCKED_SHADOWMOUNT: ${{ steps.lock.outputs.shadowmountplus }}",
            'if [ "$EVENT_NAME" = "push" ]; then',
            'kstuff="$LOCKED_KSTUFF"',
            'shadowmountplus="$LOCKED_SHADOWMOUNT"',
            'cp ../../payloads/payloads.lock.json "$RUNNER_TEMP/committed-payloads.lock.json"',
            'kstuff="$INPUT_KSTUFF"',
            'shadowmountplus="$INPUT_SHADOWMOUNT"',
            '--kstuff "$kstuff"',
            '--shadowmountplus "$shadowmountplus"',
            '--github-output "$GITHUB_OUTPUT"',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, payloads)

    def test_dispatch_keeps_blank_newest_and_explicit_pin_inputs(self):
        payloads = step_section(
            self.workflow, "Resolve and download bundled PS5 payloads")
        # Dispatch must pass workflow inputs through unchanged; empty inputs
        # keep payloads.py's newest-release resolution.
        self.assertIn("else\n            kstuff=\"$INPUT_KSTUFF\"\n"
                      "            shadowmountplus=\"$INPUT_SHADOWMOUNT\"\n"
                      "          fi", payloads)
        self.assertNotRegex(
            payloads,
            r'(?s)else.*?LOCKED_(?:KSTUFF|SHADOWMOUNT)',
        )
        # workflow_dispatch still declares blank tag inputs.
        self.assertRegex(
            self.workflow,
            r"(?ms)^      kstuff:\n.*?default: \"\"\n"
            r"      shadowmountplus:\n.*?default: \"\"\n",
        )

    def test_push_verifies_workspace_lock_matches_committed_lock(self):
        verify = step_section(
            self.workflow, "Verify pushed build kept the committed payload lock")
        self.assertIn("if: github.event_name == 'push'", verify)
        self.assertIn('$RUNNER_TEMP/committed-payloads.lock.json', verify)
        self.assertIn("../../payloads/payloads.lock.json", verify)
        for expected in (
            "current_tags != committed_tags",
            "push build changed payload lock tags",
            "current_tag != committed_tag",
            "push build computed release tag",
            "current_payloads != committed_payloads",
            "push build changed locked payload assets",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, verify)
        # Verification runs after payloads.py and before staging.
        payloads_at = self.workflow.index(
            "Resolve and download bundled PS5 payloads")
        verify_at = self.workflow.index(
            "Verify pushed build kept the committed payload lock")
        prepare_at = self.workflow.index("Stage site and TLS identity")
        self.assertLess(payloads_at, verify_at)
        self.assertLess(verify_at, prepare_at)

    def test_pull_requests_do_not_use_push_lock_verification(self):
        for name in (
            "Read committed payload lock tags",
            "Verify pushed build kept the committed payload lock",
        ):
            with self.subTest(step=name):
                section = step_section(self.workflow, name)
                self.assertIn("github.event_name == 'push'", section)
                self.assertNotIn("pull_request", section)

    def test_workflow_yaml_parses_when_pyyaml_available(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        self.assertIsInstance(
            yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8")), dict)


if __name__ == "__main__":
    unittest.main()
