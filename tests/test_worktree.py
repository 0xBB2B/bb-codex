import shutil
from pathlib import Path

from support import ROOT, ProjectTest

TOPIC = "2026-12-22.运费"
BRANCH = "bb-spec/" + TOPIC


class WorktreeTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.source = self.file("app.txt", "baseline")
        self.file(".bb-spec.yaml", "base_dir: .bb-spec\n")
        self.git("add", "--", "app.txt", ".bb-spec.yaml")
        self.git("commit", "-qm", "initial")
        self.base = self.git("rev-parse", "HEAD")

    def test_create_reuse_and_resume_leave_original_untouched(self):
        self.file("app.txt", "保留用户的暂存改动")
        self.git("add", "--", "app.txt")
        self.file("app.txt", "保留用户的未暂存改动")
        self.file(".env", "不复制")
        before = self.git("status", "--porcelain")
        self.assertEqual(self.bb("status")["worktree"]["kind"], "primary")
        created = self.bb("worktree", TOPIC)
        tree = Path(created["root"])
        self.assertTrue(created["created"])
        self.assertTrue(created["dirty_source"])
        self.assertIn(self.root / "personal/worktrees", tree.parents)
        self.assertEqual(self.git("branch", "--show-current", cwd=tree), BRANCH)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=tree), self.base)
        self.assertEqual((tree / "app.txt").read_text(), "baseline")
        self.assertFalse((tree / ".env").exists())
        self.approve_documents(TOPIC, tree)
        (tree / "app.txt").write_text("本任务进行中")
        self.bb("start", TOPIC, "--goal", "运费", "--step", "one", cwd=tree)
        for cwd in (self.project, tree):
            again = self.bb("worktree", TOPIC, cwd=cwd)
            self.assertFalse(again["created"])
            self.assertEqual(Path(again["root"]), tree)
        self.assertEqual(self.bb("status", TOPIC)["root"], str(tree))
        self.assertEqual(self.bb("status", cwd=tree)["worktree"]["kind"], "linked")
        self.assertEqual(self.bb("status")["worktree"]["tasks"][TOPIC], str(tree))
        self.bb("mark", TOPIC, "one", "red", "错误目录", code=2)
        self.assertEqual((tree / "app.txt").read_text(), "本任务进行中")
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.source.read_text(), "保留用户的未暂存改动")
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertFalse((self.project / ".bb-spec").exists())

    def test_start_in_primary_places_progress_in_real_worktree(self):
        self.git("switch", "-qc", "feature")
        self.assertIn("TECH.md", self.bb("start", TOPIC, "--goal", "测试", "--step", "one", code=2))
        tree = Path(self.bb("status", TOPIC)["root"])
        self.assertFalse((tree / ".bb-spec/docs/plan").exists())
        self.approve_documents(TOPIC, tree)
        output = self.bb("start", TOPIC, "--goal", "测试", "--step", "one")
        tree = Path(output["root"])
        self.assertNotEqual(self.project, tree)
        self.assertEqual(self.git("rev-parse", "--show-toplevel", cwd=tree), str(tree))
        self.assertIn(tree, Path(output["path"]).parents)
        self.assertTrue(Path(output["path"]).exists())
        self.assertEqual(output["branch"], BRANCH)
        self.assertFalse((self.project / ".bb-spec").exists())
        self.bb("start", TOPIC, "--goal", "重复", "--step", "two", code=2)
        self.assertEqual(self.bb("status", TOPIC)["tasks"][0]["goal"], "测试")

    def test_new_task_uses_remote_default_not_unrelated_local_feature(self):
        self.git("remote", "add", "origin", "https://example.org/owner/repo")
        self.git("update-ref", "refs/remotes/origin/trunk", self.base)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.git("switch", "-qc", "feature")
        self.source.write_text("其他需求")
        self.git("commit", "-qam", "另一功能")
        self.approve_documents(TOPIC, self.bb("worktree", TOPIC)["root"])
        task = self.bb("start", TOPIC, "--goal", "独立修复", "--step", "one")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=task["root"]), self.base)
        own = self.bb("worktree", "other", "--base", "HEAD")
        self.assertEqual((Path(own["root"]) / "app.txt").read_text(), "其他需求")
        self.assertEqual(self.git("branch", "--show-current"), "feature")
        self.assertEqual(self.source.read_text(), "其他需求")

    def test_ambiguous_remotes_need_explicit_base_only_for_new_tasks(self):
        for remote in ("origin", "upstream"):
            self.git("remote", "add", remote, f"https://example.org/{remote}/repo")
            self.git("update-ref", f"refs/remotes/{remote}/main", self.base)
            self.git("symbolic-ref", f"refs/remotes/{remote}/HEAD", f"refs/remotes/{remote}/main")
        self.assertIn("--base", self.bb("worktree", TOPIC, code=2))
        result = self.bb("worktree", TOPIC, "--base", "upstream/main")
        self.assertEqual(self.bb("worktree", TOPIC)["root"], result["root"])

    def test_linked_default_branch_is_not_a_task_branch(self):
        self.git("switch", "-qc", "feature")
        linked = self.root / "primary branch"
        self.git("worktree", "add", "-q", str(linked), "main")
        self.bb("start", TOPIC, "--goal", "修正", "--step", "test", cwd=linked, code=2)
        self.assertFalse((linked / ".bb-spec").exists())

    def test_refuse_collision_unsafe_location_and_unrelated_task(self):
        for value in ("../a", "bad/branch", "--bad", "x..y"):
            self.bb("worktree", value, code=2)
        self.bb("worktree", TOPIC, "--base", "missing", code=2)
        self.assertEqual(self.git("branch", "--list", BRANCH), "")
        self.env["BB_SPEC_HOME"] = str(self.project / "nested")
        self.bb("worktree", TOPIC, code=2)
        self.assertFalse((self.project / "nested").exists())
        self.env["BB_SPEC_HOME"] = str(self.root / "personal")
        folder = self.root / "personal/worktrees" / self.project.name / TOPIC
        folder.mkdir(parents=True)
        (folder / "mine").write_text("原文件")
        self.bb("worktree", TOPIC, code=2)
        self.assertEqual((folder / "mine").read_text(), "原文件")
        self.git("branch", "bb-spec/other")
        self.bb("worktree", "other", code=2)
        tree = Path(self.bb("worktree", "new")["root"])
        self.bb("worktree", "another", cwd=tree, code=2)
        self.assertEqual(self.git("branch", "--list", "bb-spec/another"), "")

    def test_codex_existing_linked_checkout_is_reused(self):
        existing = self.root / "Codex worktree"
        self.git("worktree", "add", "-q", "--detach", str(existing), "HEAD")
        before = self.git("worktree", "list", "--porcelain")
        result = self.bb("worktree", TOPIC, cwd=existing)
        self.assertFalse(result["created"])
        self.assertEqual(result["root"], str(existing))
        self.assertEqual(self.git("worktree", "list", "--porcelain"), before)
        self.approve_documents(TOPIC, existing)
        self.assertEqual(self.bb("status", TOPIC)["root"], str(existing))
        self.assertEqual(self.bb("status", TOPIC)["tasks"][0]["state"], "ready_to_start")
        self.bb("start", TOPIC, "--goal", "续作", "--step", "one", cwd=existing)
        self.assertEqual(self.bb("status")["worktree"]["tasks"][TOPIC], str(existing))
        self.assertEqual(self.bb("status", TOPIC)["root"], str(existing))
        self.assertEqual(self.bb("worktree", TOPIC)["root"], str(existing))
        self.assertEqual(self.git("worktree", "list", "--porcelain"), before)

    def test_preflight_catches_invalid_tasks_and_inaccessible_git_before_writes(self):
        before = self.git("worktree", "list", "--porcelain")
        self.bb("start", TOPIC, "--goal", "  ", "--step", "one", code=2)
        self.bb("start", TOPIC, "--goal", "目标", "--step", "one", "--step", "one", code=2)
        self.assertEqual(self.git("worktree", "list", "--porcelain"), before)
        self.env["PATH"] = str(self.root / "no-git")
        self.assertIn("Git", self.bb("start", TOPIC, "--goal", "目标", "--step", "one", code=2))
        self.assertFalse((self.project / ".bb-spec").exists())

    def test_trace_before_first_prd_is_read_only(self):
        result = self.bb("trace", "main")
        for field in ("new", "merged", "drafts", "unknown", "modified_frozen"):
            self.assertEqual(result[field], [])
        self.assertFalse((self.project / ".bb-spec").exists())

    def test_uncommitted_local_rules_remain_read_only_and_branch_rules_take_precedence(self):
        pack = self.project / ".bb-spec/packs/godot"
        shutil.copytree(ROOT / "examples/packs/godot", pack)
        self.file(".bb-spec/rules.json", '{"disable":["backend"]}')
        self.file(".env", "unrelated")
        before = self.git("status", "--porcelain")
        tree = Path(self.bb("worktree", TOPIC)["root"])
        self.assertEqual(self.bb("status", cwd=tree)["packs"]["godot"]["source"], "project-local")
        self.assertNotIn("backend", self.bb("status", cwd=tree)["packs"])
        (tree / "project.godot").write_text("")
        result = self.bb("rules", "--file", "script.gd", "--show", cwd=tree)["rules"]
        self.assertIn("godot/gdscript", {rule["id"] for rule in result})
        self.assertTrue(all(Path(rule["path"]).parent == pack for rule in result))
        self.assertFalse((tree / ".bb-spec/packs").exists())
        self.assertFalse((tree / ".env").exists())
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.git("add", ".bb-spec/packs", ".bb-spec/rules.json")
        self.git("commit", "-qm", "与原工作树分开维护的规则")
        self.assertNotIn("godot", self.bb("status", cwd=tree)["packs"])
        self.assertIn("backend", self.bb("status", cwd=tree)["packs"])
        shutil.copytree(pack, tree / ".bb-spec/packs/godot")
        self.assertEqual(self.bb("status", cwd=tree)["packs"]["godot"]["source"], "project")

    def test_multi_repo_preserves_layout_and_custom_docs(self):
        parent = self.root / "multi"
        parent.mkdir()
        (parent / ".bb-spec.yaml").write_text("base_dir: ./")
        for repo in ("services/api", "docs"):
            self.git("init", "-q", "-b", "trunk", repo, cwd=parent)
            self.git("commit", "--allow-empty", "-qm", "initial", cwd=parent / repo)
        args = ("worktree", TOPIC, "--repo", "services/api", "--repo", "docs")
        self.bb("worktree", TOPIC, "--repo", "../outside", cwd=parent, code=2)
        self.bb("worktree", TOPIC, "--repo", "services/api", "--repo", "missing", cwd=parent, code=2)
        self.assertEqual(self.git("branch", "--list", BRANCH, cwd=parent / "services/api"), "")
        result = self.bb(*args, cwd=parent)
        tree = Path(result["root"])
        self.assertEqual(self.bb(*args, cwd=parent)["root"], str(tree))
        for repo in ("services/api", "docs"):
            self.assertEqual(self.git("branch", "--show-current", cwd=tree / repo), BRANCH)
            self.assertEqual(self.git("branch", "--show-current", cwd=parent / repo), "trunk")
        self.assertEqual(self.bb("status", cwd=tree / "services/api")["docs"], str(tree / "docs"))
        self.assertFalse((parent / "docs/plan").exists())
