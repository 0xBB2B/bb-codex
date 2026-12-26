"""Codex 生命周期钩子。仅在 BB-Spec 项目中提供固定文本的提示或拒绝。"""
import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/bb-spec/scripts"))
import bb_decisions as decisions
from bb_documents import is_document
from bb_progress import tasks
from bb_workspace import Workspace, discover, git
from bb_worktree import PREFIX, kind
from bb_git import main_branches

DEPS = re.compile(
    r"(?:^|/)(?:package(?:-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?|"
    r"go\.(?:mod|sum|work)|requirements[^/]*\.txt|pyproject\.toml|uv\.lock|poetry\.lock|"
    r"Cargo\.(?:toml|lock)|pom\.xml|build\.gradle(?:\.kts)?|Dockerfile(?:\.[^/]*)?|"
    r"(?:docker-)?compose(?:\..+)?\.ya?ml|\.github/workflows/[^/]+\.ya?ml|\.gitlab-ci\.ya?ml|"
    r"\.nvmrc|\.tool-versions|\.python-version|[^/]+\.tf|Chart\.yaml)$"
)


def output(event, text, deny=False):
    body = {"hookEventName": event}
    if deny:
        body.update(permissionDecision="deny", permissionDecisionReason=text)
    else:
        body["additionalContext"] = text
    print(json.dumps({"hookSpecificOutput": body}, ensure_ascii=False))


def enabled(path):
    return any((p / ".bb-spec.yaml").is_file() or (p / ".bb-spec").is_dir()
               for p in (path, *path.parents) if p != Path.home() and p != p.parent)


def commands(line):
    lex = shlex.shlex(line, posix=True, punctuation_chars=";&|()\n>")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    words = []
    for token in lex:
        if token and all(c in ";&|()\n" for c in token):
            if words:
                yield words
                words = []
        else:
            words.append(token)
    if words:
        yield words


def patch_targets(line, cwd):
    for path in re.findall(r"(?m)^\s*\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", line):
        yield cwd / path.strip(), False


def write_targets(line, cwd, depth=0):
    """仅识别目标明确的写命令。既不运行 shell，也不展开脚本和变量。"""
    for words in commands(line):
        program = Path(words[0]).name
        args = words[1:]
        if program == "cd" and args:
            cwd = (cwd / args[-1]).resolve()
        elif program == "apply_patch":
            yield from patch_targets(line, cwd)
            return
        elif program in ("sh", "bash", "zsh") and depth < 2 and len(args) >= 2:
            if args[0].startswith("-") and "c" in args[0]:
                yield from write_targets(args[1], cwd, depth + 1)
        for op, path in zip(words, args):
            if op in (">", ">>") and not path.startswith(("$", "&")):
                yield cwd / path, False
        if program in ("tee", "touch", "mkdir", "rm", "mv"):
            for path in args:
                if not path.startswith(("-", "$", ">")):
                    yield cwd / path, program == "mkdir"
        elif args and (program == "cp" or (program == "sed" and any(a.startswith("-i") for a in args))):
            yield cwd / args[-1], False


def review_denial(ws, topic, targets):
    paths = decisions.files(ws, topic)
    review, other = [], []
    for path, mkdir in targets:
        if path in paths or (mkdir and path in paths[0].parents):
            review.append(path)
        else:
            other.append(path)
    if not other:
        return
    if review:
        return "审阅材料与开发文件请分开修改，先核对 OVERVIEW.md 和 TECH.md 的当前批准。"
    # 尚未进入开发的独立文档整理不需要开工审阅。
    if (not any(p.exists() for p in paths) and not (ws.plans / topic / "PROGRESS.md").exists()
            and all(is_document(p) and ws.docs not in p.parents for p in other)):
        return
    docs = decisions.inspect(ws, topic)["documents"]
    if not docs["ready"]:
        return "开发前须展示 OVERVIEW.md 和 TECH.md，由用户确认两份现行正文。请用 status 核对待审文档。"


