#!/usr/bin/env python3
"""BB-Spec 的本地工具。管理开发规范、Git 工作树、需求与进度。"""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bb_workspace import Workspace
from bb_rules import Catalog
from bb_progress import EVENTS, tasks, update, validate_start
from bb_decisions import STAGES
from bb_documents import VERDICTS
from bb_git import pr_status, quiz_diff, trace
from bb_delivery import preflight
from bb_review import inspect_request
from bb_recall import recall
from bb_cases import check_cases
import bb_worktree as worktree


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--root", type=Path, help="明确指定工作区根，跳过向上查找")
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="接入项目，保留原有指引和路径配置")
    status = commands.add_parser("status", help="查看任务和规则目录")
    status.add_argument("topic", nargs="?")
    status.add_argument("--all", action="store_true", help="也列出已完成的主题")
    commands.add_parser("check", help="检查规范包和项目设置")
    rules = commands.add_parser("rules", help="选择适用规范")
    rules.add_argument("--file", action="append", default=[], help="相对工作区根的目标文件，可重复")
    rules.add_argument("--tag", action="append", default=[], help="从 status 返回的 tags 选取，例如 rest 或 authz")
    rules.add_argument("--pack", action="append", default=[], help="选择指定规范包全部启用的规则")
    rules.add_argument("--show", action="store_true", help="同时输出规则正文")
    tree = commands.add_parser("worktree", help="创建或找回独立 Git 工作树，后续操作使用返回的 root")
    tree.add_argument("topic")
    tree.add_argument("--base", help="新工作树的起点，默认取唯一远端的默认分支，无远端时取 HEAD")
    tree.add_argument("--repo", action="append", default=[], help="多仓工作区中的仓库相对路径，可重复")
    start = commands.add_parser("start", help="在独立工作树中用明确目标和执行步骤创建断点")
    start.add_argument("topic")
    start.add_argument("--goal", required=True)
    start.add_argument("--step", action="append", required=True)
    start.add_argument("--fix", action="store_true", help="缺陷修复，完成前须登记根因和回归证据")
    ask = commands.add_parser("ask", help="登记待确认项，由主会话另用 Codex 提问工具收集答复")
    ask.add_argument("topic")
    ask.add_argument("key", help="本需求内唯一的确认项编号")
    ask.add_argument("--stage", choices=STAGES, required=True)
    ask.add_argument("--question", required=True)
    ask.add_argument("--options", required=True, help="候选、利弊或需核对的范围")
    ask.add_argument("--supersedes", help="改选时填写被替代的原确认项编号")
    decide = commands.add_parser("decide", help="在需求中按决定人记录选择和理由")
    decide.add_argument("topic")
    decide.add_argument("owner", choices=("user", "agent"))
    decide.add_argument("choice", nargs="?")
    decide.add_argument("--none", action="store_true", help="经核对该方无新增决策，仍需说明依据")
    decide.add_argument("--why", required=True)
    decide.add_argument("--source", required=True, help="用户原话、选项答复或 Agent 判断的证据")
    decide.add_argument("--against", help="未选方案与否决原因")
    decide.add_argument("--tech", help="写入 TECH.md 的技术依据和细节")
    decide.add_argument("--resolves", help="本次用户答复对应的待确认项编号")
    decide.add_argument("--verdict", choices=VERDICTS, help="文档审阅的明确答复，通过、修改或暂缓")
    diagnose = commands.add_parser("diagnose", help="记录缺陷的发生条件、根因和回归证据")
    diagnose.add_argument("topic")
    for field in ("symptom", "cause", "fix", "proof", "origin"):
        diagnose.add_argument("--" + field, required=True)
    diagnose.add_argument("--file", action="append", required=True)
    mark = commands.add_parser("mark", help="记录单步证据、阻塞或变更")
    mark.add_argument("topic")
    mark.add_argument("step")
    mark.add_argument("event", choices=EVENTS)
    mark.add_argument("evidence")
    mark.add_argument("--file", action="append", default=[], help="green 时绑定已验证的源文件或测试，可重复")
    finish = commands.add_parser("finish", help="全部复核后登记最终验收结果")
    finish.add_argument("topic")
    for field in ("tests", "acceptance", "docs"):
        finish.add_argument("--" + field, required=True)
    context = commands.add_parser("recall", help="按功能、旧决策、缺陷、文件或行号查需求和提交依据")
    search = context.add_mutually_exclusive_group(required=True)
    search.add_argument("keyword", nargs="?", help="功能名、主题或要找的原文片段")
    search.add_argument("--file", help="工作区内的代码相对路径")
    location = context.add_mutually_exclusive_group()
    location.add_argument("--lines", help="按代码行追溯，例如 12,18")
    location.add_argument("--function", help="按函数名追溯")
    context.add_argument("--limit", type=int, default=6, help="需求和提交各自的条数上限，1 到 20")
    history = commands.add_parser("trace", help="区分本分支新增、历史需求和未提交草案")
    history.add_argument("base")
    history.add_argument("--docs-base", help="文档仓库的基线，默认同代码仓库")
    quiz = commands.add_parser("quiz-diff", help="比较分支上已提交的文件与上次出题快照")
    quiz.add_argument("base")
    quiz.add_argument("--save", action="store_true", help="在比较后保存本次快照")
    pr = commands.add_parser("pr-status", help="从标准输入读取合并请求 JSON，离线判断当前状态与阻塞原因")
    pr.add_argument("platform", choices=["github", "gitlab"])
    prep = commands.add_parser("preflight", help="只读检查推送前的工作树、提交及标准输入中的 PR/MR 正文")
    prep.add_argument("base", help="已更新的远端跟踪分支，例如 origin/main")
    prep.add_argument("--docs-base", help="独立文档仓库的基线")
    prep.add_argument("--title", required=True)
    prep.add_argument("--quiz", choices=("passed", "skipped", "no-points"), required=True)
    for command, help_text in (("pr-check", "只读核对平台的 CI、独立审核和最新提交"),
                               ("verify-merge", "核验平台已合并，远端基线包含提交与需求标记")):
        request = commands.add_parser(command, help=help_text)
        request.add_argument("platform", choices=("github", "gitlab"))
        request.add_argument("number", type=int, help="PR 编号或 MR 的 iid")
        request.add_argument("--repo", required=True, help="目标仓库，如 owner/repo")
        request.add_argument("--source-repo", help="叉仓来源，默认与目标相同")
        request.add_argument("--base", required=True, help="目标分支的短名")
        request.add_argument("--remote", default="origin", help="已获取目标分支的远端名")
        request.add_argument("--host", help="自建实例的域名")
        if command == "pr-check":
            request.add_argument("--check", action="append", default=[], help="必需检查名，可重复。GitHub 至少一项")
            request.add_argument("--docs-base", help="独立文档仓库的基线")
        else:
            request.add_argument("--requirement", required=True, action="append", help="预检中的需求名，可重复")
    cases = commands.add_parser("cases", help="校验并排序接口或网页用例，不执行")
    cases.add_argument("kind", choices=["api", "webview"])
    cases.add_argument("files", nargs="*", help="相对用例根的一个或多个文件路径")
    cases.add_argument("--show", action="store_true", help="输出排序后的完整用例")
    return root


