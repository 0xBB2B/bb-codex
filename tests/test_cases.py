import json
import re

from support import SKILL, ProjectTest


class CasesTest(ProjectTest):
    def case(self, ident, deps=(), kind="api", **updates):
        data = {"id": ident, "category": "orders", "dependsOn": list(deps)}
        if kind == "api":
            data.update(scope="shop", steps=[{"action": "request", "path": "/orders", "method": "GET"},
                                             {"action": "expect", "status": 200}])
        else:
            data.update(target="shop", steps=[{"action": "navigate", "target": "/"},
                                             {"action": "assertText", "text": "订单"}])
        data.update(updates)
        return self.file(f".bb-spec/docs/test/{kind}/shop/orders/{ident}.md",
                         "## 测试流程（JSON）\n```json\n" + json.dumps(data) + "\n```\n## 验收\n")

    def test_real_order_and_read_only(self):
        self.case("accept", ["create"])
        self.case("create", ["login"])
        self.case("login")
        self.case("independent")
        result = self.bb("cases", "api", "shop/orders/accept.md", "shop/orders/login.md",
                         "shop/orders/create.md", "shop/orders/independent.md")
        self.assertEqual(result["order"], ["login", "create", "accept", "independent"])
        self.assertNotIn("cases", result)
        data = self.bb("cases", "api", "--show")["cases"]
        self.assertEqual(len(data), 4)
        self.assertLess([c["id"] for c in data].index("login"), [c["id"] for c in data].index("create"))
        self.assertFalse((self.project / ".bb-spec/.cache").exists())

    def test_webview_requires_valid_paths_and_deps(self):
        self.case("login", kind="webview")
        self.case("dashboard", ["login"], kind="webview")
        self.assertEqual(self.bb("cases", "webview")["order"], ["login", "dashboard"])
        self.bb("cases", "webview", "../x", code=2)
        self.bb("cases", "webview", "shop/orders/dashboard.md", code=2)
        self.case("login", ["dashboard"], kind="webview")
        self.assertIn("循环", self.bb("cases", "webview", code=2))

    def test_documented_examples_match_case_and_error_formats(self):
        for kind, field in (("api", "scope"), ("webview", "target")):
            guide = (SKILL / f"references/{kind}-testcase-format.md").read_text()
            sample = re.search(r"(?ms)^````markdown\n(.*?)^````$", guide)[1]
            example = json.loads(re.search(r"(?ms)^```json\n(.*?)^```$", sample)[1])
            for dep in example["dependsOn"]:
                self.case(dep, kind=kind)
            self.file(f".bb-spec/docs/test/{kind}/{example[field]}/{example['category']}/{example['id']}.md",
                      sample)
            result = self.bb("cases", kind, "--show")
            self.assertEqual(result["cases"][-1], example)
            if kind == "api":
                self.assertRegex(example["steps"][-1]["jsonPath"].get("$.error.code", {}).get("equals", ""),
                                 r"^[123]-[0-9]{3}-[0-9]{4}$")

    def test_invalid_cases_block_before_execution(self):
        self.bb("cases", "api", code=2)
        for attrs in [{"scope": "other"}, {"category": "not-orders"}, {"dependsOn": ["absent"]},
                      {"steps": []}, {"steps": [{"action": "shell"}]},
                      {"steps": [{"action": "sleep", "duration": "6s"}]},
                      {"steps": [{"action": "advanceTime", "duration": "1h"}]},
                      {"steps": [{"action": "cleanup", "filter": {}}]},
                      {"steps": [{"action": "expect"}]}]:
            with self.subTest(attrs=attrs):
                self.case("test", **attrs)
                self.bb("cases", "api", code=2)
        path = self.case("test")
        self.file(".bb-spec/docs/test/api/shop/orders/bad.md", path.read_text())
        self.bb("cases", "api", code=2)
        path.write_text("## 测试流程\n```json\n{}\n```\n```json\n{}\n```\n")
        self.bb("cases", "api", code=2)
