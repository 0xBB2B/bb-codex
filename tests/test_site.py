import json
import shutil
from html.parser import HTMLParser
from unittest import skipUnless
from urllib.parse import urljoin, urlsplit

from support import PLUGIN, ROOT, ProjectTest

SITE = ROOT / "docs"
HOME = "https://0xbb.me/bb-codex/"
REPO = "https://github.com/0xBB2B/bb-codex"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.ids = {}
        self.snippets = {}
        self.current = None
        self.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.elements.append((tag, values))
        if "id" in values:
            key = values["id"]
            if key in self.ids:
                raise ValueError(f"重复的页面 ID {key}")
            self.ids[key] = tag
            if tag == "code":
                self.current = key
                self.snippets[key] = ""

    def handle_data(self, data):
        if self.current:
            self.snippets[self.current] += data

    def handle_endtag(self, tag):
        if tag == "code":
            self.current = None


class SiteTest(ProjectTest):
    def test_published_paths_and_repository_links(self):
        self.assertTrue((SITE / "index.html").is_file(), "需提供 GitHub Pages 首页")
        page = Page()
        self.assertTrue((SITE / ".nojekyll").is_file())
        self.assertIn(("link", {"rel": "canonical", "href": HOME}), page.elements)
        metadata = {a["property"]: a["content"] for t, a in page.elements if t == "meta" and "property" in a}
        self.assertEqual(metadata["og:url"], HOME)
        self.assertTrue(metadata["og:image"].startswith(HOME))
        self.assertTrue((SITE / metadata["og:image"][len(HOME):]).is_file())
        self.assertIn(HOME, (ROOT / "README.md").read_text())
        self.assertEqual(sum(tag == "h1" for tag, _ in page.elements), 1)
        for tag, attrs in page.elements:
            url = attrs.get("src") or attrs.get("href")
            if not url:
                continue
            with self.subTest(url=url):
                if url.startswith("#"):
                    self.assertIn(url[1:], page.ids)
                    continue
                target = urljoin(HOME, url)
                if target.startswith(HOME):
                    name = urlsplit(target).path.removeprefix("/bb-codex/") or "index.html"
                    self.assertTrue((SITE / name).is_file())
                elif target.startswith((REPO + "/blob/main/", REPO + "/tree/main/")):
                    self.assertTrue((ROOT / urlsplit(target).path.split("/main/")[1]).exists())
                else:
                    self.assertEqual(tag, "a", "站内资源应在项目目录内")
                    self.assertTrue(target.startswith("https://"))

    def test_install_matches_marketplace_and_skill(self):
        page = Page()
        market = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
        plugin = json.loads((PLUGIN / "plugin.json").read_text())
        name = plugin["name"]
        self.assertIn(f'<span class="version">v{plugin["version"]}</span>', (SITE / "index.html").read_text())
        self.assertEqual(page.snippets["install-command"].splitlines(), [
            "codex plugin marketplace add 0xBB2B/bb-codex",
            f"codex plugin add {name}@{market['name']}"])
        self.assertTrue(page.snippets["project-prompt"].startswith(f"${name}:{name} "))
        targets = [a["data-copy"] for t, a in page.elements if t == "button" and "data-copy" in a]
        self.assertEqual(set(targets), {"install-command", "project-prompt"})

    def test_all_example_steps_have_labels_and_panels(self):
        page = Page()
        steps = [a for t, a in page.elements if t == "input" and a.get("name") == "step"]
        labels = {a["for"] for t, a in page.elements if t == "label" and "for" in a}
        self.assertEqual(len(steps), 4)
        self.assertEqual(sum("checked" in a for a in steps), 1)
        css = (SITE / "assets/page.css").read_text()
        for step in steps:
            self.assertEqual(step["type"], "radio")
            self.assertIn(step["id"], labels)
            self.assertIn(step["aria-controls"], page.ids)
            self.assertIn(f"#{step['id']}:checked ~ .window #{step['aria-controls']}", css)

    @skipUnless(shutil.which("node"), "未安装 Node.js")
    def test_script_syntax(self):
        self.call("node", "--check", SITE / "assets/page.js")
