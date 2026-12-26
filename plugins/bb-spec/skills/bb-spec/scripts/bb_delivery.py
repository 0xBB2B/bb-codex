"""审查工作分支、本地验收证据和压缩合并说明。所有 Git 操作只读。"""
import re

import bb_decisions as decisions
import bb_progress as progress
import bb_documents as documents
from bb_git import main_branches, names, required, requirements, revisions, trace
from bb_workspace import git
from bb_worktree import kind

SECTIONS = ["背景", "需求", "方案", "结果", "测试", "规范"]
QUIZ = {"passed": "通过", "skipped": "跳过", "no-points": "无考点"}


def trailer(message):
    lines = message.strip().splitlines()
    tags = [s for s in lines if s.startswith("Requirement:")]
    if len(tags) != 1 or tags[0] != lines[-1] or not tags[0].split(":", 1)[1].strip():
        raise ValueError("需要在末尾单独一行写 Requirement: 需求目录，多个用逗号分隔")
    value = tags[0].split(":", 1)[1].strip()
    if value == "none":
        if not any(line.strip() for line in lines[1:-1]):
            raise ValueError("Requirement: none 须在正文说明原因")
        return set()
    parts = [v.strip() for v in re.split(r"[,，]", value)]
    if "none" in parts or not all(parts) or set(parts) != requirements(message):
        raise ValueError("Requirement 目录名或分隔符无效")
    return set(parts)


def description(title, body, topics, quiz=None):
    if not title.strip() or len(title) > 70 or len(title.splitlines()) != 1:
        raise ValueError("PR/MR 标题须单行且在 70 字以内")
    if len(body.splitlines()) > 50:
        raise ValueError("PR/MR 正文超过 50 行")
    if trailer(body) != topics:
        raise ValueError(f"PR/MR 末尾 Requirement 应覆盖全部关联需求 {sorted(topics)}")
    sections = re.split(r"(?m)^##[ \t]+([^\n]+)$", body.rsplit("Requirement:", 1)[0])
    if sections[1::2] != SECTIONS or not all(s.strip() for s in sections[2::2]):
        raise ValueError("正文须按顺序写六个非空二级标题，背景、需求、方案、结果、测试、规范")
    decisions = [QUIZ[quiz]] if quiz else QUIZ.values()
    if not any("理解检查" in line and any(choice in line for choice in decisions)
               for line in sections[-1].splitlines()):
        raise ValueError("在规范段列明理解检查结论与依据，需与实际选择一致")


def branch_pair(ws, base):
    if kind(ws.repo) != "linked" or not ws.branch or ws.branch in main_branches(ws.repo):
        raise ValueError("请在本任务的独立工作树和工作分支检查交付")
    remote, sep, target = base.partition("/")
    ref = "refs/remotes/" + base
    if not remote or not sep or target in ("", "HEAD", ws.branch) or git(
            ws.repo, "check-ref-format", ref) is None:
        raise ValueError("基线须是明确且与工作分支不同的远端跟踪分支，如 origin/main")
    return revisions(ws.repo, ref)


def local_evidence(ws, topic, development):
    path = progress.location(ws, topic)
    if not path.is_file():
        info = decisions.inspect(ws, topic)
        if development or any(info["documents"][field]["key"] for field in documents.STAGES.values()):
            documents.require(info["documents"])
        if info["pending"] or "TECH.md" in info["missing"]:
            raise ValueError(f"{topic} 的确认或技术依据不完整 {info['missing']}")
        return
    text = path.read_text(encoding="utf-8")
    state = progress.summary(ws, path, text)
    if "decisions" in state:
        documents.require(state["decisions"]["documents"])
    elif development:
        documents.require(decisions.inspect(ws, topic)["documents"])
    if state["state"] != "done":
        raise ValueError(f"{topic} 未完成本地验收，请核实后 finish")
    if "decisions" in state and state["decisions"]["missing"]:
        raise ValueError(f"{topic} 决策证据缺失 {state['decisions']['missing']}")
    if text.startswith(progress.HEADER):
        proof = progress.replay(text, ws.branch)
        progress.check_files(ws, proof, include_done=True)
        changed = [k for k, step in proof["steps"].items() if step.get("changed")]
        if changed:
            raise ValueError(f"{topic} 验证文件已变化，请 reopen 后复验 {changed}")


def preflight(ws, remote_ref, title, body, docs_base=None, quiz=None):
    base, head = branch_pair(ws, remote_ref)
    if required(ws.repo, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("工作树仍有未提交的改动，请先核对范围")
    if base == head or git(ws.repo, "merge-base", "--is-ancestor", base, head) is None:
        raise ValueError("没有待交付提交或工作分支未包含最新基线，请在工作树中核对")
    history = trace(ws, "refs/remotes/" + remote_ref, docs_base)
    for key in ("modified_frozen", "unknown", "drafts"):
        if history[key]:
            raise ValueError(f"请先核对 {key} {history[key]}")
    topics = set(history["new"] + history["merged"])
    messages = required(ws.repo, "log", "-z", "--format=%B", f"{base}..{head}")
    tagged = set()
    for message in messages.rstrip("\0").split("\0"):
        tagged.update(trailer(message))
    if tagged != topics:
        raise ValueError(f"工作提交的 Requirement 与关联需求不一致，请核对 {sorted(tagged ^ topics)}")
    changed = names(required(ws.repo, "diff", "--no-renames", "--name-only", "-z", base, head))
    development = any(not documents.is_document(path) for path in changed)
    for topic in history["new"]:
        local_evidence(ws, topic, development)
    description(title, body, topics, quiz)
    return {"branch": ws.branch, "head": head, "base": base, "requirements": sorted(topics),
            "quiz": quiz, "preflight": "passed"}
