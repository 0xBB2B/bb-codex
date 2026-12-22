#!/usr/bin/env python3
"""BB-Spec 的本地工具。只读写规范与进度，不执行项目中的命令。"""
import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bb_workspace import Workspace
from bb_rules import Catalog
from bb_progress import EVENTS, tasks, update
from bb_git import pr_status, quiz_diff, trace
from bb_cases import check_cases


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
    start = commands.add_parser("start", help="用明确目标和执行步骤创建断点")
    start.add_argument("topic")
    start.add_argument("--goal", required=True)
    start.add_argument("--step", action="append", required=True)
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
    history = commands.add_parser("trace", help="区分本分支新增、历史需求和未提交草案")
    history.add_argument("base")
    history.add_argument("--docs-base", help="文档仓库的基线，默认同代码仓库")
    quiz = commands.add_parser("quiz-diff", help="比较分支上已提交的文件与上次出题快照")
    quiz.add_argument("base")
    quiz.add_argument("--save", action="store_true", help="在比较后保存本次快照")
    pr = commands.add_parser("pr-status", help="从标准输入读取合并请求 JSON，离线判断当前状态与阻塞原因")
    pr.add_argument("platform", choices=["github", "gitlab"])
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
    if args.command in ("start", "mark", "finish"):
        return update(ws, args)
    if args.command == "trace":
        return trace(ws, args.base, args.docs_base)
    if args.command == "quiz-diff":
        return quiz_diff(ws, args.base, args.save)
    if args.command == "cases":
        return check_cases(ws, args.kind, args.files, args.show)
    catalog = Catalog(ws)
    if args.command == "status":
        return {**ws.describe(), "tasks": tasks(ws, args.topic, args.all), **catalog.summary()}
    if args.command == "check":
        return catalog.summary()
    return catalog.select(args.file, args.tag, args.pack, args.show)


if __name__ == "__main__":
    try:
        print(json.dumps(run(parser().parse_args()), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        print("bb-spec:", error, file=sys.stderr)
        sys.exit(2)
