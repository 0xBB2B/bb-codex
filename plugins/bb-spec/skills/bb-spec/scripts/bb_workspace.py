"""单仓库和多仓库工作区共用同一套路径。"""
import re
import subprocess
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
MARK = "<!-- bb-spec:start -->"
GUIDE = """<!-- bb-spec:start -->
## BB-Spec 开发规范

- 开发、修复和审查使用 $bb-spec:bb-spec。按目标文件、已注册的规范标签选择约束。缺少技能时先读本项目的规范和任务记录，说明限制。
- 读代码确认现状并给出文件与行号。按需求的 features 和提交末尾的 Requirement 标记追溯原因，已合并的需求记录保持原样。
- 先写能重现问题的测试，再实现、回归、复核并同步相关文档。长任务先核对 PROGRESS.md 和实际改动，记录验证证据和阻塞。
- 提交须在获准的工作分支上进行，末尾独立一行写 Requirement: 需求目录名。无关联时写 Requirement: none 并说明原因。未经授权不得推送或发布。
<!-- bb-spec:end -->
"""


def git(directory, *args):
    try:
        result = subprocess.run(["git", "-C", str(directory), *args], text=True,
                                capture_output=True, timeout=4)
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired as error:
        raise ValueError("Git 状态查询超时，请检查工作区") from error
    return result.stdout.rstrip("\n") if result.returncode == 0 else None


def relative(value):
    if (not isinstance(value, str) or not value.strip() or value.startswith(("/", "~"))
            or re.match(r"^[a-zA-Z]:", value) or "\\" in value
            or any(ord(c) < 32 for c in value) or ".." in Path(value).parts):
        raise ValueError(f"需要工作区内的相对路径，收到 {value!r}")
    return Path(value)


def safe(path):
    if path.is_symlink():
        raise ValueError(f"不支持符号链接指向的规范文件或目录 {path}")
    return path


def inside(root, value):
    path = root
    for part in relative(value).parts:
        if part.lower() in {".git", ".agents", ".codex"}:
            raise ValueError(f"规范目录不能放在 {part} 内")
        path = safe(path / part)
    return path


def base_name(path):
    if not safe(path).exists():
        return ".bb-spec"
    found = None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not re.match(r"^\s*base_dir\s*:", line):
            continue
        if found is not None:
            raise ValueError(f"{path} 重复设置了 base_dir")
        value = line.split(":", 1)[1].strip()
        if value.startswith(("'", '"')):
            match = re.fullmatch(r"""(['"])(.*?)\1\s*(?:#.*)?""", value)
            if not match:
                raise ValueError(f"{path} 的 base_dir 引号有误")
            found = match.group(2)
        else:
            found = re.split(r"\s+#", value, 1)[0].strip()
            if found.lower() in {"null", "true", "false"} or found.startswith(tuple("#[{|>&*!")):
                raise ValueError(f"{path} 的 base_dir 应为相对目录")
    return found if found is not None else ".bb-spec"


def discover(start):
    ancestors = []
    for parent in (start, *start.parents):
        if parent == Path.home() or parent == parent.parent:
            break
        ancestors.append(parent)
    for parent in ancestors:
        if (parent / ".bb-spec.yaml").is_file():
            return parent
    for parent in ancestors:
        if (parent / ".bb-spec").is_dir():
            return parent
    return start


class Workspace:
    def __init__(self, root=None):
        start = root.resolve(strict=True) if root else Path.cwd()
        if not start.is_dir():
            raise ValueError(f"工作区不是目录 {start}")
        self.repo = git(start, "rev-parse", "--show-toplevel")
        self.root = start if root else discover(Path(self.repo) if self.repo else start)
        self.config = self.root / ".bb-spec.yaml"
        self.base = inside(self.root, base_name(self.config))
        self.docs = safe(self.base / "docs")
        self.cache = safe(self.base / ".cache")
        self.plans = safe(self.docs / "plan")
        self.branch = git(start, "symbolic-ref", "--short", "-q", "HEAD") if self.repo else None

    def describe(self):
        return {"root": str(self.root), "base": str(self.base), "docs": str(self.docs),
                "cache": str(self.cache), "repo": self.repo, "branch": self.branch,
                "docs_repo": git(self.docs, "rev-parse", "--show-toplevel") if self.docs.is_dir() else None}

    def prepare_cache(self):
        ignore = safe(self.cache / ".gitignore")
        self.cache.mkdir(parents=True, exist_ok=True)
        if not ignore.exists():
            with ignore.open("x", encoding="utf-8") as output:
                output.write("*\n")
            return [str(ignore)]
        return []

    def init(self):
        guide = safe(self.root / "AGENTS.md")
        text = guide.read_text(encoding="utf-8") if guide.exists() else ""
        created = self.prepare_cache()
        if not self.config.exists():
            with self.config.open("x", encoding="utf-8") as output:
                output.write("base_dir: .bb-spec\n")
            created.append(str(self.config))
        if MARK not in text:
            with guide.open("a", encoding="utf-8") as output:
                output.write(("\n\n" if text else "") + GUIDE)
            created.append(str(guide))
        return {**self.describe(), "changed": created}
