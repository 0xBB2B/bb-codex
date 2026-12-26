import json
import subprocess
import sys
from pathlib import Path

from support import BB, ProjectTest

TOPIC = "2026-12-22.order-export"


class ProgressTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.progress = self.project / ".bb-spec/docs/plan" / TOPIC / "PROGRESS.md"

    def start(self, *steps):
        self.approve_documents(TOPIC)
        return self.bb("start", TOPIC, "--goal", "导出表格 | 只读", *(
            arg for step in steps for arg in ("--step", step)))

    def mark(self, event, note="已核实证据", step="01-api", **kwargs):
        return self.bb("mark", TOPIC, step, event, note, **kwargs)

    def finish(self, **kwargs):
        return self.bb("finish", TOPIC, "--tests", "make test 通过 32 项",
                       "--docs", "README 与实际一致", "--acceptance", "文件内容与筛选条件逐项一致",
                       **kwargs)

    def record_decisions(self):
        self.bb("decide", TOPIC, "user", "导出只读表格", "--why", "避免误改", "--source", "明确要求")
        self.bb("decide", TOPIC, "agent", "复用现有筛选", "--why", "保持顺序一致", "--source", "查询测试")

    def status(self):
        return self.bb("status", TOPIC)["tasks"][0]

    def test_interrupt_steer_resume_and_finish(self):
        self.start("01-api", "02-ui")
        self.record_decisions()
        self.mark("red", "test_empty 预期为空列表，实际为 null")
        self.mark("note", "补充验收，缺省排序按日期")
        self.mark("add", "用户新增导出说明", "03-doc")
        task = self.status()
        self.assertEqual(task["goal"], "导出表格 | 只读")
        self.assertEqual(task["steps"]["01-api"]["phase"], "red")
        self.assertEqual(task["steps"]["01-api"]["last"], "补充验收，缺省排序按日期")
        self.mark("green", "make test-api 通过")
        self.mark("review", "核对排序、空数据、异常，符合")
        self.assertEqual(self.status()["next"], "02-ui")
        self.finish(code=2)
        self.mark("baseline", "纯文案修改，先确认旧标题", "02-ui")
        self.mark("green", "构建通过", "02-ui")
        self.mark("review", "核对文案", "02-ui")
        self.mark("baseline", "纯文档核对", "03-doc")
        self.mark("green", "链接有效", "03-doc")
        self.mark("review", "逐项对照代码", "03-doc")
        self.assertEqual(self.status()["next"], "finish")
        self.finish()
        self.assertEqual(self.bb("status")["tasks"], [])
        self.assertEqual(self.status()["state"], "done")
        self.assertIn("make test 通过 32 项", self.progress.read_text())
        self.assertEqual(self.bb("status", "--all")["tasks"][0]["state"], "done")
        self.mark("green", code=2)
        self.mark("reopen", "反馈排序错误")
        self.assertEqual(self.status()["next"], "01-api")
        self.finish(code=2)

    def test_state_constraints_do_not_overwrite_work(self):
        self.start("01-api")
        before = self.progress.read_bytes()
        self.mark("green", code=2)
        self.mark("review", code=2)
        self.mark("resume", code=2)
        self.mark("red", " ", code=2)
        self.mark("add", code=2)
        self.mark("red", step="missing", code=2)
        self.finish(code=2)
        self.bb("start", TOPIC, "--goal", "另一件事", "--step", "a", code=2)
        self.assertEqual(self.progress.read_bytes(), before)
        self.mark("red", "预期 3\n实际 1")
        self.assertEqual(self.status()["steps"]["01-api"]["last"], "预期 3 实际 1")
        self.mark("green")
        self.mark("reopen", "复核发现同根因")
        self.mark("review", code=2)

    def test_repeated_failures_and_independent_work(self):
        self.start("01-api", "02-web")
        self.mark("red")
        for attempt in range(3):
            self.mark("fail", f"第 {attempt + 1} 次失败")
        task = self.status()
        self.assertTrue(task["steps"]["01-api"]["blocked"])
        self.assertEqual(task["steps"]["01-api"]["failures"], 3)
        self.assertEqual(task["next"], "02-web")
        self.mark("green", code=2)
        self.mark("fail", code=2)
        self.mark("blocked", "等待测试资源", step="02-web")
        self.assertEqual(self.status()["state"], "blocked")
        self.mark("resume", "已核实是时区配置，改用固定时钟")
        self.assertEqual(self.status()["steps"]["01-api"]["phase"], "red")
        self.mark("green")
        self.mark("review")
        self.finish(code=2)

    def test_existing_prd_and_legacy_plan_are_preserved(self):
        plan = self.file(".bb-spec/docs/plan/" + TOPIC + "/PROGRESS.md",
                         "# 执行进度\n| 序号 | Plan | 状态 | 完成时间 |\n"
                         "|---|---|---|---|\n| 01 | import | pending | — |\n")
        before = plan.read_bytes()
        self.assertEqual(self.status()["state"], "legacy")
        self.mark("green", code=2)
        self.assertEqual(plan.read_bytes(), before)
        self.file(".bb-spec/docs/plan/done/PROGRESS.md", "| 01 | foo | done | 2026-11-01 |\n")
        self.assertEqual(len(self.bb("status")["tasks"]), 1)

    def test_final_acceptance_blocked_after_step_review(self):
        self.start("01-api")
        self.record_decisions()
        self.mark("red")
        self.mark("green")
        self.mark("review")
        self.mark("blocked", "接口已复核，等待隔离环境恢复后整体验收")
        task = self.status()
        self.assertEqual(task["state"], "blocked")
        self.assertIsNone(task["next"])
        self.assertEqual(task["steps"]["01-api"]["phase"], "review")
        self.finish(code=2)
        self.mark("resume", "环境已恢复，整体验收通过")
        self.assertEqual(self.status()["next"], "finish")
        self.finish()
        self.assertEqual(self.status()["state"], "done")

    def test_other_branch_cannot_accidentally_advance_topic(self):
        self.git("init", "-q", "-b", "feat/a")
        self.bb("start", TOPIC, "--goal", "尚无首次提交", "--step", "one", code=2)
        self.git("commit", "--allow-empty", "-qm", "initial")
        self.project = Path(self.bb("worktree", TOPIC)["root"])
        self.start("01-api")
        self.git("switch", "-qc", "feat/b")
        self.assertEqual(self.status()["state"], "other-branch")
        self.mark("red", code=2)
        self.finish(code=2)

    def test_reject_malformed_and_unsafe(self):
        for name in ["../x", ".", "a/b", "--", "#bad"]:
            self.bb("start", name, "--goal", "goal", "--step", "one", code=2)
        self.bb("start", TOPIC, "--goal", "goal", "--step", "one", "--step", "one", code=2)
        self.assertFalse(self.progress.exists())
        self.start("01-api")
        self.progress.write_text(self.progress.read_text() + "未经解析的行\n")
        before = self.progress.read_bytes()
        self.mark("red", code=2)
        self.assertEqual(self.progress.read_bytes(), before)

    def test_parallel_notes_not_lost(self):
        self.start("01-api")
        children = [subprocess.Popen([sys.executable, "-B", str(BB), "mark", TOPIC, "01-api",
                                      "note", f"并发{i}"], cwd=self.project, env=self.env,
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    for i in range(6)]
        for proc in children:
            out, err = proc.communicate(timeout=12)
            self.assertEqual(proc.returncode, 0, err)
            json.loads(out)
        for i in range(len(children)):
            self.assertEqual(self.progress.read_text().count(f"并发{i}"), 1)
        self.assertEqual(list(self.progress.parent.iterdir()), [self.progress])

    def test_stale_evidence_needs_revalidation_after_resume(self):
        path = self.file("src/带  空格.go", "original\n")
        check = self.file("test.go", "test\n")
        self.start("01-api")
        self.record_decisions()
        self.mark("red")
        self.bb("mark", TOPIC, "01-api", "green", "单测通过",
                "--file", "src/带  空格.go", "--file", "test.go")
        self.mark("note", "稍后复核")
        path.write_text("another edit\n")
        self.assertEqual(self.status()["steps"]["01-api"]["changed"], ["src/带  空格.go"])
        self.mark("review", code=2)
        path.write_text("original\n")
        self.mark("review")
        self.assertEqual(self.status()["next"], "finish")
        check.unlink()
        result = self.status()
        self.assertEqual(result["state"], "stale")
        self.assertEqual(result["next"], "01-api")
        self.finish(code=2)
        self.mark("reopen", "复核测试文件变化")
        self.mark("baseline", "确认实际行为")
        self.bb("mark", TOPIC, "01-api", "green", "重跑通过", "--file", "src/带  空格.go")
        self.mark("review")
        self.finish()
        self.assertEqual(self.status()["state"], "done")

    def test_snapshot_rejects_unsafe_paths(self):
        self.start("01-api")
        self.mark("red")
        (self.project / "outside").symlink_to(self.root / "secret")
        (self.root / "secret").write_text("private")
        before = self.progress.read_bytes()
        for path in ["../secret", "missing", "outside", ".git/config", "."]:
            self.bb("mark", TOPIC, "01-api", "green", "单测通过", "--file", path, code=2)
        self.assertEqual(self.progress.read_bytes(), before)