def write_denial(targets):
    """逐个目标检查原目录，再按实际工作区核对审阅。只返回固定文本。"""
    folders, groups = {}, {}
    for raw, mkdir in targets:
        path = raw.resolve()
        folder = next(p for p in (path, *path.parents) if p.is_dir())
        if folder not in folders:
            repo = git(folder, "rev-parse", "--show-toplevel")
            if not enabled(folder):
                branch = git(repo, "symbolic-ref", "--short", "-q", "HEAD") if repo else None
                if not branch or not branch.startswith(PREFIX) or kind(repo) != "linked":
                    continue
            if repo and kind(repo) == "primary":
                return ("目标在 BB-Spec 项目的原目录。先运行技能的 worktree 主题命令，"
                        "核对独立工作树和分支，再用返回的 root 指定工作目录和补丁路径。")
            folders[folder] = discover(Path(repo) if repo else folder), repo
        groups.setdefault(folders[folder], []).append((path, mkdir))
    for (root, repo), targets in groups.items():
        ws = Workspace(root)
        branch = git(repo, "symbolic-ref", "--short", "-q", "HEAD") if repo else None
        if branch and branch.startswith(PREFIX):
            topics = [branch[len(PREFIX):]]
        else:
            # 自建工作树可能还没有主题分支。即使草稿格式损坏也要允许修正审阅材料。
            prd = ws.docs / "prd"
            if all((mkdir and (path == prd or path in prd.parents or path.parent == prd)) or
                   (path.parent.parent == prd and path.name in ("OVERVIEW.md", "TECH.md"))
                   for path, mkdir in targets):
                continue
            topics = [t["topic"] for t in tasks(ws, None, False)
                      if t["state"] != "other-branch"]
        for topic in topics:
            reason = review_denial(ws, topic, targets)
            if reason:
                return reason


def git_commands(line, cwd, depth=0):
    for words in commands(line):
        while words and (words[0] in ("env", "command", "exec", "sudo", "then", "if", "--")
                         or re.match(r"^[A-Za-z_]\w*=", words[0])):
            words.pop(0)
        if not words:
            continue
        program = Path(words.pop(0)).name
        if program == "cd" and words:
            cwd = (cwd / words[-1]).resolve()
        elif program in {"sh", "bash", "zsh"} and depth < 2 and len(words) >= 2:
            if words[0].startswith("-") and "c" in words[0]:
                yield from git_commands(words[1], cwd, depth + 1)
        elif program in {"gh", "glab"}:
            while words and words[0].startswith("-"):
                flag = words.pop(0)
                if flag in ("--repo", "-R", "--hostname") and words:
                    words.pop(0)
            if words[:2] == (["pr", "merge"] if program == "gh" else ["mr", "merge"]):
                yield cwd, program, words[2:]
        elif program in {"git", "git.exe"}:
            target = cwd
            while words and words[0].startswith("-"):
                flag = words.pop(0)
                if flag in ("-C", "--work-tree") and words:
                    target = (target / words.pop(0)).resolve()
                elif flag.startswith("--work-tree="):
                    target = (target / flag.partition("=")[2]).resolve()
                elif flag.startswith("-C"):
                    target = (target / flag[2:]).resolve()
                elif flag in ("-c", "--git-dir", "--namespace", "--config-env") and words:
                    words.pop(0)
            if words:
                yield target, words[0], words[1:]


def preview_commit(args):
    options = iter(args)
    for word in options:
        if word == "--":
            break
        if word in ("-m", "--message", "-F", "--file", "-C", "--reuse-message",
                    "-c", "--reedit-message", "--author", "--date", "-t", "--template",
                    "--fixup", "--squash", "--trailer", "--pathspec-from-file"):
            next(options, None)
        elif word in ("--dry-run", "--help", "-h"):
            return True
    return False


