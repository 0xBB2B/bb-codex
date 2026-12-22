import json
import sys

from support import PLUGIN, ProjectTest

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

    def test_unrelated_repos_are_silent(self):
        self.assertFalse(self.hook("SessionStart"))
        self.assertFalse(self.hook("PreToolUse", "git commit -m x"))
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
        self.assertIn("授权", self.hook("PreToolUse", "git push")["additionalContext"])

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
        self.assertEqual(set(handlers), {"PreToolUse", "PostToolUse", "SessionStart"})
        for groups in handlers.values():
            for group in groups:
                for hook in group["hooks"]:
                    self.assertEqual(hook["type"], "command")
                    self.assertIn('"$PLUGIN_ROOT/hooks/guard.py"', hook["command"])
