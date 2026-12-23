import json

from support import ProjectTest


class ReviewStatusTest(ProjectTest):
    def status(self, platform, data):
        return self.bb("pr-status", platform, data=json.dumps(data))

    def test_github_conflict_pending_failed_blocked_and_clear(self):
        base = {"state": "OPEN", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN",
                "statusCheckRollup": []}
        queued = {"__typename": "StatusContext", "state": "PENDING"}
        failed = {"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}
        for patch, wanted in [
            ({}, "ci_missing"),
            ({"isDraft": True}, "draft"),
            ({"reviewDecision": "CHANGES_REQUESTED"}, "changes_requested"),
            ({"reviewDecision": "REVIEW_REQUIRED"}, "review_required"),
            ({"mergeable": "CONFLICTING"}, "conflict"),
            ({"mergeStateStatus": "UNKNOWN"}, "computing"),
            ({"mergeStateStatus": "BLOCKED"}, "other:BLOCKED"),
            ({"statusCheckRollup": [queued]}, "ci_running"),
            ({"statusCheckRollup": [{"__typename": "CheckRun", "status": "IN_PROGRESS"}]}, "ci_running"),
            ({"statusCheckRollup": [queued, failed]}, "ci_failed"),
            ({"statusCheckRollup": [{**failed, "conclusion": "SUCCESS"}]}, "review_unverified"),
            ({"statusCheckRollup": [{**failed, "conclusion": "SKIPPED"}]}, "other:checks"),
            ({"statusCheckRollup": [{**failed, "conclusion": "UNKNOWN"}]}, "other:checks"),
        ]:
            with self.subTest(patch=patch):
                result = self.status("github", {**base, **patch})
                self.assertEqual((result["state"], result["blocker"]), ("open", wanted))

    def test_gitlab_pipeline_and_review_requirements(self):
        for detail, pipeline, wanted in [
            ("conflict", None, "conflict"), ("need_rebase", None, "conflict"),
            ("preparing", None, "computing"), ("mergeable", "success", "review_unverified"),
            ("mergeable", None, "ci_missing"),
            ("ci_must_pass", "running", "ci_running"), ("ci_still_running", None, "ci_running"),
            ("ci_must_pass", "failed", "ci_failed"), ("not_approved", None, "other:not_approved"),
            ("mergeable", "failed", "ci_failed"),
        ]:
            with self.subTest(detail=detail, pipeline=pipeline):
                result = self.status("gitlab", {"state": "opened", "detailed_merge_status": detail,
                                               "head_pipeline": {"status": pipeline} if pipeline else None})
                self.assertEqual((result["state"], result["blocker"]), ("open", wanted))

    def test_only_confirmed_merge_returns_commit(self):
        github = {"state": "MERGED", "mergeCommit": {"oid": "abc"}}
        gitlab = {"state": "merged", "squash_commit_sha": "abc", "merge_commit_sha": "def"}
        expected = {"state": "merged", "merge_commit": "abc", "blocker": "none"}
        self.assertEqual(self.status("github", github), expected)
        self.assertEqual(self.status("gitlab", gitlab), expected)
        gitlab["squash_commit_sha"] = ""
        self.assertEqual(self.status("gitlab", gitlab)["merge_commit"], "def")
        self.assertEqual(self.status("github", {**github, "state": "CLOSED"}),
                         {"state": "closed", "merge_commit": "", "blocker": "none"})

    def test_incomplete_or_unknown_output_cannot_report_success(self):
        for source in ["", "[]", "{}", '{"state":"OPEN"}', '{"state":"INVALID"}',
                       '{"state":"MERGED","mergeCommit":[]}', '{"state":"OPEN","statusCheckRollup":[null]}']:
            self.bb("pr-status", "github", data=source, code=2)
        self.bb("pr-status", "gitlab", data='{"state":"opened"}', code=2)
        self.assertFalse(list(self.project.iterdir()))
