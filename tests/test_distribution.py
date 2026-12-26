import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from support import PLUGIN, ROOT, SKILL, ProjectTest
from unittest import skipUnless

PLUGIN_ID = "bb-spec@0xbb"


class DistributionTest(ProjectTest):
    def test_github_pr_defaults(self):
        settings = SKILL / "assets/github-pr-defaults.json"
        self.assertTrue(settings.is_file(), "技能缺少新建 GitHub 仓库的 PR 默认配置")
        defaults = json.loads(settings.read_text(encoding="utf-8"))
        expected = {
            "allow_merge_commit": False,
            "allow_squash_merge": True,
            "squash_merge_commit_title": "PR_TITLE",
            "squash_merge_commit_message": "PR_BODY",
            "allow_rebase_merge": False,
            "allow_update_branch": False,
            "allow_auto_merge": False,
            "delete_branch_on_merge": True,
        }
        self.assertEqual(defaults, expected)
        for key, value in expected.items():
            self.assertIs(type(defaults[key]), type(value), key)

    def test_manifest_links_and_pack_files(self):
        market = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
        manifest = json.loads((PLUGIN / "plugin.json").read_text())
        entry, = market["plugins"]
        self.assertEqual(entry["name"], manifest["name"])
        self.assertEqual(entry["name"] + "@" + market["name"], PLUGIN_ID)
        self.assertEqual((ROOT / entry["source"]["path"]).resolve(), PLUGIN)
        self.assertEqual((ROOT / "LICENSE").read_bytes(), (PLUGIN / "LICENSE").read_bytes())
        for path in ROOT.rglob("*.md"):
            if ".git" in path.parts or ".bb-spec" in path.parts:
                continue
            text = re.sub(r"(?ms)^(`{3,})[^\n]*\n.*?^\1[ \t]*$", "", path.read_text(encoding="utf-8"))
            for target in re.findall(r"\[[^\]\n]*\]\(([^)\s]+)\)", text):
                if target.startswith(("https://", "http://", "#")):
                    continue
                link = (path.parent / target.split("#")[0]).resolve()
                self.assertTrue(link.exists() and ROOT in link.parents, f"{path} -> {target}")
                if PLUGIN in path.parents:
                    self.assertIn(PLUGIN, link.parents)
        for folder in [SKILL / "packs", ROOT / "examples/packs"]:
            for source in folder.glob("*/pack.json"):
                items = json.loads(source.read_text())["rules"]
                self.assertEqual({r["file"] for r in items}, {p.name for p in source.parent.glob("*.md")})
        for folder in (SKILL, PLUGIN / "hooks"):
            for path in folder.rglob("*"):
                if path.is_file() and path.suffix in {".json", ".md", ".py", ".yaml"}:
                    body = path.read_text()
                    self.assertNotRegex(body, r"CLAUDE_PLUGIN_ROOT|AskUserQuestion|TaskStop|/Users/[^/]+/")
        self.assertGreaterEqual(self.bb("check")["rule_count"], 11)

    @skipUnless(shutil.which("node"), "无 Node.js，跳过 JavaScript 语法检查")
    def test_template_scripts_parse_without_browser(self):
        page = (SKILL / "assets/ui-preview-shell.html").read_text()
        scripts = re.findall(r"(?ms)^<script>\s*(.*?)^</script>", page)
        self.assertEqual(len(scripts), 3)
        for script in scripts:
            self.call("node", "--check", "--input-type=commonjs", data=script)
        self.call("node", "--check", SKILL / "assets/design-showcase.js")


