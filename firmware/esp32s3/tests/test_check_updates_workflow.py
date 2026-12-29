import re
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
WORKFLOW_PATH = REPO / ".github" / "workflows" / "check-updates.yml"


def step_section(workflow, name):
    """Return the YAML text for the job step with the given name."""
    match = re.search(
        rf"(?ms)^      - name: {re.escape(name)}\n(?P<body>.*?)(?=^      - |\Z)",
        workflow,
    )
    if not match:
        raise AssertionError(f"workflow step not found: {name}")
    return match.group(0)


class CheckUpdatesWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workflow = WORKFLOW_PATH.read_text(encoding="utf-8")

    def test_daily_schedule_manual_trigger_and_permissions(self):
        self.assertRegex(
            self.workflow,
            r"(?ms)^on:\n  schedule:\n    - cron: ['\"]17 6 \* \* \*['\"]\n"
            r"  workflow_dispatch:\n",
        )
        permissions = re.search(
            r"(?ms)^permissions:\n((?:  \S+: \S+\n)+)", self.workflow)
        self.assertIsNotNone(permissions)
        declared = dict(
            line.strip().split(": ", 1)
            for line in permissions.group(1).strip().splitlines()
        )
        self.assertEqual(declared, {
            "contents": "write",
            "pull-requests": "write",
            "checks": "read",
            "statuses": "read",
            "actions": "write",
        })
        self.assertRegex(
            self.workflow,
            r"(?ms)^concurrency:\n  group: \S+\n  cancel-in-progress: false\n",
        )

    def test_workflow_yaml_parses_when_pyyaml_available(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        for path in (WORKFLOW_PATH,
                     REPO / ".github" / "workflows" / "build-firmware.yml"):
            with self.subTest(workflow=path.name):
                self.assertIsInstance(
                    yaml.safe_load(path.read_text(encoding="utf-8")), dict)

    def test_uses_only_github_token_not_pat_or_just(self):
        self.assertIn("GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}",
                      self.workflow)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", self.workflow)
        self.assertIsNone(re.search(r"secrets\.(?!GITHUB_TOKEN\b)", self.workflow))
        self.assertNotRegex(self.workflow, r"(?m)^\s*just\b")
        self.assertNotIn("set -x", self.workflow)
        self.assertNotIn("x-access-token:", self.workflow)

    def test_checks_out_main_submodules_and_git_identity(self):
        checkout = step_section(self.workflow, "Checkout main with submodules")
        self.assertIn("uses: actions/checkout@v4", checkout)
        self.assertIn("ref: main", checkout)
        self.assertIn("submodules: recursive", checkout)
        self.assertIn("token: ${{ secrets.GITHUB_TOKEN }}", checkout)
        identity = step_section(self.workflow, "Configure git identity")
        self.assertIn("github-actions[bot]", identity)

    def test_no_update_path_exits_without_pr_or_build(self):
        check = step_section(self.workflow, "Check for upstream updates")
        self.assertIn("cp payloads/payloads.lock.json", check)
        self.assertIn("firmware/esp32s3/tools/check_updates.py", check)
        self.assertIn('-ne 3', check)
        self.assertIn("grep -q ': True$'", check)
        self.assertIn("has_updates=false", check)
        self.assertIn("::notice::No upstream updates", check)
        self.assertIn("$GITHUB_STEP_SUMMARY", check)
        for name in (
            "Refresh upstream pins",
            "Verify updated pins and run local checks",
            "Commit refreshed pins",
            "Push automation branch",
            "Open or update pull request",
            "Wait for pull request checks",
            "Merge pull request",
            "Dispatch firmware publish workflow",
        ):
            with self.subTest(step=name):
                section = step_section(self.workflow, name)
                self.assertRegex(
                    section,
                    r"if: steps\.check\.outputs\.has_updates == 'true'",
                )

    def test_refresh_validates_and_asserts_all_pins_current(self):
        refresh = step_section(self.workflow, "Refresh upstream pins")
        self.assertIn("git -C elnino fetch origin main", refresh)
        self.assertIn("git -C elnino checkout --detach origin/main", refresh)
        self.assertIn("python3 firmware/esp32s3/tools/payloads.py", refresh)
        validate = step_section(
            self.workflow, "Verify updated pins and run local checks")
        self.assertIn("python3 firmware/esp32s3/tools/check_updates.py",
                      validate)
        self.assertIn('-ne 3', validate)
        self.assertIn("grep -q ': True$'", validate)
        self.assertIn("exit 1", validate)
        self.assertIn("bash tools/check.sh", validate)

    def test_commits_and_pushes_reusable_branch_with_force_with_lease(self):
        commit = step_section(self.workflow, "Commit refreshed pins")
        self.assertIn("git checkout -B \"$branch\"", commit)
        self.assertIn("git add -u", commit)
        self.assertIn("git diff --cached --quiet", commit)
        self.assertIn("git commit", commit)
        push = step_section(self.workflow, "Push automation branch")
        self.assertIn("git ls-remote --heads origin \"$branch\"", push)
        self.assertIn('--force-with-lease="refs/heads/$branch:$remote_sha"',
                      push)
        self.assertIn('origin "HEAD:refs/heads/$branch"', push)
        self.assertIn("UPDATE_BRANCH: automation/upstream-updates",
                      self.workflow)

    def test_opens_or_updates_pr_with_versions_and_release_tag(self):
        pr = step_section(self.workflow, "Open or update pull request")
        self.assertIn("gh pr list", pr)
        self.assertIn("--base main", pr)
        self.assertIn("--head \"$branch\"", pr)
        self.assertIn("gh pr edit \"$pr_number\"", pr)
        self.assertIn("gh pr create", pr)
        self.assertIn("--body-file \"$RUNNER_TEMP/pr-body.md\"", pr)
        self.assertIn("number=$pr_number", pr)
        for expected in (
            "Before / after",
            "ElNino",
            "ElKerninoStuff",
            "ShadowMountPlus",
            "Release tag",
            "payloads/payloads.lock.json",
            "pr-title.txt",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, pr)

    def test_waits_for_available_pr_checks_before_merge(self):
        wait = step_section(
            self.workflow, "Wait for pull request checks")
        self.assertIn("id: pr_checks", wait)
        self.assertIn("shell: bash", wait)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", wait)
        self.assertNotIn("continue-on-error", wait)
        self.assertIn("gh pr checks \"$pr_number\" --repo \"$GITHUB_REPOSITORY\"",
                      wait)
        self.assertIn("--json name,state,bucket", wait)
        self.assertIn("|| status=$?", wait)
        self.assertIn("no checks reported", wait)
        self.assertIn("validate_checks_json", wait)
        self.assertIn("discovery_deadline=$((SECONDS + 45))", wait)
        self.assertIn("wait_deadline=$((SECONDS + 1200))", wait)
        self.assertIn("sleep 5", wait)
        self.assertIn("sleep 10", wait)
        self.assertIn('bucket in ("fail", "cancel")', wait)
        self.assertIn('bucket == "pending"', wait)
        self.assertIn("PR checks failed", wait)
        self.assertIn("Timed out waiting for PR checks", wait)
        self.assertIn("leaving PR open and skipping auto-merge and publish",
                      wait)
        self.assertIn("exit 1", wait)
        self.assertIn("GITHUB_STEP_SUMMARY", wait)

    def test_pr_lifecycle_order_waits_for_checks_before_merge_and_delete(self):
        names = (
            "Open or update pull request",
            "Wait for pull request checks",
            "Merge pull request",
            "Dispatch firmware publish workflow",
        )
        positions = [self.workflow.index(f"- name: {name}") for name in names]
        self.assertEqual(positions, sorted(positions))
        pr_at, wait_at, merge_at, dispatch_at = positions
        self.assertLess(pr_at, wait_at)
        self.assertLess(wait_at, merge_at)
        self.assertLess(merge_at, dispatch_at)
        # Branch deletion happens only in the merge step, after checks passed.
        delete_at = self.workflow.index("--squash --delete-branch")
        self.assertGreater(delete_at, wait_at)
        merge_step = step_section(self.workflow, "Merge pull request")
        self.assertIn("--squash --delete-branch", merge_step)
        # A wait failure stops the job before merge because merge relies on the
        # default success() condition rather than always().
        self.assertNotIn("always()", merge_step)
        dispatch = step_section(
            self.workflow, "Dispatch firmware publish workflow")
        self.assertIn("steps.merge.outcome == 'success'", dispatch)

    def test_waits_for_available_pr_checks_before_merge(self):
        pr_index = self.workflow.index(
            "      - name: Open or update pull request\n")
        checks_index = self.workflow.index(
            "      - name: Wait for pull request checks\n")
        merge_index = self.workflow.index(
            "      - name: Merge pull request\n")
        self.assertLess(pr_index, checks_index)
        self.assertLess(checks_index, merge_index)

        checks = step_section(self.workflow, "Wait for pull request checks")
        self.assertIn("id: checks", checks)
        self.assertIn(
            'gh pr checks "$pr_number" --repo "$GITHUB_REPOSITORY"', checks)
        self.assertIn("--json name,state,bucket", checks)
        self.assertIn("sleep 5", checks)
        self.assertIn("sleep 10", checks)
        self.assertIn("status=\"none\"", checks)
        self.assertIn("pending|pass|fail", checks)
        self.assertIn("No pull_request checks reported within 60s", checks)
        self.assertIn("status=\"invalid\"", checks)
        self.assertIn("Pull request checks failed", checks)
        self.assertIn("Timed out waiting for pull request checks", checks)
        self.assertIn("leaving the PR open", checks)
        self.assertIn("exit 1", checks)
        # The wait step must not merge or delete the branch while checks run.
        self.assertNotIn("gh pr merge", checks)
        self.assertNotIn("--delete-branch", checks)

        merge = step_section(self.workflow, "Merge pull request")
        self.assertIn(
            "if: steps.check.outputs.has_updates == 'true' && "
            "steps.checks.outcome == 'success'",
            merge,
        )

    def test_merges_squash_and_fails_job_when_merge_blocked(self):
        merge = step_section(self.workflow, "Merge pull request")
        self.assertIn("git checkout main", merge)
        self.assertIn("if ! gh pr merge \"$pr_number\"", merge)
        self.assertIn("--squash --delete-branch", merge)
        self.assertIn("leaving the PR open", merge)
        self.assertIn("exit 1", merge)

    def test_documents_pr_check_wait_before_auto_merge(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        self.assertIn("wait for the PR's `pull_request` checks when any are", readme)
        self.assertIn("up to 45 seconds", readme)
        self.assertIn("up to 20 minutes", readme)
        self.assertIn("bash tools/check.sh", readme)
        self.assertIn("If checks fail or", readme)

    def test_dispatches_publish_workflow_after_merge_and_prints_url(self):
        dispatch = step_section(
            self.workflow, "Dispatch firmware publish workflow")
        self.assertIn(
            "steps.check.outputs.has_updates == 'true' && "
            "steps.merge.outcome == 'success'",
            dispatch,
        )
        self.assertIn("git fetch origin main", dispatch)
        self.assertIn("git show origin/main:payloads/payloads.lock.json",
                      dispatch)
        self.assertIn("read_lock_tag kstuff.elf", dispatch)
        self.assertIn("read_lock_tag shadowmountplus.elf", dispatch)
        self.assertIn("gh workflow run \"Build ESP32-S3 firmware\"", dispatch)
        self.assertIn("--ref main", dispatch)
        self.assertIn("-f publish=true", dispatch)
        self.assertIn("-f force=false", dispatch)
        self.assertIn('-f "kstuff=$kstuff_tag"', dispatch)
        self.assertIn('-f "shadowmountplus=$shadowmountplus_tag"', dispatch)
        self.assertIn("gh run view", dispatch)
        self.assertIn("Dispatched publish workflow run: $url", dispatch)
        self.assertIn("exit 1", dispatch)


if __name__ == "__main__":
    unittest.main()
