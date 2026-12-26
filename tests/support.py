import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/bb-spec"
SKILL = PLUGIN / "skills/bb-spec"
BB = SKILL / "scripts/bb.py"


class ProjectTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="bb spec ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "中文项目"
        self.project.mkdir()
        self.env = {**os.environ, "HOME": str(self.root / "home"),
                    "BB_SPEC_HOME": str(self.root / "personal"),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "PYTHONDONTWRITEBYTECODE": "1"}

    def call(self, *args, cwd=None, code=0, data=None):
        result = subprocess.run(args, input=data, text=True, capture_output=True,
                                cwd=cwd or self.project, env=self.env, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stdout if code == 0 else result.stderr

    def bb(self, *args, **kwargs):
        out = self.call(sys.executable, "-B", BB, *args, **kwargs)
        if kwargs.get("code"):
            self.assertNotIn("Traceback", out)
            return out
        return json.loads(out)

    def approve_documents(self, topic, cwd=None, *, runner=None, base=".bb-spec"):
        root = Path(cwd or self.project)
        folder = root / base / "docs/prd" / topic
        folder.mkdir(parents=True, exist_ok=True)
        for filename, body in (("OVERVIEW.md", "R1 保持列表顺序。"), ("TECH.md", "T1 复用当前查询。")):
            path = folder / filename
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
            path.write_text(text.rstrip("\n") + "\n\n" + body + "\n", encoding="utf-8")
        command = runner or self.bb
        for stage, key in (("prd-review", "r1"), ("tech-review", "t1")):
            command("--root", root, "ask", topic, key, "--stage", stage, "--question", "通过本版吗？",
                    "--options", "通过、修改、暂缓")
            result = command("--root", root, "decide", topic, "user", "通过本版", "--why", "满足目标",
                             "--source", "测试选项答复", "--resolves", key, "--verdict", "approve")
        self.assertTrue(result["documents"]["ready"])

    def file(self, relative, content=""):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def git(self, *args, cwd=None):
        return self.call("git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                         "-c", "commit.gpgsign=false", *args, cwd=cwd).strip()
