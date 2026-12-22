import json
import subprocess
import sys
from pathlib import Path

from support import BB, ProjectTest

TOPIC = "2026-12-22.订单导出"
DOC = ".bb-spec/docs/prd/" + TOPIC + "/"


class DecisionTest(ProjectTest):
    def start(self, *args):
        return self.bb("start", TOPIC, "--goal", "跨页导出", "--step", "one", *args)

    def record(self, owner, *args, **kwargs):
        return self.bb("decide", TOPIC, owner, *args, "--source", "对话选择或测试文件",
                       "--why", "分页丢失 | 3 > 2\n避免漏单", **kwargs)

    def finish(self, **kwargs):
        return self.bb("finish", TOPIC, "--tests", "test_export 通过", "--docs", "已核对",
                       "--acceptance", "三条顺序一致", **kwargs)

    def review(self):
        for event in ("red", "green", "review"):
            self.bb("mark", TOPIC, "one", event, "test_export")

    def status(self):
        return self.bb("status", TOPIC)["tasks"][0]["decisions"]

    def test_reason_actor_and_tech_survive_resume_without_rewriting_prd(self):
        header = "# 导出\n\n## 决策记录\n- 旧记录保留\n\n## 验收\n原文\n"
        path = self.file(DOC + "OVERVIEW.md", header)
        tech = self.file(DOC + "TECH.md", "# 旧的技术约束\n")
        self.record("user", "导出所有分页", "--against", "只导出当前页会漏单")
        self.start()
        self.record("agent", "按编号去重", "--tech", "用已存在的集合，保持输入顺序")
        first = path.read_bytes(), tech.read_bytes()
        self.record("user", "导出所有分页", "--against", "只导出当前页会漏单")
        self.record("agent", "按编号去重", "--tech", "用已存在的集合，保持输入顺序")
        self.assertEqual(first, (path.read_bytes(), tech.read_bytes()))
        content = path.read_text()
        self.assertEqual(content.count("## 决策记录"), 1)
        self.assertLess(content.index("### 用户决策"), content.index("导出所有分页"))
        self.assertLess(content.index("导出所有分页"), content.index("### Agent 决策"))
        self.assertLess(content.index("### Agent 决策"), content.index("按编号去重"))
        for text in ["旧记录保留", "只导出当前页会漏单", "避免漏单", "## 验收\n原文", "TECH.md"]:
            self.assertIn(text, content)
        self.assertNotIn("用已存在的集合", content)
        self.assertIn("保持输入顺序", tech.read_text())
        self.assertTrue(tech.read_text().startswith("# 旧的技术约束"))
        self.assertEqual(self.status()["missing"], [])
        self.review()
        tech.unlink()
        self.assertIn("TECH.md", self.finish(code=2))
        tech.write_bytes(first[1])
        self.assertEqual(self.finish()["state"], "done")
        self.record("agent", "更改已完成需求", code=2)

    def test_finish_reads_actual_records_not_notes_or_unanswered_questions(self):
        self.start()
        self.bb("mark", TOPIC, "one", "note", "用户和 Agent 都决定了")
        self.review()
        self.assertEqual(self.status()["missing"], ["user", "agent"])
        self.assertIn("decide", self.finish(code=2))
        self.bb("decide", TOPIC, "user", "未答复", "--why", " ", "--source", "选项", code=2)
        self.record("agent", "沿用序列化工具")
        self.assertEqual(self.status()["missing"], ["user"])
        self.finish(code=2)
        self.record("user", "--none")
        overview = self.project / DOC / "OVERVIEW.md"
        text = overview.read_text()
        self.assertIn("无新增决策", text)
        overview.write_text("# 已删除正文\n### 用户决策\n### Agent 决策\n")
        self.finish(code=2)
        overview.write_text(text)
        self.finish()

    def test_bug_requires_diagnosis_and_keeps_regression_context(self):
        self.start("--fix")
        self.record("user", "按原筛选条件导出")
        self.assertEqual(self.record("agent", "复用订单查询")["missing"], ["diagnose"])
        self.review()
        self.assertIn("diagnose", self.finish(code=2))
        args = ("diagnose", TOPIC, "--symptom", "第三条订单丢失", "--cause", "分页上限写死为 2",
                "--fix", "遍历至末页", "--proof", "test_export 从 2 条变为 3 条",
                "--file", "src/orders.py", "--origin", "2026-10-01.export 的限制")
        self.bb(*args)
        self.bb(*args)
        path = self.project / DOC / "OVERVIEW.md"
        text = path.read_text()
        for item in args[3::2]:
            self.assertEqual(text.count(item), 1)
        self.assertEqual(self.status()["diagnoses"], 1)
        self.assertEqual(self.finish()["state"], "done")

    def test_markdown_examples_do_not_count_or_receive_real_decisions(self):
        self.start()
        self.record("user", "示例选择")
        self.record("agent", "示例判断")
        path = self.project / DOC / "OVERVIEW.md"
        example = "# 需求\n\n## 示例\n\n~~~markdown\n" + path.read_text() + "\n~~~\n"
        path.write_text(example)
        self.review()
        self.assertEqual(self.status()["missing"], ["user", "agent"])
        self.finish(code=2)
        self.record("agent", "真实判断")
        self.record("user", "真实选择")
        self.assertTrue(path.read_text().startswith(example))
        self.assertEqual(self.status()["user"], 1)
        self.assertEqual(self.status()["agent"], 1)
        self.finish()

    def test_read_only_history_wrong_checkout_and_unsafe_paths(self):
        original = self.file(DOC + "OVERVIEW.md", "# 合并的需求\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", ".")
        self.git("commit", "-qm", "基线")
        self.record("user", "误改", code=2)
        tree = Path(self.bb("worktree", TOPIC)["root"])
        self.assertIn("基线", self.record("agent", "误改", cwd=tree, code=2))
        self.assertEqual(original.read_text(), "# 合并的需求\n")
        self.assertEqual((tree / DOC / "OVERVIEW.md").read_text(), original.read_text())
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.bb("decide", "../x", "agent", "误改", "--source", "x", "--why", "y", cwd=tree, code=2)

    def test_project_layout_symlinks_and_parallel_writers(self):
        self.file(".bb-spec.yaml", "base_dir: plans")
        self.start()
        path = self.project / "plans/docs/prd" / TOPIC
        path.mkdir(parents=True)
        target = self.root / "outside"
        target.write_text("private")
        (path / "TECH.md").symlink_to(target)
        self.record("agent", "误写", "--tech", "技术细节", code=2)
        (path / "TECH.md").unlink()
        self.assertEqual(target.read_text(), "private")
        children = [subprocess.Popen([sys.executable, "-B", str(BB), "decide", TOPIC, "agent",
                                      f"决定{i}", "--source", "测试", "--why", "复用现有能力"],
                                     cwd=self.project, env=self.env, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(6)]
        for child in children:
            out, err = child.communicate(timeout=15)
            self.assertEqual(child.returncode, 0, err)
            json.loads(out)
        self.assertEqual(self.status()["agent"], len(children))
        self.assertFalse((self.project / ".bb-spec").exists())
