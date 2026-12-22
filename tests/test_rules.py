import json
import shutil
from pathlib import Path

from support import ProjectTest, ROOT


class RulesTest(ProjectTest):
    def ids(self, *args, **kwargs):
        return {row["id"] for row in self.bb("rules", *args, **kwargs)["rules"]}

    def test_builtin_routes(self):
        self.assertEqual(self.ids("--file", "main.go", "--tag", "rest"),
                         {"go/golang-constraints", "go/golang-testing", "backend/api-design"})
        self.assertEqual(self.ids("--file", "mod/go.mod"), {"go/golang-constraints"})
        self.assertEqual(self.ids("--file", "internal/auth/user_test.go", "--tag", "auth",
                                  "--tag", "authz"),
                         {"go/golang-constraints", "go/golang-testing",
                          "backend/auth-constraints", "backend/authz-constraints"})
        self.assertEqual(self.ids("--file", "web/Login.vue"),
                         {"frontend/frontend-constraints", "vue/vue-constraints"})
        self.assertEqual(self.ids("--file", "web/Root.tsx"), {"frontend/frontend-constraints"})
        self.assertEqual(self.ids("--file", "tool/cli.ts"), set())
        self.assertEqual(self.ids("--file", "schema/init.sql"), {"backend/database-constraints"})
        self.assertEqual(self.ids("--file", "server/a.pb.go", "--file", "vendor/legacy/x.go",
                                  "--file", "x/node_modules/ui/Button.vue"), set())

    def test_marker_is_local_to_the_file(self):
        self.file("a/vite.config.ts")
        self.assertEqual(self.ids("--file", "a/src/x.ts"), set())
        self.file("a/package.json", '{"dependencies":{"vue":"^3"}}')
        self.assertIn("vue/vue-constraints", self.ids("--file", "a/src/x.ts"))
        self.assertNotIn("vue/vue-constraints", self.ids("--file", "b/src/x.ts"))
        self.file("a/other/package.json", '{"dependencies":{"react":"*"}}')
        self.assertNotIn("vue/vue-constraints", self.ids("--file", "a/other/src/x.tsx"))

    def test_session_policy_reaches_frontend_and_backend(self):
        result = self.bb("rules", "--file", "src/Login.vue", "--tag", "auth", "--show")
        rules = {rule["id"]: rule["text"] for rule in result["rules"]}
        for key in ("frontend/frontend-constraints", "backend/auth-constraints"):
            self.assertIn("HttpOnly", rules[key])
            self.assertIn("Secure", rules[key])
            self.assertIn("CSRF", rules[key])
            self.assertIn("已有项目", rules[key])

    def test_standalone_and_personal_packs(self):
        for name, dest in [("godot", self.project / ".bb-spec"), ("rust", self.root / "personal")]:
            shutil.copytree(ROOT / "examples/packs" / name, dest / "packs" / name)
        self.assertIn("rust/rust", self.ids("--file", "src/lib.rs"))
        self.assertIn("godot/gdscript", self.ids("--file", "game/hero.gd"))
        self.assertNotIn("godot/gdscript", self.ids("--file", "game/hero.cs"))
        self.file("game/project.godot")
        self.assertIn("godot/engine", self.ids("--file", "game/hero.cs"))
        self.assertNotIn("godot/engine", self.ids("--file", "unrelated/hero.cs"))
        self.assertIn("godot/engine", self.ids("--tag", "godot"))
        self.assertEqual(self.ids("--file", "lib/main.unknown"), set())
        self.assertEqual(self.ids("--file", "lib/main.unknown", "--pack", "rust"), {"rust/rust"})
        self.bb("check")
        self.file(".bb-spec/rules.json", '{"disable":["godot", "go/golang-testing"]}')
        self.assertEqual(self.ids("--file", "x.gd", "--file", "util.go"), {"go/golang-constraints"})
        self.bb("rules", "--pack", "godot", code=2)

    def test_routes_are_explainable_and_ordered(self):
        result = self.bb("rules", "--tag", "auth", "--file", "app/Login.vue",
                         "--file", "app/Order.vue", "--show")["rules"]
        self.assertEqual(len(result), 3)
        for rule in result:
            self.assertTrue(rule["reason"])
            self.assertEqual(rule["text"].strip(), Path(rule["path"]).read_text().strip())
        self.assertEqual([r["id"] for r in result], sorted(r["id"] for r in result))
        self.assertFalse((self.project / ".bb-spec").exists())
        self.bb("rules", "--tag", "not-a-topic", code=2)
        self.bb("rules", "--file", "../other.go", code=2)

    def test_custom_pack_no_registry_needed(self):
        self.file(".bb-spec.yaml", 'base_dir: "local docs"  # team\n')
        folder = "local docs/packs/example/"
        self.file(folder + "pack.json", json.dumps({
            "id": "example", "description": "项目脚本", "rules": [
                {"file": "check.md", "files": ["tools/**/*.special"], "tags": ["example"],
                 "exclude": ["**/tmp/**"]}]}))
        self.file(folder + "check.md", "# 自定义规则\n校验文件格式。")
        self.assertEqual(self.ids("--file", "tools/x.special"), {"example/check"})
        self.assertEqual(self.ids("--file", "tools/one/x.special"), {"example/check"})
        self.assertEqual(self.ids("--file", "other/tools/x.special"), set())
        self.assertEqual(self.ids("--file", "tools/tmp/x.special"), set())
        self.assertEqual(self.ids("--tag", "example"), {"example/check"})

    def test_bad_packs_fail_loudly(self):
        folder = ".bb-spec/packs/sample/"
        self.file(folder + "rule.md", "规范正文")
        good = {"file": "rule.md", "files": ["**/*.go"]}
        self.file("outside.md", "secret")
        for bad in [{"files": []}, {"file": "../../../outside.md"}, {"label": "typo"},
                    {"file": "missing.md"}, {"files": "**/*.go"}, {"files": ["../x"]},
                    {"files": [""]}, {"tags": [1]}]:
            with self.subTest(bad=bad):
                self.file(folder + "pack.json", json.dumps({
                    "id": "sample", "description": "示例", "rules": [{**good, **bad}]}))
                self.bb("check", code=2)
        self.file(folder + "pack.json", '{"id":"sample","description":"示例","rules":['
                  '{"file":"alias.md","files":["**/*.go"]}]}')
        (self.project / folder / "alias.md").symlink_to(self.project / "outside.md")
        self.bb("rules", "--file", "x.go", "--show", code=2)

    def test_duplicate_ids_and_bad_settings(self):
        self.file(".bb-spec/packs/go/pack.json", json.dumps({
            "id": "go", "description": "重复", "rules": [{"file": "go.md", "tags": ["go"]}]}))
        self.file(".bb-spec/packs/go/go.md", "# Go")
        self.assertIn("重复", self.bb("check", code=2))
        shutil.rmtree(self.project / ".bb-spec/packs")
        self.file(".bb-spec/rules.json", '{"disable":["missing"]}')
        self.bb("check", code=2)
        self.file(".bb-spec/rules.json", '{"disable":["go"],"disable":[]}')
        self.bb("check", code=2)
