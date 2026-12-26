"""核对实际 Git 工作树，按需求隔离写入并从原目录找回任务。"""
import os
import subprocess
from pathlib import Path

from bb_git import main_branches, required
from bb_records import name
from bb_workspace import Workspace, checkouts, git, inside, relative, safe

PREFIX = "bb-spec/"


def kind(repo):
    if not repo:
        return "none"
    repo = Path(repo)
    local = required(repo, "rev-parse", "--absolute-git-dir")
    common = required(repo, "rev-parse", "--git-common-dir")
    return "primary" if Path(local).resolve() == (repo / common).resolve() else "linked"


def registered(repo):
    return {branch[len(PREFIX):]: str(tree) for tree, branch in checkouts(repo)
            if branch.startswith(PREFIX)}


def describe(ws):
    info = {"kind": kind(ws.repo), "tasks": registered(ws.repo)}
    if info["kind"] == "primary" and ws.root == Path(ws.repo):
        for topic, entries in external_tasks(ws).items():
            if len(entries) == 1 and topic not in info["tasks"]:
                info["tasks"][topic] = str(entries[0][0])
            else:
                info.setdefault("ambiguous", {})[topic] = [str(p) for p, _ in entries]
    return info


def external_tasks(ws, topic=None):
    """Codex 和用户创建的工作树可能没有分支或使用自定义分支名。"""
    result = {}
    for tree, branch in checkouts(ws.repo):
        if tree == ws.root or branch.startswith(PREFIX) or not tree.is_dir():
            continue
        verify(ws.root, tree, branch or None)
        target = Workspace(tree)
        discovered = set()
        for directory, source_dir, filenames in (
            (target.plans, ws.plans, ("PROGRESS.md",)),
            (safe(target.docs / "prd"), safe(ws.docs / "prd"), ("OVERVIEW.md", "TECH.md")),
        ):
            if not directory.is_dir():
                continue
            for folder in [directory / topic] if topic else directory.iterdir():
                for filename in filenames:
                    path = safe(safe(folder) / filename)
                    if not path.is_file():
                        continue
                    source = safe(safe(source_dir / folder.name) / filename)
                    if not source.is_file() or source.read_bytes() != path.read_bytes():
                        discovered.add(folder.name)
                        break
        for key in sorted(discovered):
            result.setdefault(key, []).append((tree, branch or None))
    return result


def verify(repo, tree, branch):
    safe(tree)
    if (git(tree, "rev-parse", "--show-toplevel") != str(tree)
            or kind(tree) != "linked"
            or git(tree, "symbolic-ref", "--quiet", "--short", "HEAD") != branch
            or (tree / required(tree, "rev-parse", "--git-common-dir")).resolve()
            != (repo / required(repo, "rev-parse", "--git-common-dir")).resolve()):
        raise ValueError(f"请核对工作树路径、所属仓库和分支 {tree} {branch}")


def lookup(ws, topic):
    if not topic or not ws.repo or Path(ws.repo) != ws.root or kind(ws.repo) != "primary":
        return ws
    target = registered(ws.repo).get(name(topic))
    candidates = external_tasks(ws, topic).get(topic, [])
    if len(candidates) + bool(target) > 1:
        raise ValueError(f"多个工作树包含 {topic}，请核对 git worktree list 和任务归属")
    if candidates:
        return Workspace(candidates[0][0])
    if not target or Path(target) == ws.root:
        return ws
    verify(ws.root, Path(target), PREFIX + topic)
    return Workspace(Path(target))


def require_isolation(ws, topic):
    # 文档可以在独立仓库，代码目录和实际写入的文档目录都要检查。
    if not ws.repo and any((p / ".git").exists() for p in (ws.root, *ws.root.parents)):
        raise ValueError("发现 Git 元数据但无法核实工作树，请先检查 Git 和仓库权限")
    repos = {ws.repo}
    if ws.docs.is_dir():
        repos.add(git(ws.docs, "rev-parse", "--show-toplevel"))
    for repo in filter(None, repos):
        if kind(repo) == "primary":
            target = registered(repo).get(topic)
            raise ValueError(f"请在独立工作树写入，先执行 worktree {topic}，目标 {target or '待创建'}")
        branch = git(repo, "symbolic-ref", "--short", "-q", "HEAD")
        if branch in main_branches(repo):
            raise ValueError("独立目录仍在主分支上，请先核实并建立工作分支")
        if branch and branch.startswith(PREFIX) and branch != PREFIX + topic:
            raise ValueError(f"当前工作树属于 {branch}，请从原目录为 {topic} 创建工作树")


