import json
from pathlib import Path

from support import ProjectTest

A, B = "2026-10-01.order", "2026-11-05.export"
PRD = ".bb-spec/docs/prd/"


class RecallTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.file(".bb-spec.yaml", "base_dir: .bb-spec\n")
        self.file(PRD + A + "/OVERVIEW.md", "---\nfeatures: [订单列表]\n---\n# 订单\n"
                  "## 非目标\n不导出电话，避免泄露\n## 决策记录\n- 保留筛选顺序，便于核账 — 用户指定\n")
        self.file(PRD + B + "/OVERVIEW.md", "---\nfeatures: [报表, 发货导出]\n---\n# 导出\n"
                  "## 决策记录\n- 所有分页导出 — 用户采纳 AI 建议\n")
        self.file(PRD + B + "/TECH.md", "# 技术决策\n按订单号游标遍历，避免重复\n")
        self.file("src/export.py", "def export(items):\n    return items[:2]\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial", "-m", "Requirement: " + A)
        self.file("src/export.py", "def export(items):\n    return list(items)\n")
        self.git("add", ".")
        self.git("commit", "-qm", "修复跨页丢单", "-m", "根因是把预览页上限当成导出上限\n\n"
                 f"Requirement: {A}\nRequirement: {B}，missing")
        self.head = self.git("rev-parse", "HEAD")

    def test_legacy_feature_to_code_and_negative_decisions(self):
        result = self.bb("recall", "发货导出")
        self.assertEqual(result["documents"][0]["topic"], B)
        self.assertIn("src/export.py", result["commits"][0]["files"])
        self.assertIn("游标遍历", json.dumps(result, ensure_ascii=False))
        self.assertIn("避免泄露", json.dumps(self.bb("recall", "电话"), ensure_ascii=False))
        self.assertEqual(self.bb("recall", "根本不存在")["documents"], [])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_keyword_in_commit_can_also_recover_its_prds(self):
        result = self.bb("recall", "预览页上限")
        self.assertEqual({doc["topic"] for doc in result["documents"]}, {A, B})
        self.assertEqual(result["unresolved"], ["missing"])

    def test_evidence_includes_each_decision_maker_and_cause(self):
        text = ("features: [退款审核]\n## 决策记录\n### 用户决策\n"
                + "- 用户决定\n" * 10 + "### Agent 决策\n- 自主选择\n## 缺陷复盘\n- 原因是字段读错\n")
        self.file(PRD + "new/OVERVIEW.md", text)
        doc = self.bb("recall", "退款审核")["documents"][0]
        for expected in ("用户决定", "自主选择", "字段读错"):
            self.assertIn(expected, json.dumps(doc["evidence"], ensure_ascii=False))

    def test_code_to_multiple_prds_and_actual_bug_cause(self):
        for options in ([], ["--lines", "2,2"], ["--function", "export"]):
            with self.subTest(options=options):
                result = self.bb("recall", "--file", "src/export.py", *options)
                self.assertEqual(result["commits"][0]["commit"], self.head)
                self.assertIn("预览页上限", result["commits"][0]["message"])
                self.assertEqual({doc["topic"] for doc in result["documents"]}, {A, B})
                self.assertEqual(result["unresolved"], ["missing"])
                self.assertIn("便于核账", json.dumps(result, ensure_ascii=False))
                self.assertFalse(result["warnings"])
        self.assertTrue(self.bb("recall", "--file", "src/export.py", "--function", "missing")["warnings"])
        self.bb("recall", "--file", "../secret", code=2)
        self.bb("recall", "--lines", "1,3", code=2)
        self.bb("recall", "--file", "src/export.py", "--lines", "2,1", code=2)
        self.bb("recall", "--limit", "0", "订单", code=2)
        self.bb("recall", code=2)

    def test_an_unmerged_worktree_is_a_separate_source(self):
        task = "2026-12-22.export-all"
        tree = Path(self.bb("worktree", task)["root"])
        self.approve_documents(task, tree)
        self.bb("start", task, "--goal", "新增批量发票", "--step", "one", cwd=tree)
        self.bb("decide", task, "user", "批量发票只显示尾号", "--why", "保护买家隐私",
                "--source", "用户指定", cwd=tree)
        self.bb("mark", task, "one", "red", "待回归", cwd=tree)
        self.bb("mark", task, "one", "green", "已复测", "--file", "src/export.py", cwd=tree)
        for args in (["批量发票"], ["--file", "src/export.py"]):
            output = self.bb("recall", *args)
            draft, = [d for d in output["documents"] if d["topic"] == task]
            self.assertEqual(draft["scope"], "other_worktree")
            self.assertIn(str(tree), draft["path"])
            self.assertIn("保护买家隐私", json.dumps(draft, ensure_ascii=False))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_no_marker_commit_retains_reason_without_fabricating_an_association(self):
        self.file("legacy.txt", "ok")
        self.git("add", ".")
        self.git("commit", "-qm", "旧模块", "-m", "修订原因：配置为空时崩溃\nRequirement: none")
        data = self.bb("recall", "--file", "legacy.txt")
        self.assertIn("配置为空", data["commits"][0]["message"])
        self.assertEqual(data["documents"], [])
        self.assertEqual(data["unresolved"], [])

    def test_separate_docs_and_code_without_writing_indexes(self):
        parent = self.root / "多仓"
        docs = parent / "docs/prd" / A
        docs.mkdir(parents=True)
        (docs / "OVERVIEW.md").write_text("features: [订单列表]\n## 决策记录\n- 客户要求\n")
        (parent / ".bb-spec.yaml").write_text("base_dir: ./\n")
        self.git("clone", "-q", str(self.project), "api", cwd=parent)
        result = self.bb("recall", "--file", "api/src/export.py", cwd=parent)
        self.assertEqual(result["documents"][0]["path"], str(docs / "OVERVIEW.md"))
        self.assertEqual(result["commits"][0]["commit"], self.head)
        self.assertFalse((parent / ".cache").exists())
