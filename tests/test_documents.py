import re
import shlex
import shutil

from support import SKILL, ProjectTest


class DocumentReviewTest(ProjectTest):
    topic = "export"

    def setUp(self):
        super().setUp()
        self.docs = self.project / ".bb-spec/docs/prd" / self.topic
        self.overview = self.docs / "OVERVIEW.md"
        self.stack = self.docs / "TECH.md"
        self.progress = self.project / ".bb-spec/docs/plan" / self.topic / "PROGRESS.md"

    def draft(self):
        self.file(self.overview, "# 需求\n\nR1 用户可以导出自己的订单。\n")
        self.file(self.stack, "# 技术栈\n\nT1 采用标准库 csv。\n")

    def status(self):
        return self.bb("status", self.topic)["tasks"][0]

    def start(self, **kwargs):
        return self.bb("start", self.topic, "--goal", "导出订单", "--step", "csv", **kwargs)

    def ask(self, stage, key, *args, **kwargs):
        return self.bb("ask", self.topic, key, "--stage", stage, "--question", "是否通过本版？",
                       "--options", "通过、修改或暂缓", *args, **kwargs)

    def reply(self, key, verdict="approve", **kwargs):
        return self.bb("decide", self.topic, "user", {"approve": "通过", "revise": "修改",
                       "defer": "暂缓"}[verdict], "--resolves", key, "--verdict", verdict,
                       "--why", "用户审阅文件后选择", "--source", "用户选项", **kwargs)

    def test_status_before_start_tracks_two_current_versions(self):
        self.draft()
        before = self.status()
        self.assertEqual(before["state"], "awaiting_review")
        self.assertIn(self.topic, [t["topic"] for t in self.bb("status")["tasks"]])
        docs = before["decisions"]["documents"]
        self.assertFalse(docs["ready"])
        for name, path in (("requirements", self.overview), ("stack", self.stack)):
            self.assertEqual(docs[name]["path"], str(path))
            self.assertEqual(docs[name]["status"], "pending")
            self.assertRegex(docs[name]["revision"], r"^[a-f0-9]{64}$")
            self.assertIsNone(docs[name]["key"])
        self.ask("prd-review", "r1")
        self.ask("tech-review", "t1")
        self.assertEqual(self.reply("r1")["documents"]["requirements"]["status"], "approved")
        self.assertTrue(self.reply("t1")["documents"]["ready"])
        self.assertEqual(self.status()["state"], "ready_to_start")
        self.assertFalse(self.progress.exists())
        self.assertEqual(self.start()["state"], "active")

    def test_start_requires_both_even_with_a_clear_goal(self):
        self.assertIn("OVERVIEW.md", self.start(code=2))
        self.assertFalse(self.progress.parent.exists())
        self.draft()
        self.ask("prd-review", "r1")
        self.ask("tech-review", "t1")
        self.reply("r1")
        self.assertIn("TECH.md", self.start(code=2))
        self.assertFalse(self.progress.exists())

    def test_title_metadata_or_decision_only_is_missing(self):
        docs = self.status()["decisions"]["documents"]
        self.assertEqual(docs["requirements"]["status"], "missing")
        self.assertIsNone(docs["stack"]["revision"])
        self.assertIn("TECH.md", self.ask("tech-review", "t1", code=2))
        self.assertFalse(self.overview.exists())
        self.bb("decide", self.topic, "user", "直接做", "--why", "需求明确",
                "--source", "用户指示", "--tech", "只是一条决定")
        self.ask("prd-review", "r1", code=2)
        self.assertIn("OVERVIEW.md", self.start(code=2))
        self.draft()
        self.stack.write_text("---\nname: test\n---\n\n# 技术栈\n第 1 版 · [需求文档](OVERVIEW.md)\n")
        self.assertIn("TECH.md", self.ask("prd-review", "r1", code=2))
        self.assertIn("TECH.md", self.start(code=2))

    def test_only_explicit_user_replies_to_current_questions_are_valid(self):
        self.draft()
        self.ask("prd-review", "r1")
        self.ask("interaction", "ordinary")
        before = self.overview.read_bytes()
        for owner, args in [
            ("user", ("同意", "--resolves", "r1")),
            ("agent", ("通过", "--resolves", "r1", "--verdict", "approve")),
            ("user", ("--none", "--resolves", "r1", "--verdict", "approve")),
            ("user", ("同意", "--verdict", "approve")),
            ("user", ("通过", "--resolves", "ordinary", "--verdict", "approve")),
            ("user", ("通过", "--resolves", "unknown", "--verdict", "approve")),
        ]:
            self.bb("decide", self.topic, owner, *args, "--why", "用户指定", "--source", "选项", code=2)
        self.assertEqual(before, self.overview.read_bytes())
        self.reply("r1")
        self.reply("r1", code=2)
        self.ask("prd-review", "duplicate", code=2)
        self.ask("tech-review", "t1", "--supersedes", "r1", code=2)
        self.assertIn("TECH.md", self.start(code=2))

    def test_revise_and_defer_together_only_resume_when_both_reapproved(self):
        self.draft()
        self.ask("prd-review", "r1")
        self.ask("tech-review", "t1")
        self.reply("t1", "revise")
        result = self.reply("r1", "defer")
        self.assertEqual(result["pending"], {})
        self.assertEqual(result["documents"]["requirements"]["status"], "defer")
        self.assertEqual(result["documents"]["stack"]["status"], "revise")
        self.start(code=2)
        self.stack.write_text("T1 采用数据库自带的导出功能。")
        self.ask("tech-review", "t2", "--supersedes", "t1")
        self.reply("t2")
        self.start(code=2)
        self.ask("prd-review", "r2", "--supersedes", "r1")
        self.assertTrue(self.reply("r2")["documents"]["ready"])
        self.ask("prd-review", "r3", "--supersedes", "r2")
        self.start(code=2)
        self.reply("r3", "revise")
        self.start(code=2)
        self.assertEqual(self.status()["decisions"]["documents"]["stack"]["key"], "t2")
        self.assertIn("〔答复 t1〕", self.overview.read_text())

    def test_answer_after_direct_edit_and_approval_in_a_different_topic(self):
        self.draft()
        self.ask("prd-review", "r1")
        self.ask("tech-review", "t1")
        self.stack.write_text("T1 改用 XLSX。")
        self.assertIn("TECH.md", self.reply("t1", code=2))
        self.assertEqual(self.reply("r1")["documents"]["requirements"]["status"], "approved")
        self.ask("tech-review", "t2", "--supersedes", "t1")
        self.assertTrue(self.reply("t2")["documents"]["ready"])
        shutil.copytree(self.docs, self.docs.parent / "copy")
        other = self.bb("status", "copy")["tasks"][0]["decisions"]["documents"]
        for name in ("requirements", "stack"):
            self.assertEqual(other[name]["status"], "stale")
        self.bb("start", "copy", "--goal", "导出", "--step", "one", code=2)

    def test_progress_halts_on_edit_and_resumes_only_after_updated_doc_is_approved(self):
        self.approve_documents(self.topic)
        self.start()
        self.bb("mark", self.topic, "csv", "red", "结果为空")
        with self.stack.open("a") as out:
            out.write("\nT2 改为边读边写。\n")
        task = self.status()
        self.assertIsNone(task["next"])
        self.assertEqual(task["state"], "awaiting_review")
        docs = task["decisions"]["documents"]
        self.assertEqual(docs["requirements"]["status"], "approved")
        self.assertEqual(docs["stack"]["status"], "stale")
        hit = self.bb("recall", "边读边写")["documents"][0]
        self.assertFalse(hit["documents"]["ready"])
        for event in ("green", "review", "add"):
            self.assertIn("TECH.md", self.bb("mark", self.topic, "csv", event, "待确认", code=2))
        self.bb("mark", self.topic, "csv", "blocked", "等用户审核")
        self.bb("mark", self.topic, "csv", "note", "已说明影响")
        self.bb("mark", self.topic, "csv", "resume", "尚未答复", code=2)
        self.ask("tech-review", "t2", "--supersedes", "t1")
        self.reply("t2")
        self.bb("mark", self.topic, "csv", "resume", "已确认")
        self.bb("mark", self.topic, "csv", "green", "顺序正确")
        self.bb("mark", self.topic, "csv", "review", "核对导出")
        with self.overview.open("a") as out:
            out.write("\nR2 增加导出上限。\n")
        reason = self.bb("finish", self.topic, "--tests", "通过", "--docs", "齐全",
                         "--acceptance", "达标", code=2)
        self.assertIn("OVERVIEW.md", reason)

    def test_keeps_examples_and_real_stack_changes_but_not_generated_records(self):
        self.draft()
        with self.overview.open("a") as out:
            out.write("\n~~~markdown\n## 确认事项\n| 订单 | 示例 |\n~~~\n")
        self.approve_documents(self.topic)
        before = self.status()["decisions"]["documents"]
        self.bb("decide", self.topic, "agent", "沿用查询", "--why", "保留筛选", "--source",
                "接口测试", "--tech", "按订单号 | 顺序遍历")
        self.bb("diagnose", self.topic, "--symptom", "少一行", "--cause", "起点错误", "--fix", "修正",
                "--proof", "测试", "--file", "src/app.py", "--origin", "历史")
        self.assertEqual(before, self.status()["decisions"]["documents"])
        self.overview.write_text(self.overview.read_text().replace("| 订单 | 示例 |", "| 金额 | 示例 |"))
        self.stack.write_text(self.stack.read_text().replace("顺序遍历", "倒序遍历"))
        docs = self.status()["decisions"]["documents"]
        self.assertEqual(docs["requirements"]["status"], "stale")
        self.assertEqual(docs["stack"]["status"], "stale")

    def test_existing_progress_needs_evidence_and_keeps_older_steps(self):
        self.approve_documents(self.topic)
        self.start()
        self.bb("mark", self.topic, "csv", "baseline", "已核对")
        saved = self.progress.read_bytes()
        self.draft()
        self.assertEqual(self.status()["state"], "awaiting_review")
        self.bb("mark", self.topic, "csv", "green", "不得自动视为同意", code=2)
        self.assertEqual(self.progress.read_bytes(), saved)
        self.approve_documents(self.topic)
        self.assertEqual(self.status()["steps"]["csv"]["phase"], "baseline")
        self.assertEqual(self.status()["next"], "csv")

    def test_documentation_examples_run_in_order_with_the_actual_templates(self):
        folder = SKILL / "references"
        templates = (folder / "templates.md").read_text()
        self.topic = "2026-12-22.export"
        draft = self.docs.parent / self.topic
        for filename in ("OVERVIEW.md", "TECH.md"):
            marker = "## " + filename + "\n\n```markdown\n"
            body = templates.split(marker, 1)[1].split("\n```", 1)[0]
            self.file(draft / filename, body + "\n")
            link, = re.findall(r"\]\(([A-Z]+\.md)\)", body)
            self.assertNotEqual(link, filename)
            self.assertIn(link, ("OVERVIEW.md", "TECH.md"))
        guide = (folder / "document-review.md").read_text()
        commands = re.findall(r"(?m)^bb (.+)$", guide)
        self.assertEqual([s.split()[0] for s in commands], ["ask", "ask", "status", "decide", "decide", "status"])
        for index, command in enumerate(commands):
            result = self.bb(*shlex.split(command))
            if command.startswith("status"):
                ready = result["tasks"][0]["decisions"]["documents"]["ready"]
                self.assertEqual(ready, index == len(commands) - 1)
        self.assertTrue(ready)
        self.assertEqual(self.start()["state"], "active")

    def test_legacy_pending_plan_can_record_approvals_without_rewriting_progress(self):
        self.file(self.progress, "# 执行进度\n| 01 | 导出 | pending | — |\n")
        saved = self.progress.read_bytes()
        self.approve_documents(self.topic)
        task = self.status()
        self.assertEqual(task["state"], "legacy")
        self.assertTrue(task["decisions"]["documents"]["ready"])
        self.assertEqual(self.progress.read_bytes(), saved)

    def test_only_links_and_version_labels_are_not_a_stack(self):
        self.draft()
        self.stack.write_text("# 技术栈\n\n**第 1 版**　｜　[查看需求文档](OVERVIEW.md)\n")
        self.assertIn("TECH.md", self.ask("tech-review", "t1", code=2))

    def test_blank_lines_in_an_example_can_change_the_required_format(self):
        self.draft()
        with self.overview.open("a") as out:
            out.write("\n~~~text\n首行\n\n末行\n~~~\n")
        self.approve_documents(self.topic)
        self.overview.write_text(self.overview.read_text().replace("首行\n\n末行", "首行\n\n\n末行"))
        self.assertEqual(self.status()["decisions"]["documents"]["requirements"]["status"], "stale")

    def test_old_readers_recognize_stage_and_new_readers_check_version(self):
        self.draft()
        result = self.ask("prd-review", "r1")
        self.assertEqual(result["pending"]["r1"]["stage"], "prd-review")
        result = self.ask("tech-review", "t1")
        self.assertEqual(result["pending"]["t1"]["stage"], "tech-review")
        self.reply("r1")
        self.reply("t1")
        text = self.overview.read_text()
        for stage in ("prd-review", "tech-review"):
            self.assertIn("| requirement | 〔" + stage + " 版本 ", text)
        revision = result["documents"]["stack"]["revision"]
        self.overview.write_text(text.replace("tech-review 版本 " + revision, "tech-review 版本 " + "0" * 64))
        self.assertIn("版本", self.start(code=2))
        self.assertFalse(self.progress.exists())