def preflight(repo, target, topic, base, multi):
    if not repo.is_dir() or git(repo, "rev-parse", "--show-toplevel") != str(repo):
        raise ValueError(f"请指定实际 Git 仓库根目录 {repo}")
    branch = PREFIX + topic
    required(repo, "check-ref-format", "--branch", branch)
    current = git(repo, "symbolic-ref", "--short", "-q", "HEAD")
    existing = registered(repo).get(topic)
    linked = kind(repo) == "linked"
    if linked:
        if current in main_branches(repo):
            raise ValueError("独立目录仍在主分支上，请先核实并建立工作分支")
        if (current and current.startswith(PREFIX) and current != branch) or (
                existing and Path(existing) != repo):
            raise ValueError("已有其他任务工作树，请从原目录核对分支和任务")
        return {"repo": str(repo), "root": str(repo), "branch": current, "created": False,
                "dirty_source": bool(required(repo, "status", "--porcelain"))}
    dirty = bool(required(repo, "status", "--porcelain"))
    if existing:
        if multi and Path(existing) != target:
            raise ValueError(f"该任务已在另一目录 {existing}，请核对参与仓库")
        target = Path(existing)
        verify(repo, target, branch)
    else:
        if target.exists() or target.is_symlink():
            raise ValueError(f"目标已存在，保留原内容 {target}")
        if git(repo, "show-ref", "--verify", "--quiet", "refs/heads/" + branch) is not None:
            raise ValueError(f"分支 {branch} 已存在但没有登记的工作树，请核对后处理")
    result = {"repo": str(repo), "root": str(target), "branch": branch,
              "created": not existing, "dirty_source": dirty}
    if not existing:
        if base is None:
            remotes = required(repo, "remote").splitlines()
            if not remotes:
                base = "HEAD"
            elif len(remotes) == 1:
                base = git(repo, "symbolic-ref", "-q", f"refs/remotes/{remotes[0]}/HEAD")
            if not base:
                raise ValueError(f"{repo} 无法唯一确认目标远端与默认分支，请先核对并传 --base 远端/分支")
        if not base or base.startswith("-") or ":" in base:
            raise ValueError("请指定有效的工作树基线")
        oid = git(repo, "rev-parse", "--verify", "--end-of-options", base + "^{commit}")
        if not oid:
            raise ValueError(f"找不到基线 {base}，请核对仓库是否已有首次提交")
        result["base"] = oid
    return result


def create(plan):
    repo, target = Path(plan["repo"]), Path(plan["root"])
    if not plan["created"]:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(["git", "-C", str(repo), "worktree", "add", "--no-track",
                                 "-b", plan["branch"], str(target), plan["base"]],
                                capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"创建工作树超时，请核对 git worktree list 及 {target}") from error
    if result.returncode:
        raise ValueError(f"创建工作树失败，请核对已创建目录和分支 {target} {result.stderr.strip()}")
    verify(repo, target, plan["branch"])


def ensure(ws, topic, base=None, repos=()):
    topic = name(topic)
    if ".." in topic:
        raise ValueError("工作树主题不能包含连续的点")
    if not repos and (not ws.repo or ws.root != Path(ws.repo)):
        raise ValueError("请在 Git 根目录运行，多仓工作区请用 --repo 指定各仓库的相对路径")
    if not repos:
        existing = lookup(ws, topic)
        if existing.root != ws.root:
            entry = {"repo": str(ws.root), "root": str(existing.root), "branch": existing.branch,
                     "created": False, "dirty_source": bool(required(ws.repo, "status", "--porcelain"))}
            return {**entry, "repos": [entry]}
    home = Path(os.environ.get("BB_SPEC_HOME") or Path.home() / ".bb-spec").expanduser().resolve()
    destination = inside(home, f"worktrees/{ws.root.name}/{topic}")
    if ws.root == destination or ws.root in destination.parents:
        raise ValueError("独立工作树不能位于原工作区内，请调整 BB_SPEC_HOME")
    members = [relative(item) for item in repos] if repos else [Path(".")]
    if any(a == b or a in b.parents or b in a.parents
           for i, a in enumerate(members) for b in members[i + 1:]):
        raise ValueError("不能重复或嵌套指定仓库")
    plans = [preflight(inside(ws.root, str(member)), inside(destination, str(member)), topic, base, bool(repos))
             for member in members]
    if not repos:
        destination = Path(plans[0]["root"])
    elif all(p["repo"] == p["root"] for p in plans):
        destination = ws.root
    elif any(p["repo"] == p["root"] for p in plans):
        raise ValueError("不能混用原目录和已隔离目录，请核对工作区")
    elif destination.exists() and all(p["created"] for p in plans):
        raise ValueError(f"工作区目标已存在，请核对 {destination}")
    for plan in plans:
        create(plan)
    # 只保留经过验证的文档布局，不复制原工作区的未提交文件或配置正文。
    config = safe(destination / ".bb-spec.yaml")
    if destination != ws.root and (repos or ws.config.exists()) and not config.exists():
        with config.open("x", encoding="utf-8") as output:
            output.write(f"base_dir: {ws.base.relative_to(ws.root).as_posix()}\n")
    target = Workspace(destination)
    if target.base.relative_to(destination) != ws.base.relative_to(ws.root):
        raise ValueError(f"工作树与原目录的 base_dir 不一致，请先核对 {destination}")
    return {"root": str(destination), "created": any(p["created"] for p in plans),
            "branch": target.branch if not repos else plans[0]["branch"],
            "dirty_source": any(p["dirty_source"] for p in plans), "repos": plans}