def run(args):
    if args.command == "pr-status":
        return pr_status(args.platform, json.load(sys.stdin))
    ws = Workspace(args.root)
    if args.command == "init":
        return ws.init()
    if args.command == "worktree":
        return worktree.ensure(ws, args.topic, args.base, args.repo)
    if args.command in ("start", "mark", "finish", "ask", "decide", "diagnose"):
        if args.command == "start":
            validate_start(args)
            if worktree.kind(ws.repo) == "primary":
                tree = worktree.ensure(ws, args.topic)
                ws = Workspace(Path(tree["root"]))
        worktree.require_isolation(ws, args.topic)
        return {"root": str(ws.root), **update(ws, args)}
    if args.command == "trace":
        return trace(ws, args.base, args.docs_base)
    if args.command == "preflight":
        return preflight(ws, args.base, args.title, sys.stdin.read(), args.docs_base, args.quiz)
    if args.command in ("pr-check", "verify-merge"):
        return inspect_request(ws, args)
    if args.command == "recall":
        return recall(ws, args)
    if args.command == "quiz-diff":
        return quiz_diff(ws, args.base, args.save)
    if args.command == "cases":
        return check_cases(ws, args.kind, args.files, args.show)
    if args.command == "status":
        ws = worktree.lookup(ws, args.topic)
        return {**ws.describe(), "worktree": worktree.describe(ws),
                "tasks": tasks(ws, args.topic, args.all), **Catalog(ws).summary()}
    catalog = Catalog(ws)
    if args.command == "check":
        return catalog.summary()
    return catalog.select(args.file, args.tag, args.pack, args.show)


if __name__ == "__main__":
    try:
        print(json.dumps(run(parser().parse_args()), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        print("bb-spec:", error, file=sys.stderr)
        sys.exit(2)
