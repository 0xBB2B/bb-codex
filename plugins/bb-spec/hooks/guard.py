"""Codex 生命周期钩子。仅在 BB-Spec 项目中提供固定文本的提示或拒绝。"""
import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/bb-spec/scripts"))
from bb_workspace import git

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
    lex = shlex.shlex(line, posix=True, punctuation_chars=";&|()\n")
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
        elif program in {"git", "git.exe"}:
            target = cwd
            while words and words[0].startswith("-"):
                flag = words.pop(0)
                if flag in ("-C", "--work-tree") and words:
                    target = (target / words.pop(0)).resolve()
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


def guard_git(event, line, cwd):
    if "git" not in line:
        return
    reminder = ""
    switched = set()
    for target, action, args in git_commands(line, cwd):
        if action not in {"commit", "push", "merge", "rebase", "worktree", "switch", "checkout"}:
            continue
        if not enabled(target):
            continue
        if action == "switch" or (action == "checkout" and "--" not in args[:-1]):
            switched.add(git(target, "rev-parse", "--show-toplevel") or target)
        if action == "commit":
            if preview_commit(args):
                continue
            if switched and (git(target, "rev-parse", "--show-toplevel") or target) in switched:
                output(event, "请分开执行切换分支和提交，先核对切换后的实际分支。", True)
                return
            branch = git(target, "symbolic-ref", "--quiet", "--short", "HEAD")
            default = git(target, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
            if branch in ("main", "master") or (branch and default == f"origin/{branch}"):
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
    line = inputs.get("command", "") if isinstance(inputs, dict) else ""
    if event == "SessionStart" and enabled(cwd):
        output(event, "本项目使用 BB-Spec。开发或续作时读 $bb-spec:bb-spec 并运行其 status，核对分支、目标、断点和当前改动。"
                      "用户仅提问时保持只读，完成前检查未验证项与后台任务。")
    elif event == "PreToolUse" and tool == "Bash" and isinstance(line, str):
        guard_git(event, line, cwd)
    elif event == "PostToolUse" and tool == "apply_patch" and enabled(cwd):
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