def unsafe_push(args, branch, protected):
    """仅允许目标明确的分支或标签，避免依赖 push.default 和远端的默认推送配置。"""
    values = iter(args)
    remote = None
    refs = []
    tags = False
    for word in values:
        if word in ("--all", "--branches", "--mirror", "--prune"):
            return True
        if word == "--repo":
            remote = next(values, None)
        elif word.startswith("--repo="):
            remote = word.partition("=")[2]
        elif word in ("-o", "--push-option", "--receive-pack", "--exec"):
            next(values, None)
        elif word == "--tags":
            tags = True
        elif not word.startswith("-"):
            if remote is None:
                remote = word
            else:
                refs.append(word)
    if not refs and not tags:
        return True
    for ref in refs:
        dest = ref.lstrip("+").split(":")[-1]
        if dest.startswith("refs/tags/"):
            continue
        if dest == "HEAD" and ":" not in ref:
            dest = branch
        if not dest or any(c in dest for c in "$*?[]{}`") or dest == "HEAD":
            return True
        if dest.removeprefix("refs/heads/") in protected:
            return True
    return False


def option(args, flag):
    values = [arg.partition("=")[2] if "=" in arg else (args[i+1] if i+1 < len(args) else "")
              for i, arg in enumerate(args) if arg.partition("=")[0] == flag]
    return values[0] if len(values) == 1 else None


def bound_merge(program, args, line, target):
    """只识别 bb.py pr-check ... && gh/glab ... 的直接调用。钩子本身不查网络。"""
    flag = "--match-head-commit" if program == "gh" else "--sha"
    forbidden = {"--admin", "--auto", "--auto-merge", "--when-pipeline-succeeds",
                 "--delete-branch", "--remove-source-branch", "-d", "--skip-ci", "--rebase", "-R"}
    if any(a.partition("=")[0] in forbidden and a != "--auto-merge=false" for a in args):
        return False
    if program == "glab" and "--auto-merge=false" not in args:
        return False
    oid = option(args, flag)
    if not oid or oid != git(target, "rev-parse", "--verify", "HEAD") or "--squash" not in args:
        return False
    if line.count("&&") != 1 or len(list(commands(line))) != 2:
        return False
    before, after = (shlex.split(part) for part in line.split("&&"))
    platform, noun = ("github", "pr") if program == "gh" else ("gitlab", "mr")
    if (len(before) < 7 or not args or not args[0].isdigit() or "-h" in before or "--help" in before
            or not re.fullmatch(r"python3(?:\.\d+)?", Path(before[0]).name)
            or before[1:3] != ["-I", "-B"] or before[4:7] != ["pr-check", platform, args[0]]
            or after != [program, noun, "merge", *args]):
        return False
    script = Path(__file__).resolve().parents[1] / "skills/bb-spec/scripts/bb.py"
    if (target / before[3]).resolve() != script:
        return False
    project = option(before, "--repo")
    host = option(before, "--host")
    return bool(project and option(args, "--repo") == (f"{host}/{project}" if host else project))


