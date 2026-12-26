import json
import subprocess
import sys
from pathlib import Path

from support import BB, ProjectTest

TOPIC = "2026-12-22.订单导出"
DOC = ".bb-spec/docs/prd/" + TOPIC + "/"


class DecisionTest(ProjectTest):
    def start(self, *args, base=".bb-spec"):
        self.approve_documents(TOPIC, base=base)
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

    def ask(self, key, stage="contract", *args, **kwargs):
        return self.bb("ask", TOPIC, key, "--stage", stage, "--question", "导出字段包含手机号吗？",
                       "--options", "脱敏 | 完整显示会暴露隐私", *args, **kwargs)

    def test_unanswered_decisions_survive_resume_and_block_finish(self):
        self.start()
        self.record("agent", "复用查询")
        self.record("user", "保留排序")
        self.ask("mobile")
        self.assertFalse(self.ask("mobile")["changed"])
        self.review()
        self.record("user", "--none")
        self.assertEqual(self.status()["pending"]["mobile"]["stage"], "contract")
        self.assertIn("手机号", self.status()["pending"]["mobile"]["question"])
        self.assertIn("mobile", self.finish(code=2))
        self.record("user", "--none", "--resolves", "mobile", code=2)
        self.record("agent", "全部", "--resolves", "mobile", "--tech", "原文", code=2)
        self.record("user", "脱敏", "--resolves", "unknown", code=2)
        self.record("user", "脱敏", "--resolves", "mobile", code=2)
        self.record("user", "脱敏", "--resolves", "mobile", "--tech", "phone 只留末四位")
        self.assertFalse(self.status()["pending"])
        self.assertIn("phone 只留末四位", (self.project / DOC / "TECH.md").read_text())
        self.record("user", "全部", "--resolves", "mobile", "--tech", "原文", code=2)
        self.assertEqual(self.finish()["state"], "done")
        self.ask("late", code=2)

    def test_an_open_question_in_the_prd_is_not_covered_by_unrelated_approvals(self):
        self.start()
        self.record("user", "保留排序")
        self.record("agent", "复用查询")
        self.review()
        overview = self.project / DOC / "OVERVIEW.md"
        text = overview.read_text()
        boundary = text.index("\n\n", text.index("| 日期 (UTC)", text.index("## 确认事项")))
        overview.write_text(text[:boundary] + "\n| 2026-12-23 | fields | contract | 手机号？ | 隐藏或脱敏 | — |"
                            + text[boundary:])
        self.assertIn("fields", self.finish(code=2))

    def test_new_choices_keep_the_previous_decision_and_reopen_only_the_question(self):
        self.ask("privacy", "requirement")
        self.record("user", "脱敏", "--resolves", "privacy")
        self.start()
        self.record("agent", "导出复用权限")
        self.ask("privacy-v2", "requirement", "--supersedes", "privacy")
        self.ask("privacy", "technology", code=2)
        self.ask("invalid", "requirement", "--supersedes", "missing", code=2)
        self.ask("other", "requirement", "--supersedes", "privacy", code=2)
        self.assertEqual(list(self.status()["pending"]), ["privacy-v2"])
        hit = self.bb("recall", "手机号")["documents"][0]
        self.assertIn("privacy-v2", hit["pending"])
        self.record("user", "不导出手机号", "--resolves", "privacy-v2", "--against", "授权范围缩小")
        visible = (self.project / DOC / "OVERVIEW.md").read_text()
        for term in ["脱敏", "不导出手机号", "privacy-v2", "授权范围缩小"]:
            self.assertIn(term, visible)
        self.assertFalse(self.status()["pending"])

    def test_technology_and_algorithm_require_a_linked_rationale(self):
        self.start()
        for stage in ["technology", "algorithm"]:
            self.ask(stage, stage)
            self.record("user", "采纳建议", "--resolves", stage, code=2)
            self.record("user", "沿用", "--resolves", stage, "--tech", "选定依据")
        self.ask("page", "interaction")
        self.assertEqual(list(self.status()["pending"]), ["page"])
        self.record("user", "隐藏", "--resolves", "page")
        self.assertFalse(self.status()["pending"])

    def test_lookup_by_old_question_returns_current_answer_in_a_long_prd(self):
        self.start()
        self.ask("privacy", "requirement")
        self.record("user", "保留末四位", "--resolves", "privacy")
        self.bb("ask", TOPIC, "privacy-v2", "--stage", "requirement", "--question", "范围缩小怎么办",
                "--options", "移除或仅限本人", "--supersedes", "privacy")
        for i in range(12):
            self.record("user", f"排序规则 {i}")
            if i == 7:
                self.record("user", "只供本人查看", "--resolves", "privacy-v2",
                            "--against", "其他角色无权访问")
        hit = self.bb("recall", "手机号")["documents"][0]
        self.assertIn("只供本人查看", json.dumps(hit["evidence"], ensure_ascii=False))
        self.assertIn("其他角色无权访问", json.dumps(hit["evidence"], ensure_ascii=False))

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
        self.assertEqual(self.status()["documents"]["requirements"]["status"], "pending")
        self.approve_documents(TOPIC)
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
        self.start(base="plans")
        path = self.project / "plans/docs/prd" / TOPIC
        tech = (path / "TECH.md").read_bytes()
        (path / "TECH.md").unlink()
        target = self.root / "outside"
        target.write_text("private")
        (path / "TECH.md").symlink_to(target)
        self.record("agent", "误写", "--tech", "技术细节", code=2)
        (path / "TECH.md").unlink()
        (path / "TECH.md").write_bytes(tech)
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
