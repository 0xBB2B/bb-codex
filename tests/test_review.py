"""只在临时 Git 仓库和模拟的 gh/glab 上核验平台交付，绝不访问真实项目。"""
import copy
import json
import os
import sys
from pathlib import Path

from support import ProjectTest
from test_delivery import BODY, TOPIC

FAKE = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
assert args[0] == "api" and "--hostname" in args
assert not any(word in args for word in ("PUT", "POST", "DELETE", "merge", "approve"))
data = json.loads(Path(os.environ["FIXTURE"]).read_text())
if "graphql" in args:
    assert "mutation" not in " ".join(args)
    value = data["github"]
else:
    path = next(s for s in args if s.startswith(("projects/", "users/")))
    value = data["gitlab"][path]
    if isinstance(value, list) and value and isinstance(value[0], dict) and "response" in value[0]:
        value = value.pop(0)["response"]
        Path(os.environ["FIXTURE"]).write_text(json.dumps(data))
print(json.dumps(value))
'''


def connection(*nodes):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": False}}


class PlatformTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.file(".bb-spec/docs/prd/" + TOPIC + "/OVERVIEW.md", "# 导出")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.base = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", self.base)
        self.git("remote", "add", "origin", "git@github.com:org/repo.git")
        self.tree = Path(self.bb("worktree", TOPIC, "--base", "origin/main")["root"])
        self.branch = self.git("branch", "--show-current", cwd=self.tree)
        (self.tree / "change").write_text("export")
        self.git("add", "change", cwd=self.tree)
        self.git("commit", "-qm", "修复\n\nRequirement: " + TOPIC, cwd=self.tree)
        self.head = self.git("rev-parse", "HEAD", cwd=self.tree)
        self.fixture = self.root / "platform.json"
        self.env.update(PATH=str(self.root) + os.pathsep + self.env["PATH"], FIXTURE=str(self.fixture))
        for name in ("gh", "glab"):
            cli = self.root / name
            cli.write_text("#!" + sys.executable + "\n" + FAKE)
            cli.chmod(0o755)
        self.check = {"__typename": "CheckRun", "name": "unit", "status": "COMPLETED", "conclusion": "SUCCESS"}
        self.review = {"author": {"login": "other", "__typename": "User"},
                       "state": "APPROVED", "commit": {"oid": self.head}}
        self.pr = {
            "number": 9, "url": "https://github.com/org/repo/pull/9", "state": "OPEN",
            "title": "修复", "body": BODY, "isDraft": False, "author": {"login": "writer"},
            "headRefName": self.branch, "headRepository": {"nameWithOwner": "org/repo"},
            "headRefOid": self.head, "baseRefName": "main", "baseRefOid": self.base,
            "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": None,
            "latestOpinionatedReviews": connection(self.review), "reviewThreads": connection(),
            "commits": {"nodes": [{"commit": {"oid": self.head, "statusCheckRollup": {
                "contexts": connection(self.check)}}}]}, "autoMergeRequest": None, "mergeCommit": None,
        }
        self.mr = {"iid": 9, "project_id": 3, "source_project_id": 3, "target_project_id": 3,
                   "state": "opened", "draft": False, "title": "修复", "description": BODY,
                   "web_url": "https://gitlab.com/org/repo/-/merge_requests/9",
                   "source_branch": self.branch, "target_branch": "main", "sha": self.head,
                   "author": {"id": 1}, "blocking_discussions_resolved": True,
                   "detailed_merge_status": "mergeable", "has_conflicts": False,
                   "head_pipeline": {"status": "success", "sha": self.head, "id": 18, "project_id": 3}}
        self.vote = {"user": {"id": 2, "username": "other"}, "approved_at": "2026-12-20T03:02:03Z"}
        self.approvals = {"iid": 9, "project_id": 3, "approved": True,
                          "approvals_left": 0, "approved_by": [self.vote]}
        self.version = {"head_commit_sha": self.head, "created_at": "2026-12-20T03:01:00.000Z"}
        self.gitlab_path = "projects/org%2Frepo/merge_requests/9"

    def gitlab(self, **updates):
        self.git("remote", "set-url", "origin", "https://gitlab.com/org/repo.git")
        path = self.gitlab_path
        return {path: {**self.mr, **updates}, path + "/approvals": self.approvals,
                path + "/versions?per_page=1": [self.version],
                "users/2": {"id": 2, "bot": False, "state": "active", "username": "other"},
                "projects/org%2Frepo/repository/branches/main": {"commit": {"id": self.base}},
                "projects/3/pipelines/18/jobs?per_page=100": [{"name": "unit", "status": "success"}]}

    def invoke(self, data, *, platform="github", code=0, merged=False, checks=("--check", "unit")):
        if platform == "github":
            data = {"data": {"repository": {"nameWithOwner": "org/repo", "pullRequest": data}}}
        self.fixture.write_text(json.dumps({platform: data}))
        command = "verify-merge" if merged else "pr-check"
        args = ("--requirement", TOPIC) if merged else checks
        return self.bb(command, platform, "9", "--repo", "org/repo", "--base", "main",
                       *args, cwd=self.tree, code=code)

    def test_independent_opinion_on_exact_head_even_without_branch_protection(self):
        self.assertTrue(self.invoke(self.pr)["ready"])
        self.assertTrue(self.invoke({**self.pr, "reviewDecision": "APPROVED"})["ready"])
        self.assertEqual(self.git("status", "--porcelain", cwd=self.tree), "")

    def test_reject_github_stale_bot_self_unresolved_or_incomplete_approvals(self):
        for vote in [{**self.review, "author": {"__typename": "Bot", "login": "bot"}},
                     {**self.review, "author": {"__typename": "User", "login": "WRITER"}},
                     {**self.review, "commit": {"oid": self.base}},
                     {**self.review, "state": "COMMENTED"}, {**self.review, "state": "DISMISSED"}]:
            self.invoke({**self.pr, "reviewDecision": "APPROVED",
                         "latestOpinionatedReviews": connection(vote)}, code=2)
        for patch in [
            {"reviewDecision": "CHANGES_REQUESTED"}, {"reviewDecision": "REVIEW_REQUIRED"},
            {"latestOpinionatedReviews": connection()}, {"latestOpinionatedReviews": None},
            {"latestOpinionatedReviews": connection(self.review, {**self.review, "state": "CHANGES_REQUESTED"})},
            {"latestOpinionatedReviews": {**connection(self.review), "pageInfo": {"hasNextPage": True}}},
            {"reviewThreads": connection({"isResolved": False})},
        ]:
            with self.subTest(fields=list(patch)):
                self.invoke({**self.pr, **patch}, code=2)

    def test_reject_missing_stale_skipped_and_truncated_github_checks(self):
        for checks in [None, connection(), connection({**self.check, "name": "unrelated"}),
                       connection({**self.check, "conclusion": "SKIPPED"}),
                       connection({**self.check, "status": "IN_PROGRESS"}),
                       connection({**self.check, "conclusion": "FAILURE"}),
                       connection(self.check, {"__typename": "StatusContext", "state": "ERROR", "context": "lint"}),
                       {**connection(self.check), "pageInfo": {"hasNextPage": True}}]:
            pr = copy.deepcopy(self.pr)
            pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"] = checks
            self.invoke(pr, code=2)
        self.pr["commits"]["nodes"][0]["commit"]["oid"] = self.base
        self.invoke(self.pr, code=2)

    def test_request_identity_base_draft_conflicts_body_and_remote_are_mandatory(self):
        for patch in [{"state": "MERGED"}, {"state": "CLOSED"}, {"isDraft": True},
                      {"number": 10}, {"headRefName": "elsewhere"}, {"headRefOid": self.base},
                      {"baseRefName": "stable"}, {"baseRefOid": self.head},
                      {"headRepository": {"nameWithOwner": "another/repo"}},
                      {"mergeable": "CONFLICTING"}, {"autoMergeRequest": {"enabledAt": "now"}},
                      {"mergeStateStatus": "BEHIND"}, {"mergeStateStatus": "UNKNOWN"},
                      {"body": BODY.replace(TOPIC, "unrelated")}]:
            with self.subTest(patch=patch):
                self.invoke({**self.pr, **patch}, code=2)
        self.git("remote", "set-url", "origin", "https://github.com/org/not-repo.git")
        self.invoke(self.pr, code=2)

    def test_gitlab_current_approvals_pipeline_and_reviewable_version(self):
        self.assertTrue(self.invoke(self.gitlab(), platform="gitlab")["ready"])
        for patch in [{"draft": True}, {"detailed_merge_status": "approvals_syncing"},
                      {"blocking_discussions_resolved": False}, {"has_conflicts": True},
                      {"source_project_id": 4}, {"sha": self.base}, {"head_pipeline": None},
                      {"head_pipeline": {**self.mr["head_pipeline"], "sha": self.base}},
                      {"head_pipeline": {**self.mr["head_pipeline"], "status": "failed"}}]:
            self.invoke(self.gitlab(**patch), platform="gitlab", code=2)
        data = self.gitlab()
        data["projects/3/pipelines/18/jobs?per_page=100"] = [{"name": "unit", "status": "skipped"}]
        self.invoke(data, platform="gitlab", code=2)
        changed = {**self.mr, "sha": self.base}
        data = self.gitlab()
        data[self.gitlab_path] = [{"response": self.mr}, {"response": changed}]
        self.invoke(data, platform="gitlab", code=2)

    def test_gitlab_approval_needs_a_current_non_bot_identity_and_time(self):
        for patch in [{"approved": False}, {"approvals_left": 1}, {"approved_by": []},
                      {"approved_by": [{"user": {"id": 2}}]},
                      {"approved_by": [{**self.vote, "user": {"id": 1}}]},
                      {"approved_by": [{**self.vote, "approved_at": "2026-12-20T03:00:00Z"}]}]:
            data = self.gitlab()
            data[self.gitlab_path + "/approvals"] = {**self.approvals, **patch}
            self.invoke(data, platform="gitlab", code=2)
        data = self.gitlab()
        data["users/2"]["bot"] = True
        self.invoke(data, platform="gitlab", code=2)
        data = self.gitlab()
        data[self.gitlab_path + "/versions?per_page=1"][0]["head_commit_sha"] = self.base
        self.invoke(data, platform="gitlab", code=2)

    def test_required_check_name_or_at_least_one_gitlab_job_must_be_proven(self):
        self.invoke(self.pr, checks=(), code=2)
        self.invoke({**self.pr, "body": BODY.replace("理解检查由用户明确跳过", "待核实")}, code=2)
        data = self.gitlab()
        self.assertTrue(self.invoke(data, platform="gitlab", checks=())["ready"])
        data["projects/3/pipelines/18/jobs?per_page=100"] = []
        self.invoke(data, platform="gitlab", checks=(), code=2)
        data["projects/3/pipelines/18/jobs?per_page=100"] = [{"name": "unit", "status": "skipped"}]
        self.invoke(data, platform="gitlab", checks=(), code=2)

    def test_merged_means_reachable_commit_with_all_requirement_trailers(self):
        self.invoke(self.pr, merged=True, code=2)
        self.pr.update(state="MERGED", mergeCommit={"oid": self.head})
        self.invoke(self.pr, merged=True, code=2)
        self.git("update-ref", "refs/remotes/origin/main", self.head)
        self.assertTrue(self.invoke(self.pr, merged=True)["verified"])
        self.pr["mergeCommit"]["oid"] = self.base
        self.invoke(self.pr, merged=True, code=2)
        data = self.gitlab(state="merged", squash_commit_sha=self.head, merge_commit_sha=None)
        self.assertTrue(self.invoke(data, platform="gitlab", merged=True)["verified"])
        data[self.gitlab_path]["squash_commit_sha"] = ""
        self.invoke(data, platform="gitlab", merged=True, code=2)
