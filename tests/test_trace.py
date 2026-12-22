from support import ProjectTest

OLD = "2026-10-01.login"
NEW = "2026-12-21.auth"
DRAFT = "2026-12-22.export"


class TraceTest(ProjectTest):
    def commit(self, message, cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-qm", message, cwd=cwd)

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.file(".bb-spec/docs/prd/" + OLD + "/OVERVIEW.md", "合并过")
        self.file("src/a file.txt", "one")
        self.file("删掉的文件.txt", "bye")
        self.commit("initial")
        self.git("switch", "-qc", "feature/a")
        self.file("src/a file.txt", "two")
        (self.project / "删掉的文件.txt").unlink()
        self.file(".bb-spec/docs/prd/" + NEW + "/OVERVIEW.md", "未合并")
        self.commit(f"update\n\nRequirement: {OLD}，{NEW}\nRequirement: missing, none")
        self.file(".bb-spec/docs/prd/" + DRAFT + "/OVERVIEW.md", "草案")

    def test_trace_handles_old_new_uncommitted_missing(self):
        result = self.bb("trace", "main")
        self.assertEqual(result["merged"], [OLD])
        self.assertEqual(result["new"], [NEW])
        self.assertEqual(result["drafts"], [DRAFT])
        self.assertEqual(result["unknown"], ["missing"])
        self.assertEqual(result["modified_frozen"], [])
        self.file(".bb-spec/docs/prd/" + OLD + "/TECH.md", "未提交修改")
        self.assertEqual(self.bb("trace", "main")["modified_frozen"], [OLD])

    def test_invalid_base_fails_closed(self):
        for cmd in ("quiz-diff", "trace"):
            self.bb(cmd, "not-a-ref", code=2)
            self.bb(cmd, "--", "--help", code=2)
            self.bb(cmd, "main:README.md", code=2)

    def test_modified_frozen_detects_staged_content_hidden_by_worktree(self):
        path = ".bb-spec/docs/prd/" + OLD + "/OVERVIEW.md"
        self.file(path, "要提交的变更")
        self.git("add", "--", path)
        self.file(path, "合并过")
        self.assertEqual(self.bb("trace", "main")["modified_frozen"], [OLD])

    def test_legacy_none_explanation_is_not_a_requirement(self):
        self.git("commit", "--allow-empty", "-qm",
                 "docs\n\nRequirement: none（仓库不维护 PRD，沿用已有做法）\n"
                 "Requirement: none (explanation, more details)\nRequirement: none, another")
        self.assertEqual(self.bb("trace", "main")["unknown"], ["another", "missing"])

    def test_content_diff_with_deletion_and_amend(self):
        first = self.bb("quiz-diff", "main")
        self.assertIn("删掉的文件.txt", first["new"])
        self.assertFalse((self.project / ".bb-spec/.cache").exists())
        self.assertEqual(first["new"], self.bb("quiz-diff", "main", "--save")["new"])
        self.assertEqual(self.bb("quiz-diff", "main")["new"], [])
        self.assertEqual(self.bb("quiz-diff", "main")["changed"], [])
        self.git("commit", "--amend", "-qm", "different message")
        self.assertEqual(self.bb("quiz-diff", "main")["changed"], [])
        self.file("src/a file.txt", "three")
        self.file("删掉的文件.txt", "bye")
        self.commit("edit")
        result = self.bb("quiz-diff", "main")
        self.assertIn("src/a file.txt", result["changed"])
        self.assertIn("删掉的文件.txt", result["gone"])
        self.assertIn(".bb-spec/docs/prd/" + DRAFT + "/OVERVIEW.md", result["new"])
        self.git("switch", "-qc", "other")
        self.assertIn("src/a file.txt", self.bb("quiz-diff", "main")["new"])

    def test_multi_repo_different_base_names(self):
        self.file(".bb-spec.yaml", "base_dir: ./")
        self.git("init", "-q", "-b", "trunk", "docs")
        self.file("docs/prd/" + OLD + "/OVERVIEW.md", "# 旧")
        docs = self.project / "docs"
        self.commit("initial", cwd=docs)
        self.git("switch", "-qc", "feature/a", cwd=docs)
        self.file("docs/prd/" + NEW + "/OVERVIEW.md", "# 新")
        self.commit("draft", cwd=docs)
        result = self.bb("trace", "main", "--docs-base", "trunk")
        self.assertEqual(result["new"], [NEW])
        self.assertEqual(result["merged"], [OLD])
        self.bb("trace", "main", code=2)
