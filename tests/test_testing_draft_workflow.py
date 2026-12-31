import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DRAFT = (ROOT / ".github/workflows/testing-apk-draft.yml").read_text(encoding="utf-8")
PUBLISH = (ROOT / ".github/workflows/testing-apk-publish.yml").read_text(encoding="utf-8")
VALIDATE = (ROOT / ".github/workflows/validate.yml").read_text(encoding="utf-8")
HELPER = (ROOT / "scripts/ci/build-launcher-testing-input.sh").read_text(encoding="utf-8")


class TestingDraftWorkflowTests(unittest.TestCase):
    def test_latest_code_and_trusted_checkouts(self):
        script = ROOT / "scripts/ci/testing_version.py"
        cmd = [sys.executable, "-I", str(script)]
        self.assertEqual(subprocess.check_output(cmd + ["v1.1.0"], text=True).strip(), "1001000")
        for invalid in ("", "v1.0", "v1.1.0-rc1", "v1.1.0\nBAD=1", "v2100.0.0"):
            self.assertNotEqual(subprocess.run(cmd + [invalid], capture_output=True).returncode, 0)
        for workflow in (DRAFT, PUBLISH):
            self.assertIn("releases/latest", workflow)
        self.assertLess(DRAFT.index("orchestrator/scripts/ci/testing_version.py"), DRAFT.index("Checkout requested source"))
        self.assertIn("publisher-tools/scripts/ci/testing_version.py", PUBLISH)
        self.assertIn("versionCode='$TS18_TESTING_VERSION_CODE'", PUBLISH)

    def test_fixed_draft_title_and_stable_version_code(self):
        self.assertIn("TEST_RELEASE_TITLE: 000 Testing Only Version", PUBLISH)
        self.assertIn("TEST_RELEASE_TAG: 000-testing-only", PUBLISH)
        self.assertIn('version_name="0.0.0-testing"', HELPER)
        self.assertIn('version_code="${TS18_TESTING_VERSION_CODE:?Latest stable version code required}"', HELPER)

    def test_refresh_is_explicit_not_every_successful_validate_run(self):
        self.assertNotIn("workflow_run:", DRAFT)
        self.assertIn("pull_request_target:", DRAFT)
        self.assertIn("issue_comment:", DRAFT)
        self.assertNotIn("pull_request_review_comment:", DRAFT)
        self.assertIn("opened", DRAFT)
        self.assertIn("labeled", DRAFT)
        self.assertIn("synchronize", DRAFT)
        self.assertIn("/testing-apk", DRAFT)
        self.assertIn("testing-apk", DRAFT)

    def test_manual_source_is_distinct_from_workflow_ref(self):
        self.assertIn("source_to_build:", DRAFT)
        self.assertIn("Use workflow from", DRAFT)
        self.assertIn("GITHUB_REF_NAME", DRAFT)
        self.assertIn("DEFAULT_BRANCH", DRAFT)
        self.assertIn("PR #$pr_number was not found", DRAFT)
        self.assertIn("could not be resolved", DRAFT)

    def test_marker_requests_apply_visible_testing_label_without_recursive_build(self):
        self.assertIn("ensure_testing_label", DRAFT)
        self.assertIn("commit-command", DRAFT)
        self.assertIn("pr-comment-command", DRAFT)
        self.assertIn("OWNER|MEMBER|COLLABORATOR", DRAFT)
        self.assertIn("EVENT_IS_PR_ISSUE", DRAFT)
        self.assertIn("TRIGGER_ACTOR", DRAFT)
        self.assertIn("github-actions[bot]", DRAFT)

    def test_requested_source_build_is_read_only_and_handoff_is_seven_days(self):
        self.assertIn("cache-read-only: true", DRAFT)
        self.assertIn("retention-days: 7", DRAFT)
        self.assertIn("permissions:\n      contents: read", DRAFT)

    def test_shared_helper_owns_testing_build_and_release_only_checker(self):
        self.assertIn("build-launcher-testing-input.sh", DRAFT)
        self.assertIn("build-launcher-testing-input.sh", VALIDATE)
        self.assertEqual(HELPER.count("tools/launcher_apk_check.py"), 2)
        self.assertIn('python3 tools/launcher_apk_check.py "$release_apk"', HELPER)
        self.assertNotIn('python3 tools/launcher_apk_check.py "$debug_apk"', HELPER)

    def test_publisher_uses_explicit_signing_secrets(self):
        self.assertNotIn("secrets: inherit", DRAFT)
        for name in ("KEYSTORE_BASE64", "KEYSTORE_PASSWORD", "KEY_ALIAS", "KEY_PASSWORD"):
            self.assertIn(name, DRAFT)
            self.assertIn(name, PUBLISH)

    def test_missing_or_duplicated_handoff_is_failure(self):
        self.assertIn("Expected exactly one unexpired", PUBLISH)
        self.assertNotIn("nothing to refresh", PUBLISH)
        self.assertIn("build_run_id", PUBLISH)
        self.assertIn("does not match source artifact run", PUBLISH)

    def test_only_real_publication_is_serialized(self):
        self.assertNotIn("concurrency:\n  group: testing-only-draft-release", DRAFT)
        self.assertIn("group: testing-only-draft-release-${{ github.repository }}", PUBLISH)
        self.assertIn("cancel-in-progress: false", PUBLISH)

    def test_publisher_retains_two_identified_complete_snapshot_groups(self):
        self.assertIn('group_id="PR${pr_number}-${source_sha:0:7}"', PUBLISH)
        self.assertIn('group_id="SHA-${built_sha:0:7}"', PUBLISH)
        self.assertIn('for entry in "${groups[@]:2}"', PUBLISH)
        self.assertIn("newest two complete snapshot groups are retained", PUBLISH)
        self.assertIn("BUILD_INFO.txt", PUBLISH)  # legacy migration is intentionally supported
        self.assertIn("group_complete", PUBLISH)
        self.assertIn("Removing incomplete TESTING asset group", PUBLISH)
        self.assertIn("Removing incomplete legacy TESTING asset group", PUBLISH)

    def test_metadata_is_uploaded_last_as_group_commit_marker(self):
        install = PUBLISH.index('upload_asset "$release_id" "outgoing/$INSTALL_NAME"')
        debug = PUBLISH.index('upload_asset "$release_id" "outgoing/$DEBUG_NAME"')
        signer = PUBLISH.index('upload_asset "$release_id" "outgoing/$SIGNER_NAME"')
        sums = PUBLISH.index('upload_asset "$release_id" "outgoing/$SUMS_NAME"')
        info = PUBLISH.index('upload_asset "$release_id" "outgoing/$INFO_NAME"')
        self.assertLess(install, info)
        self.assertLess(debug, info)
        self.assertLess(signer, info)
        self.assertLess(sums, info)

    def test_release_notes_are_reconciled_from_txt_and_verified(self):
        reconciler = (ROOT / "scripts/ci/reconcile_testing_release.py").read_text(encoding="utf-8")
        repair = (ROOT / ".github/workflows/testing-apk-reconcile-notes.yml").read_text(encoding="utf-8")
        self.assertIn("reconcile_testing_release.py", PUBLISH)
        self.assertIn("Checkout trusted release-note reconciler", PUBLISH)
        self.assertIn("notes_schema_version=2", PUBLISH)
        self.assertIn("change_%d=%s", PUBLISH)
        self.assertNotIn('body="$RUNNER_TEMP/testing-release-body.md"', PUBLISH)
        self.assertIn("## Current TESTING builds", reconciler)
        self.assertIn("<!-- testing-apk-draft-managed -->", reconciler)
        self.assertIn("<!-- testing-apk-notes:begin -->", reconciler)
        self.assertIn("<!-- testing-apk-notes:end -->", reconciler)
        self.assertIn("BUILD_INFO checksum mismatch", reconciler)
        self.assertIn("Release PATCH/read-back mismatch", reconciler)
        # A branch-selected manual workflow can replace its own guard or jobs. The comment
        # event instead selects the default-branch definition and checks maintainer authority.
        self.assertNotIn("\n  workflow_dispatch:", repair)
        self.assertIn("issue_comment:", repair)
        self.assertIn("github.event.issue.pull_request", repair)
        self.assertIn("github.event.comment.body == '/testing-notes'", repair)
        self.assertIn("github.event.comment.author_association", repair)
        self.assertIn('["OWNER", "MEMBER", "COLLABORATOR"]', repair)
        impl = (ROOT / ".github/workflows/testing-apk-reconcile-notes-impl.yml").read_text(encoding="utf-8")
        self.assertIn("testing-apk-reconcile-notes-impl.yml@main", repair)
        self.assertNotIn("reconcile_testing_release.py", repair)
        self.assertIn("workflow_call:", impl)
        self.assertIn("testing-only-draft-release-${{ github.repository }}", impl)
        self.assertIn("reconcile_testing_release.py", impl)
        self.assertIn("contents: write", impl)


    def test_validate_no_longer_duplicates_codex_branch_pushes(self):
        self.assertIn("- main", VALIDATE)
        self.assertNotIn('"codex/**"', VALIDATE)
        self.assertIn("pull_request:", VALIDATE)

    def test_changed_ci_jobs_pin_ubuntu_24_04(self):
        self.assertNotIn("ubuntu-latest", DRAFT)
        self.assertNotIn("ubuntu-latest", PUBLISH)
        self.assertNotIn("ubuntu-latest", VALIDATE)
        self.assertIn("ubuntu-24.04", DRAFT)
        self.assertIn("ubuntu-24.04", PUBLISH)
        self.assertIn("ubuntu-24.04", VALIDATE)


if __name__ == "__main__":
    unittest.main()