def guard_git(event, line, cwd):
    if not any(tool in line for tool in ("git", "gh", "glab")):
        return
    reminder = ""
    switched = set()
    for target, action, args in git_commands(line, cwd):
        if action not in {"commit", "push", "merge", "pull", "rebase", "worktree", "switch",
                          "checkout", "gh", "glab"}:
            continue
        if not enabled(target):
            continue
        if action in ("gh", "glab"):
            if "--help" in args or "-h" in args or "--disable-auto" in args:
                continue
            if not bound_merge(action, args, line, target):
                output(event, "须获合并授权，在工作树中用技能的 python3 -I -B 路径/bb.py pr-check … && "
                              "gh pr merge 或 glab mr merge 串联同仓同编号请求。两端用 --repo，指定 --squash、"
                              "当前完整提交号，GitLab 加 --auto-merge=false。禁止绕过、自动合并和顺带删分支。", True)
                return
            reminder = "合并前用 pr-check 重新核对当前提交、CI 和独立审核，仅在用户明确授权合并后操作。"
            continue
        if action != "commit" and ("--help" in args or "-h" in args):
            continue
        if action in ("merge", "rebase") and args in (["--abort"], ["--quit"]):
            continue
        if action == "push" and ("--dry-run" in args or "-n" in args):
            continue
        repo = git(target, "rev-parse", "--show-toplevel") or target
        if action == "switch" or (action == "checkout" and "--" not in args[:-1]):
            switched.add(repo)
        if action in ("merge", "pull", "rebase", "push", "commit"):
            if action == "commit" and preview_commit(args):
                continue
            if repo in switched:
                output(event, "请分开执行切换和写入，核对实际分支。工作树只通过平台 PR/MR 合入主分支。", True)
                return
            branch = git(target, "symbolic-ref", "--quiet", "--short", "HEAD")
            protected = main_branches(target)
            if action == "push" and unsafe_push(args, branch, protected):
                output(event, "请只推送明确指定的工作分支，提交 GitHub PR 或 GitLab MR。"
                              "禁止直接推主分支、批量或目标不明的推送。", True)
                return
            if action in ("merge", "pull", "rebase") and branch in protected:
                if (action == "pull" and len(args) == 3 and args[0] == "--ff-only"
                        and args[1] in (git(target, "remote") or "").splitlines() and args[2] == branch):
                    reminder = "只在确认平台已合并、主目录干净且可快进时同步同名远端分支。"
                    continue
                output(event, "禁止本地合入主分支。通过 GitHub PR 或 GitLab MR，"
                              "等 CI 和独立审核通过并获授权后在平台合并。合后仅从远端同名分支快进同步。", True)
                return
        if action == "commit":
            if branch in protected:
                output(event, "BB-Spec 禁止直接提交主分支。请先确认工作分支，分开执行切换与提交。", True)
                return
            reminder = "BB-Spec 提交前核对授权和暂存范围，说明末尾保留独立的 Requirement 标记。"
        elif not reminder:
            reminder = "BB-Spec 提醒核对目标分支、用户授权和未提交改动，推送前确认测试及复核证据。"
    if reminder:
        output(event, reminder)


def main(payload):
    event = payload.get("hook_event_name")
    cwd = Path(payload.get("cwd") or ".").resolve()
    tool = payload.get("tool_name")
    inputs = payload.get("tool_input")
    line = inputs.get("command", inputs.get("patch", "")) if isinstance(inputs, dict) else inputs
    if event == "SessionStart" and enabled(cwd):
        output(event, "本项目使用 $bb-spec:bb-spec。只读提问保持只读。先用 status 和 recall 核对工作树、历史决定和根因。"
                      "在写代码、PRD、计划或测试前用 worktree 确认独立目录，后续操作指定返回的 root。"
                      "新项目、迭代、修复和重构先列出 OVERVIEW.md 与 TECH.md 的两个链接和版本，"
                      "用 Codex 选项逐份确认。两份当前正文均获用户批准后才做计划、原型、测试和实现。"
                      "恢复时核对 decisions.documents，变化的文档须重审。"
                      "有待定取舍用 Codex 提问工具。及时用 decide 区分用户与 Agent 决策，修复用 diagnose，核对证据后 finish。"
                      "只通过 GitHub PR 或 GitLab MR 合回，禁止本地合主线再推送。合并须明确授权，"
                      "用 pr-check 核实当前提交的 CI 和独立审核，平台合并后再核验远端。")
    elif event == "PreToolUse" and tool in ("Bash", "apply_patch") and isinstance(line, str):
        targets = patch_targets(line, cwd) if tool == "apply_patch" else write_targets(line, cwd)
        try:
            reason = write_denial(targets)
        except (OSError, ValueError, RuntimeError):
            reason = "无法核对写入目录或文档批准，请检查工作树、OVERVIEW.md 和 TECH.md。"
        if reason:
            output(event, reason, True)
        elif tool == "Bash":
            guard_git(event, line, cwd)
    elif event == "PostToolUse" and tool == "apply_patch" and enabled(cwd) and isinstance(line, str):
        result = payload.get("tool_response")
        if isinstance(result, dict) and result.get("success") is False:
            return
        paths = re.findall(r"(?m)^\*\*\* (?:Add File|Update File|Move to): (.+)$", line)
        if any(DEPS.search(path.strip()) for path in paths):
            output(event, "BB-Spec 检测到依赖或环境文件变更。核对实际差异、新技术授权、官方版本依据和锁文件。")


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        if isinstance(data, dict):
            main(data)
    except (OSError, ValueError, TypeError, RuntimeError):
        pass
