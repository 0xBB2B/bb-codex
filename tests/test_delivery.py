from pathlib import Path

from support import ProjectTest

TOPIC = "2026-12-23.export"
BODY = """## 背景
分页漏单
## 需求
导出全部
## 方案
按游标翻页
## 结果
顺序不变
## 测试
分页断言通过
## 规范
理解检查由用户明确跳过

Requirement: """ + TOPIC


class DeliveryTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.file(".bb-spec/docs/prd/old/OVERVIEW.md", "# 历史")
        self.file(".bb-spec.yaml")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.tree = Path(self.bb("worktree", TOPIC, "--base", "origin/main")["root"])
        self.approve_documents(TOPIC, self.tree)
        self.bb("decide", TOPIC, "user", "全部导出", "--why", "避免漏单", "--source", "用户指定",
                cwd=self.tree)
        self.bb("decide", TOPIC, "agent", "使用游标", "--why", "顺序稳定", "--source", "现有列表",
                cwd=self.tree)
        self.commit(TOPIC)

    def commit(self, tag):
        self.git("add", "-A", cwd=self.tree)
        self.git("commit", "-qm", "导出\n\nRequirement: " + tag, cwd=self.tree)

    def check(self, body=BODY, base="origin/main", title="修复漏单", **kw):
        return self.bb("preflight", base, "--title", title, "--quiz", "skipped",
                       data=body, cwd=self.tree, **kw)

    def test_preflight_binds_all_requirements_and_six_sections(self):
        self.assertEqual(self.check()["requirements"], [TOPIC])
        for body in [BODY.replace("## 规范", "## other"), BODY.replace("顺序不变", ""),
                     BODY.replace(TOPIC, "old"), BODY + "\n随手补充", "\n" * 55 + BODY,
                     BODY.replace("理解检查由用户明确跳过", "待定")]:
            with self.subTest(body=body):
                self.check(body, code=2)
        self.check(title="题" * 71, code=2)
        self.check(base="main", code=2)
        self.check(base="origin/absent", code=2)
        (self.tree / "api.py").write_text("revision")
        self.assertIn("工作树", self.check(code=2))
        self.commit("old")
        self.check(code=2)
        result = self.check(BODY + ", old")
        self.assertEqual(result["requirements"], [TOPIC, "old"])
        self.assertEqual(result["head"], self.git("rev-parse", "HEAD", cwd=self.tree))

    def test_unanswered_or_unfinished_work_is_not_ready(self):
        self.bb("ask", TOPIC, "format", "--stage", "contract", "--question", "日期格式",
                "--options", "UTC 或本地时区", cwd=self.tree)
        self.commit(TOPIC)
        self.assertIn("format", self.check(code=2))
        self.bb("decide", TOPIC, "user", "UTC", "--why", "兼容", "--source", "选择",
                "--resolves", "format", "--tech", "ISO 时间", cwd=self.tree)
        self.bb("start", TOPIC, "--goal", "导出", "--step", "test", cwd=self.tree)
        self.commit(TOPIC)
        self.assertIn("finish", self.check(code=2))

    def test_rejects_changed_base_and_frozen_prds(self):
        self.file("advance", "new")
        self.git("add", "advance")
        self.git("commit", "-qm", "base moved")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertIn("基线", self.check(code=2))
        self.git("update-ref", "refs/remotes/origin/main", "HEAD^")
        (self.tree / ".bb-spec/docs/prd/old/TECH.md").write_text("修改旧决定")
        self.commit("old")
        self.assertIn("old", self.check(BODY + ", old", code=2))

    def test_every_commit_needs_a_trailer_and_none_needs_a_reason(self):
        (self.tree / "README.md").write_text("标题")
        self.git("add", "README.md", cwd=self.tree)
        self.git("commit", "-qm", "缺标记", cwd=self.tree)
        self.assertIn("Requirement", self.check(code=2))
        self.git("commit", "--amend", "-qm", "文档\n\nRequirement: none", cwd=self.tree)
        self.check(code=2)
        self.git("commit", "--amend", "-qm", "文档\n\n只修标题错字\n\nRequirement: none", cwd=self.tree)
        self.assertEqual(self.check()["requirements"], [TOPIC])

    def test_code_with_a_new_prd_cannot_bypass_review_by_omitting_progress(self):
        folder = self.tree / ".bb-spec/docs/prd" / TOPIC
        (folder / "OVERVIEW.md").write_text("R1 导出权限内的订单。")
        self.commit(TOPIC)
        self.assertEqual(self.check()["preflight"], "passed")  # 只整理文档
        (self.tree / "export.py").write_text("print('new code')")
        self.commit(TOPIC)
        self.assertIn("OVERVIEW.md", self.check(code=2))

    def test_changes_after_finish_require_fresh_evidence(self):
        self.bb("start", TOPIC, "--goal", "导出", "--step", "unit", cwd=self.tree)
        (self.tree / "service.py").write_text("verified = True")
        self.bb("mark", TOPIC, "unit", "baseline", "已存在", cwd=self.tree)
        self.bb("mark", TOPIC, "unit", "green", "测试通过", "--file", "service.py", cwd=self.tree)
        self.bb("mark", TOPIC, "unit", "review", "核对完毕", cwd=self.tree)
        self.bb("finish", TOPIC, "--tests", "unit", "--acceptance", "ok", "--docs", "ok", cwd=self.tree)
        self.commit(TOPIC)
        self.assertEqual(self.check()["preflight"], "passed")
        stack = self.tree / ".bb-spec/docs/prd" / TOPIC / "TECH.md"
        original = stack.read_text()
        stack.write_text(original + "改用数据库流式查询。")
        self.commit(TOPIC)
        self.assertIn("TECH.md", self.check(code=2))
        stack.write_text(original)
        (self.tree / "service.py").write_text("verified = False")
        self.commit(TOPIC)
        self.assertIn("reopen", self.check(code=2))
