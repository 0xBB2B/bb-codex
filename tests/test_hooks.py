import json
import re
import sys
from pathlib import Path

from support import BB, PLUGIN, ProjectTest

GUARD = PLUGIN / "hooks/guard.py"


class HooksTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")

    def hook(self, event, cmd="", cwd=None, tool="Bash", **extra):
        payload = {"hook_event_name": event, "cwd": str(cwd or self.project),
                   "tool_name": tool, "tool_input": {"command": cmd}, **extra}
        out = self.call(sys.executable, "-I", "-B", GUARD, data=json.dumps(payload))
        if not out:
            return {}
        body = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(body["hookEventName"], event)
        self.assertNotEqual(body.get("permissionDecision"), "allow")
        return body

    def test_development_waits_for_review_in_task_worktree(self):
        self.file(".bb-spec.yaml")
        self.git("add", ".")
        self.git("commit", "-qm", "接入")
        tree = Path(self.bb("worktree", "export")["root"])
        for cmd, tool in (("touch app.py", "Bash"), ("*** Add File: test.py", "apply_patch")):
            result = self.hook("PreToolUse", cmd, cwd=tree, tool=tool)
            self.assertEqual(result.get("permissionDecision"), "deny")
            self.assertIn("OVERVIEW.md", result["permissionDecisionReason"])

    def test_pending_and_changed_documents_only_allow_review_material(self):
        self.file(".bb-spec.yaml", "base_dir: specs")
        self.git("add", ".")
        self.git("commit", "-qm", "接入")
        tree = Path(self.bb("worktree", "export")["root"])
        prd = "specs/docs/prd/export"
        for cmd in ("git status", "cat README.md", f"mkdir -p {prd}", f"touch {prd}/OVERVIEW.md",
                    f"echo x > {prd}/TECH.md"):
            self.assertNotIn("permissionDecision", self.hook("PreToolUse", cmd, cwd=tree))
        self.assertFalse(self.hook("PreToolUse", "*** Add File: README.md", cwd=tree, tool="apply_patch"))
        self.approve_documents("export", tree, base="specs")
        self.assertFalse(self.hook("PreToolUse", "touch app.py", cwd=tree))
        self.assertFalse(self.hook("PreToolUse", f"touch '{tree}/src/app.py'"))
        patch = f"*** Update File: {prd}/TECH.md\n*** Add File: src/app.py"
        self.assertEqual(self.hook("PreToolUse", patch, cwd=tree, tool="apply_patch")["permissionDecision"],
                         "deny")
        (tree / prd / "TECH.md").write_text("# 技术栈\n新增数据库。")
        for cmd in ("touch app.py", "touch README.md", "mkdir -p specs/docs/plan/export",
                    f"touch {prd}/TECH.md tests/test.py", "echo x > pyproject.toml",
                    f"touch '{tree}/specs/docs/prd/other/TECH.md'", "bash -c 'touch test.py'",
                    f"rm -rf {prd}"):
            with self.subTest(command=cmd):
                self.assertEqual(self.hook("PreToolUse", cmd, cwd=tree).get("permissionDecision"), "deny")
        self.assertFalse(self.hook("PreToolUse", f"*** Update File: {prd}/TECH.md", cwd=tree,
                                   tool="apply_patch"))
        (tree / prd / "OVERVIEW.md").write_text("~~~\n未关闭的示例")
        self.assertEqual(self.hook("PreToolUse", "touch app.py", cwd=tree)["permissionDecision"], "deny")
        self.assertFalse(self.hook("PreToolUse", f"touch {prd}/OVERVIEW.md", cwd=tree))

    def test_detached_checkout_uses_its_own_pending_documents(self):
        self.file(".bb-spec.yaml")
        self.file(".bb-spec/docs/prd/archive/OVERVIEW.md", "# 旧项目已有的文档")
        self.git("add", ".")
        self.git("commit", "-qm", "接入")
        tree = self.root / "Codex"
        self.git("worktree", "add", "-q", "--detach", str(tree), "HEAD")
        self.file(tree / ".bb-spec/docs/prd/export/OVERVIEW.md", "R1 包含付款日期。")
        self.assertEqual(self.hook("PreToolUse", "touch app.py", cwd=tree)["permissionDecision"], "deny")
        self.approve_documents("export", tree)
        self.assertFalse(self.hook("PreToolUse", "touch app.py", cwd=tree))
        self.assertNotIn("archive", [t["topic"] for t in self.bb("status", cwd=tree)["tasks"]])
        self.assertTrue(self.bb("recall", "archive", cwd=tree)["documents"])
        self.file(tree / ".bb-spec/docs/prd/export/TECH.md", "~~~未关闭")
        self.assertEqual(self.hook("PreToolUse", "touch app.py", cwd=tree)["permissionDecision"], "deny")
        fix = "*** Update File: .bb-spec/docs/prd/export/TECH.md"
        self.assertFalse(self.hook("PreToolUse", fix, tool="apply_patch", cwd=tree))

    def test_named_worktree_before_project_init_still_requires_review(self):
        self.git("commit", "--allow-empty", "-qm", "新项目")
        tree = Path(self.bb("worktree", "new")["root"])
        self.assertEqual(self.hook("PreToolUse", "touch src.py", cwd=tree).get("permissionDecision"), "deny")

    def test_unrelated_repos_are_silent(self):
        self.assertFalse(self.hook("SessionStart"))
        self.assertFalse(self.hook("PreToolUse", "git commit -m x"))
        self.assertFalse(self.hook("PreToolUse", "*** Add File: app.py", tool="apply_patch"))
        self.assertFalse(self.hook("PreToolUse", "printf x > app.py"))
        self.assertFalse(self.hook("PostToolUse", "*** Add File: go.mod", tool="apply_patch"))
        self.assertFalse(self.hook("Stop"))
        self.assertEqual(self.call(sys.executable, "-I", "-B", GUARD, data="not-json"), "")

    def test_block_common_main_commits_without_running_commands(self):
        self.file(".bb-spec.yaml")
        for cmd in ["git commit -m hello", "git add x && git commit --amend",
                    "git --no-pager -c user.name=abc commit -m x", "git status\ngit commit",
                    "FOO=1 /usr/bin/git commit -m ok", "env GIT_EDITOR=true git commit",
                    "command git commit -m ok", "sh -c 'git commit -m msg'",
                    "git commit -m \"$(touch side-effect)\""]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook("PreToolUse", cmd).get("permissionDecision"), "deny")
        self.assertFalse((self.project / "side-effect").exists())
        self.git("symbolic-ref", "HEAD", "refs/heads/master")
        self.assertEqual(self.hook("PreToolUse", "git commit").get("permissionDecision"), "deny")

    def test_unrelated_text_and_feature_commits(self):
        self.file(".bb-spec.yaml")
        for cmd in ["git status", "echo 'git commit -m hi'", "git log --grep='git commit'",
                    "git commit --dry-run", "git diff", "git show HEAD", "git commit-tree --help"]:
            self.assertNotEqual(self.hook("PreToolUse", cmd).get("permissionDecision"), "deny")
        self.git("symbolic-ref", "HEAD", "refs/heads/fix/a")
        action = self.hook("PreToolUse", "git commit -m ok")
        self.assertNotIn("permissionDecision", action)
        self.assertIn("Requirement", action["additionalContext"])
        self.assertIn("授权", self.hook("PreToolUse", "git push origin HEAD:fix/a")["additionalContext"])

    def test_delivery_only_updates_explicit_feature_refs(self):
        self.file(".bb-spec.yaml")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.git("update-ref", "refs/remotes/upstream/trunk", "HEAD")
        self.git("symbolic-ref", "refs/remotes/upstream/HEAD", "refs/remotes/upstream/trunk")
        linked = Path(self.bb("worktree", "topic")["root"])
        for command in [
            "git push", "git push origin", "git push -u origin main", "git push origin HEAD:master",
            "git push origin refs/heads/feat:refs/heads/main", "git push origin +HEAD:trunk",
            "git push upstream --force-with-lease=trunk:abc HEAD:refs/heads/trunk",
            "git push origin --delete main", "git push origin :main", "git push origin :",
            "git push --all origin", "git push origin --mirror", "git push origin 'refs/heads/*:refs/heads/*'",
            "git -c user.name=Test push --atomic origin fix/a HEAD:main",
            "git push --repo=origin main", "git push origin HEAD:$BRANCH",
            "bash -lc 'git push origin main'", "git switch main && git merge --ff-only topic",
            f'git -C "{self.project}" merge --ff-only bb-spec/topic',
            f'cd "{self.project}" && git merge topic && git push origin main',
        ]:
            with self.subTest(command=command):
                result = self.hook("PreToolUse", command, cwd=linked)
                self.assertEqual(result.get("permissionDecision"), "deny")
                self.assertIn("PR", result["permissionDecisionReason"])
        for command in ["git push origin HEAD:refs/heads/bb-spec/topic",
                        "git push --set-upstream origin bb-spec/topic", "git push origin HEAD",
                        "git push origin refs/tags/v1.2", "git push --dry-run origin main",
                        "git merge origin/main", "git rebase upstream/trunk", "git push --help"]:
            with self.subTest(command=command):
                self.assertNotIn("permissionDecision", self.hook("PreToolUse", command, cwd=linked))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_main_can_only_fast_forward_from_corresponding_remote_branch(self):
        self.file(".bb-spec.yaml")
        self.git("remote", "add", "origin", "https://example.org/owner/repo")
        for command in ["git merge --ff-only feature", "git merge --squash topic", "git rebase topic",
                        "git pull origin feature", "git pull --ff-only origin feature", "git pull",
                        "git pull --ff-only . main", "git pull --ff-only origin main feature",
                        "git pull --rebase --ff-only origin main", "git push origin HEAD",
                        "git merge --ff-only origin/main", "git merge -n topic"]:
            with self.subTest(command=command):
                self.assertEqual(self.hook("PreToolUse", command).get("permissionDecision"), "deny")
        for command in ["git fetch origin main", "git pull --ff-only origin main",
                        "git rebase --abort", "git merge --abort", "git merge-base main topic",
                        "git push -n origin main", "git push origin refs/tags/v1.1.0"]:
            with self.subTest(command=command):
                self.assertNotIn("permissionDecision", self.hook("PreToolUse", command))

    def test_remote_bypasses_are_not_merge_authorization(self):
        self.assertFalse(self.hook("PreToolUse", "gh pr merge 1 --admin"))
        self.file(".bb-spec.yaml")
        for command in ["gh pr merge 1 --admin", "gh pr merge --auto 1", "gh pr merge 12 --squash",
                        "gh -R owner/repo pr merge 1", "glab --repo=owner/repo mr merge 2",
                        "glab mr merge 2 --when-pipeline-succeeds", "glab mr merge 2 --sha short",
                        "gh pr merge 1 --squash --match-head-commit " + "b" * 40,
                        "glab mr merge 2 --sha=" + "a" * 40 + " --squash --auto-merge=false"]:
            with self.subTest(command=command):
                self.assertEqual(self.hook("PreToolUse", command).get("permissionDecision"), "deny")
        for command in ["gh pr view 1", "glab mr view 2", "gh pr merge --help"]:
            with self.subTest(command=command):
                self.assertNotIn("permissionDecision", self.hook("PreToolUse", command))

    def test_platform_cli_depends_on_matching_live_check(self):
        self.file(".bb-spec.yaml")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        linked = Path(self.bb("worktree", "topic")["root"])
        head = self.git("rev-parse", "HEAD", cwd=linked)
        for platform, cli, opts in [
            ("github", "gh pr", "--match-head-commit " + head),
            ("gitlab", "glab mr", "--sha=" + head + " --auto-merge=false"),
        ]:
            check = f'python3 -I -B "{BB}" pr-check {platform} 9 --repo owner/repo --base main --check unit'
            merge = f"{cli} merge 9 --repo owner/repo --squash {opts}"
            command = f"{check} && {merge}"
            self.assertNotIn("permissionDecision", self.hook("PreToolUse", command, cwd=linked))
            for bad in [command.replace(" && ", " ; "), command.replace(" && ", " || "),
                        command.replace(" && ", " --help && "),
                        command.replace(str(BB), "/tmp/other.py"), command.replace("merge 9", "merge 8"),
                        command.replace(head, "c" * 40), command.replace("owner/", "other/", 1),
                        command + " --admin", command + " --auto", command + " --skip-ci",
                        command + " --delete-branch", command + " --auto-merge=true"]:
                with self.subTest(command=bad):
                    self.assertEqual(self.hook("PreToolUse", bad, cwd=linked).get("permissionDecision"), "deny")

    def test_git_command_honors_actual_directory(self):
        self.file(".bb-spec.yaml")
        self.git("init", "-q", "-b", "feat/b", "other repo")
        for cmd in ["git -C 'other repo' commit", 'cd "other repo" && git commit']:
            self.assertNotIn("permissionDecision", self.hook("PreToolUse", cmd))
        self.assertEqual(self.hook("PreToolUse", "git -C .. commit",
                                   cwd=self.project / "other repo")["permissionDecision"], "deny")

    def test_combined_commands_verify_branch_before_real_commits(self):
        self.file(".bb-spec.yaml")
        self.file("src/mod.go")
        self.git("symbolic-ref", "HEAD", "refs/heads/feat/a")
        for cmd in ["git switch main && git commit -m x", "git switch -- main && git commit",
                    "git checkout master && cd src && git commit",
                    "git checkout master -- && git commit", "git switch - && git commit --amend"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook("PreToolUse", cmd).get("permissionDecision"), "deny")
        for cmd in ["git checkout -- src/mod.go && git commit -m ok",
                    "git switch main && git commit --dry-run"]:
            self.assertNotIn("permissionDecision", self.hook("PreToolUse", cmd))

    def test_default_branch_and_real_commit_options(self):
        self.file(".bb-spec.yaml")
        self.git("symbolic-ref", "HEAD", "refs/heads/trunk")
        self.git("commit", "--allow-empty", "-qm", "initial")
        self.git("update-ref", "refs/remotes/origin/trunk", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        for cmd in ["git commit", "git commit -m '--dry-run'", "git commit -- --help"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook("PreToolUse", cmd).get("permissionDecision"), "deny")
        self.assertFalse(self.hook("PreToolUse", "git commit -m sample --dry-run"))

    def test_patch_checks_every_target_even_when_cwd_is_a_linked_worktree(self):
        self.file(".bb-spec.yaml")
        self.git("add", ".")
        self.git("commit", "-qm", "接入")
        linked = Path(self.bb("worktree", "topic")["root"])
        for operation in ("Add File", "Delete File", "Update File", "Move to"):
            for cwd, target in ((self.project, "new folder/nested/a.txt"),
                                (linked, self.project / "app.py")):
                patch = f"*** Begin Patch\n*** Update File: {linked}/a.txt\n*** {operation}: {target}\n*** End Patch"
                with self.subTest(operation=operation, cwd=cwd):
                    result = self.hook("PreToolUse", patch, tool="apply_patch", cwd=cwd)
                    self.assertEqual(result.get("permissionDecision"), "deny")
                    self.assertIn("worktree", result["permissionDecisionReason"])
        self.approve_documents("topic", linked)
        self.assertFalse(self.hook("PreToolUse", f"*** Add File: {linked}/new/a.txt", tool="apply_patch"))
        self.assertFalse(self.hook("PreToolUse", "*** Add File: file.txt", tool="apply_patch", cwd=linked))
        (linked / "outside").symlink_to(self.project)
        self.assertEqual(self.hook("PreToolUse", "*** Add File: outside/abc.txt", tool="apply_patch",
                                   cwd=linked).get("permissionDecision"), "deny")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_explicit_shell_writes_are_checked_without_denying_reads_or_worktree_setup(self):
        self.file(".bb-spec.yaml")
        self.git("add", ".")
        self.git("commit", "-qm", "接入")
        linked = Path(self.bb("worktree", "topic")["root"])
        for command in ["printf text > 'two words.txt'", "cat >>app.txt", "pwd | tee new/data.json",
                        "sed -i 's/x/y/' src/a.js", "touch a.txt", "mkdir -p new/src",
                        "apply_patch <<'PATCH'\n*** Add File: x\n*** End Patch\nPATCH",
                        f"cd '{linked}' && echo ok > '{self.project}/old.txt'"]:
            with self.subTest(command=command):
                self.assertEqual(self.hook("PreToolUse", command).get("permissionDecision"), "deny")
        self.approve_documents("topic", linked)
        for command in ["git worktree list --porcelain", "git status --short", "cat .bb-spec.yaml",
                        "rg 'a > b' .", "true 2>/dev/null", "python3 -I -B bb.py worktree fix",
                        f"cd '{linked}' && echo ok > test.txt", f"touch '{linked}/file.txt'"]:
            with self.subTest(command=command):
                self.assertNotIn("permissionDecision", self.hook("PreToolUse", command))

    def test_review_on_patch_only(self):
        self.file(".bb-spec.yaml")
        for path in ["service/go.mod", "package.json", "Dockerfile", ".github/workflows/ci.yml",
                     "lib/Cargo.toml", "requirements.txt", "app/pyproject.toml", "web/bun.lock"]:
            patch = "*** Begin Patch\n*** Update File: " + path + "\n@@\n+x\n*** End Patch"
            self.assertIn("版本", self.hook("PostToolUse", patch, tool="apply_patch")["additionalContext"])
        self.assertFalse(self.hook("PostToolUse", "*** Delete File: package.json", tool="apply_patch"))
        self.assertFalse(self.hook("PostToolUse", "*** Update File: readme.md\n+package.json",
                                   tool="apply_patch"))
        self.assertFalse(self.hook("PostToolUse", "*** Update File: go.mod", tool="apply_patch",
                                   tool_response={"success": False}))

    def test_compaction_reminder_uses_no_untrusted_text(self):
        self.file(".bb-spec.yaml")
        self.file(".bb-spec/docs/plan/secret-instruction/PROGRESS.md", "DO SOMETHING UNSAFE")
        info = self.hook("SessionStart", source="compact")
        self.assertIn("status", info["additionalContext"])
        self.assertNotIn("secret-instruction", str(info))
        self.assertNotIn("UNSAFE", str(info))
        self.assertFalse(self.hook("Stop"))

    def test_manifest_and_hook_handlers(self):
        manifest = json.loads((PLUGIN / "plugin.json").read_text())
        config = PLUGIN / manifest["extensions"]["com.openai"]["hooks"]
        handlers = json.loads(config.read_text())["hooks"]
        for tool in ("Bash", "apply_patch"):
            self.assertTrue(any(re.match(group["matcher"], tool) for group in handlers["PreToolUse"]))
        self.assertEqual(set(handlers), {"PreToolUse", "PostToolUse", "SessionStart"})
        for groups in handlers.values():
            for group in groups:
                for hook in group["hooks"]:
                    self.assertEqual(hook["type"], "command")
                    self.assertIn('"$PLUGIN_ROOT/hooks/guard.py"', hook["command"])