@skipUnless(shutil.which("codex"), "未安装 Codex CLI，跳过本机插件安装测试")
class InstalledTest(ProjectTest):
    def setUp(self):
        super().setUp()
        home = self.root / "home"
        codex = home / ".codex"
        codex.mkdir(parents=True)
        self.env = {"HOME": str(home), "CODEX_HOME": str(codex), "PATH": os.environ["PATH"],
                    "LANG": "en_US.UTF-8", "XDG_CONFIG_HOME": str(home / ".config"),
                    "XDG_CACHE_HOME": str(home / ".cache"), "TMPDIR": str(self.root)}

        self.assertEqual(self.plugin("marketplace", "add", ROOT)["marketplaceName"], "0xbb")
        result = self.plugin("add", PLUGIN_ID)
        self.assertEqual(result["pluginId"], PLUGIN_ID)
        self.codex = codex
        self.installed = Path(result["installedPath"])
        self.assertIn(codex, self.installed.parents)
        self.entry = self.installed / "skills/bb-spec"

    def plugin(self, *args):
        return json.loads(self.call("codex", "plugin", *args, "--json"))

    def installed_bb(self, *args):
        return json.loads(self.call(sys.executable, "-I", "-B", self.entry / "scripts/bb.py", *args))

    def test_updating_keeps_extensions_and_progress(self):
        self.installed_bb("init")
        self.approve_documents("demo", runner=self.installed_bb)
        self.installed_bb("start", "demo", "--goal", "实现行号", "--step", "one")
        personal = self.codex.parent / ".bb-spec/packs/rust"
        project = self.project / ".bb-spec/packs/godot"
        shutil.copytree(ROOT / "examples/packs/rust", personal)
        shutil.copytree(ROOT / "examples/packs/godot", project)
        text = self.file(".bb-spec/packs/godot/engine.md", "团队约束")
        self.assertEqual(Path(self.plugin("add", PLUGIN_ID)["installedPath"]), self.installed)
        output = self.installed_bb("status")
        self.assertEqual(output["packs"]["rust"]["source"], "personal")
        self.assertEqual(output["packs"]["godot"]["source"], "project")
        self.assertEqual(output["tasks"][0]["next"], "one")
        self.assertEqual(text.read_text(), "团队约束")
        self.plugin("remove", PLUGIN_ID)
        self.assertFalse(self.installed.exists())
        self.assertTrue((personal / "pack.json").is_file())
        self.assertEqual(text.read_text(), "团队约束")
        self.assertTrue(Path(output["tasks"][0]["path"]).is_file())

    @skipUnless(shutil.which("sh"), "需要 POSIX shell 执行钩子命令")
    def test_installed_hook_commands_with_spaces(self):
        self.git("init", "-q", "-b", "main")
        self.installed_bb("init")
        self.env["PLUGIN_ROOT"] = str(self.installed)
        commands = json.loads((self.installed / "hooks/hooks.json").read_text())["hooks"]
        for event, tool, line in [("SessionStart", "", ""), ("PreToolUse", "Bash", "git commit"),
                                  ("PreToolUse", "Bash", "git merge --ff-only feature"),
                                  ("PreToolUse", "Bash", "git push origin HEAD:main"),
                                  ("PreToolUse", "Bash", "gh pr merge 1 --admin"),
                                  ("PreToolUse", "apply_patch", "*** Add File: src/app.py"),
                                  ("PostToolUse", "apply_patch", "*** Add File: go.mod")]:
            payload = {"hook_event_name": event, "source": "resume", "cwd": str(self.project),
                       "tool_name": tool, "tool_input": {"command": line}}
            command = commands[event][0]["hooks"][0]["command"]
            self.assertEqual(command, 'python3 -I -B "$PLUGIN_ROOT/hooks/guard.py"')
            body = json.loads(self.call("sh", "-c", command, data=json.dumps(payload)))["hookSpecificOutput"]
            self.assertEqual(body["hookEventName"], event)
            if event == "PreToolUse":
                self.assertEqual(body["permissionDecision"], "deny")
            else:
                self.assertTrue(body["additionalContext"])

    def test_installed_workflow_keeps_local_decisions_searchable_after_reinstall(self):
        self.git("init", "-q", "-b", "main")
        self.installed_bb("init")
        self.file("src/calc.py", "limit = 2\n")
        self.git("add", "AGENTS.md", ".bb-spec.yaml", "src/calc.py")
        self.git("commit", "-qm", "initial")
        topic = "2026-12-22.install-check"
        self.approve_documents(topic, self.installed_bb("worktree", topic)["root"], runner=self.installed_bb)
        response = self.installed_bb("start", topic, "--goal", "导出", "--step", "one", "--fix")
        tree = Path(response["root"])
        self.assertNotEqual(tree, self.project)
        self.assertIn(self.root, tree.parents)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("branch", "--show-current", cwd=tree), "bb-spec/" + topic)
        def command(*args):
            return self.installed_bb("--root", tree, *args)
        command("decide", topic, "user", "跨页导出", "--why", "核对整月账单", "--source", "用户选项")
        command("decide", topic, "agent", "复用现有接口", "--why", "有分页", "--source", "本地测试")
        command("diagnose", topic, "--file", "src/calc.py", "--symptom", "丢单",
                "--cause", "预览上限误用于导出", "--fix", "遍历至末页", "--origin", "初始提交",
                "--proof", "测试记录包含末页")
        self.plugin("add", PLUGIN_ID)
        task = self.installed_bb("status", topic)["tasks"][0]
        self.assertEqual(task["decisions"]["missing"], [])
        self.assertTrue(task["decisions"]["documents"]["ready"])
        result = self.installed_bb("recall", "--file", "src/calc.py")["documents"][0]
        self.assertEqual(result["scope"], "other_worktree")
        self.assertIn("核对整月账单", json.dumps(result, ensure_ascii=False))
        self.assertIn("预览上限", json.dumps(result, ensure_ascii=False))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_optional_roles_in_isolated_configuration(self):
        roles = sorted((self.entry / "assets/roles").glob("*.toml"))
        self.assertGreaterEqual(len(roles), 8)
        for role in roles:
            self.assertEqual(role.read_bytes(), (SKILL / "assets/roles" / role.name).read_bytes())
            if sys.version_info >= (3, 11):
                import tomllib
                contents = tomllib.loads(role.read_text())
                self.assertEqual(contents["name"], role.stem)
                self.assertTrue(contents["description"] and contents["developer_instructions"])
                self.assertNotIn("model", contents)
                self.assertNotIn("model_reasoning_effort", contents)
        shutil.copytree(self.entry / "assets/roles", self.codex / "agents")
        self.call("codex", "app-server", "--strict-config", "--print-startup-config")

    def test_codex_install_and_discovery(self):
        row, = self.plugin("list", "--marketplace", "0xbb")["installed"]
        self.assertTrue(row["enabled"])
        entry = self.entry
        self.assertEqual((entry / "SKILL.md").read_bytes(), (SKILL / "SKILL.md").read_bytes())
        for relative in ("references/github-repo.md", "assets/github-pr-defaults.json"):
            self.assertEqual((entry / relative).read_bytes(), (SKILL / relative).read_bytes())
        rules = self.installed_bb("rules", "--file", "app/Orders.vue")
        self.assertEqual({r["id"] for r in rules["rules"]},
                         {"frontend/frontend-constraints", "vue/vue-constraints"})
        service = subprocess.Popen(["codex", "app-server", "--stdio"], cwd=self.project, env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True)
        timer = threading.Timer(20, service.kill)
        timer.start()

        def request(number, method, params):
            packet = {"method": method, "params": params}
            if number:
                packet["id"] = number
            print(json.dumps(packet), file=service.stdin, flush=True)
            if not number:
                return
            for line in service.stdout:
                response = json.loads(line)
                if response.get("id") == number:
                    self.assertNotIn("error", response)
                    return response["result"]
            self.fail(f"Codex 没有返回 {method}")

        try:
            info = request(1, "initialize", {"clientInfo": {"name": "bb-spec-test", "version": "1.0"},
                                             "capabilities": {"experimentalApi": True}})
            self.assertEqual(Path(info["codexHome"]).resolve(), self.codex)
            request(0, "initialized", {})
            params = {"cwds": [str(self.project)]}
            skills, = request(2, "skills/list", params)["data"]
            hooks, = request(3, "hooks/list", params)["data"]
            self.assertFalse(skills["errors"])
            self.assertFalse(hooks["errors"])
            found, = [s for s in skills["skills"] if s.get("pluginId") == PLUGIN_ID]
            self.assertEqual(found["name"], "bb-spec:bb-spec")
            self.assertTrue(found["enabled"])
            self.assertEqual(Path(found["path"]), entry / "SKILL.md")
            bundled = [h for h in hooks["hooks"] if h.get("pluginId") == PLUGIN_ID]
            self.assertEqual({h["eventName"] for h in bundled}, {"sessionStart", "preToolUse", "postToolUse"})
            self.assertTrue(all(h["trustStatus"] == "untrusted" for h in bundled))
        finally:
            service.stdin.close()
            try:
                service.wait(timeout=3)
            except subprocess.TimeoutExpired:
                service.kill()
                service.wait(timeout=3)
            service.stdout.close()
            timer.cancel()
