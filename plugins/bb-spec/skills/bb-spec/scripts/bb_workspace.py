"""单仓库和多仓库工作区共用同一套路径。"""
import re
import subprocess
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
MARK = "<!-- bb-spec:start -->"
GUIDE = """<!-- bb-spec:start -->
## BB-Spec 开发规范

- 开发、修复和审查使用 $bb-spec:bb-spec。按目标文件、已注册的规范标签选择约束。缺少技能时先读本项目的规范和任务记录，说明限制。
- 先用技能的 status 和 recall 核对工作树、相关 PRD、提交原因和代码行。只读问题保持只读。Git 项目写文档、测试或代码前运行 worktree，后续操作使用核实过的独立目录。
- 新项目、迭代、修复和重构先分别写 OVERVIEW.md（需求）和 TECH.md（技术栈）。在同一条消息给出两个文件链接、版本和要点，用 Codex 选项逐份确认。两份当前正文均获用户批准后才能做开发计划、原型、测试和实现。恢复和变更时用 status 核对 decisions.documents.ready，只重审受影响的文档。
- 新技术、关键算法和表、接口、格式、配置的字段按阶段确认。已明确授权的内容直接记录。用 ask 登记待定项，另用 Codex 提问工具给选项。用 decide 把用户和 Agent 决策、理由、来源分开写入本次 PRD，技术细节写入 TECH.md。已合并需求保持原样。
- 先写能复现的测试，再实现、回归、复核并同步文档。恢复时核对进度和实际改动，修复用 diagnose 留下根因与回归证据。默认保留工作树并报告路径。finish 仅代表本地验收。
- 提交须在获准的工作分支上进行，末尾独立一行写 Requirement: 需求目录名。无关联时写 Requirement: none 并说明原因。推送前做理解检查和 preflight。只推工作分支，禁止先在本地合主分支再推送。仅经 GitHub PR 或 GitLab MR 合入，pr-check 核对当前提交的 CI 和独立真人审核，明确获准后在平台合并，合后 verify-merge。未经授权不得推送、合并或发布。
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


def checkouts(repo):
    if repo:
        data = git(repo, "worktree", "list", "--porcelain", "-z")
        if data is None:
            raise ValueError("无法读取 Git 工作树列表，请核实 Git 和仓库权限")
        for record in data.strip("\0").split("\0\0"):
            fields = dict(item.partition(" ")[::2] for item in record.split("\0"))
            if "worktree" in fields and "bare" not in fields:
                yield Path(fields["worktree"]), fields.get("branch", "").removeprefix("refs/heads/")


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
