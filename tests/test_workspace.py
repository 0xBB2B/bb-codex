from support import ProjectTest


class WorkspaceTest(ProjectTest):
    def test_status_does_not_create_or_edit_files(self):
        result = self.bb("status")
        self.assertEqual(result["root"], str(self.project))
        self.assertEqual(result["base"], str(self.project / ".bb-spec"))
        self.assertEqual(result["tasks"], [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_multi_repo_and_base_dot(self):
        self.file(".bb-spec.yaml", "base_dir: ./\n")
        self.git("init", "-q", "-b", "main", "api")
        self.git("init", "-q", "-b", "main", "docs")
        self.file("api/src/a.go")
        result = self.bb("status", cwd=self.project / "api/src")
        self.assertEqual(result["root"], str(self.project))
        self.assertEqual(result["base"], str(self.project))
        self.assertEqual(result["repo"], str(self.project / "api"))
        self.assertEqual(result["docs_repo"], str(self.project / "docs"))
        self.assertEqual(result["branch"], "main")
        self.assertEqual(self.bb("--root", self.project / "api", "status")["root"], str(self.project / "api"))

    def test_init_additive_and_idempotent(self):
        guide = self.file("AGENTS.md", "# 项目\n保留这句话。")
        self.file(".bb-spec.yaml", "base_dir: 'docs and plans' # ok")
        self.bb("init")
        self.assertTrue(guide.read_text().startswith("# 项目\n保留这句话。"))
        self.assertIn("$bb-spec:bb-spec", guide.read_text())
        self.assertEqual((self.project / "docs and plans/.cache/.gitignore").read_text().strip(), "*")
        before = guide.read_bytes()
        self.bb("init")
        self.assertEqual(guide.read_bytes(), before)
        self.assertEqual((self.project / ".bb-spec.yaml").read_text(), "base_dir: 'docs and plans' # ok")

    def test_init_protects_existing_cache_and_guidance(self):
        guide = self.file("AGENTS.md", "# Existing")
        cache = self.file(".bb-spec/.cache/.gitignore", "tmp/")
        self.bb("init")
        guide.write_text(guide.read_text().replace("$bb-spec:bb-spec", "customized"))
        before = guide.read_bytes()
        self.bb("init")
        self.assertEqual(guide.read_bytes(), before)
        self.assertEqual(cache.read_text(), "tmp/")
        self.assertEqual((self.project / ".bb-spec.yaml").read_text().strip(), "base_dir: .bb-spec")

    def test_invalid_or_external_paths(self):
        outside = self.root / "outside"
        outside.mkdir()
        for value in ["/tmp", "../outside", ".git", "foo/../other", "~", "C:\\temp", ".agents",
                      "null", "[bad]", "abc\nbase_dir: ./"]:
            with self.subTest(value=value):
                self.file(".bb-spec.yaml", "base_dir: " + value)
                self.bb("init", code=2)
        self.file(".bb-spec.yaml", "base_dir: linked")
        (self.project / "linked").symlink_to(outside)
        self.bb("init", code=2)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.project / "AGENTS.md").exists())

    def test_symlinks_cannot_redirect_writes(self):
        target = self.root / "guide"
        target.write_text("unchanged")
        (self.project / "AGENTS.md").symlink_to(target)
        self.bb("init", code=2)
        self.assertEqual(target.read_text(), "unchanged")
        self.assertFalse((self.project / ".bb-spec.yaml").exists())
