"""只读追溯需求、技术取舍、代码变更和缺陷原因，不建立跨项目索引。"""
import re
from pathlib import Path

from bb_git import names, required, requirements
from bb_decisions import inspect
from bb_progress import HEADER, replay
from bb_records import clean
from bb_workspace import Workspace, checkouts, git, inside, safe


def file_history(ws, args, warnings):
    target = inside(ws.root, args.file)
    if target.is_dir():
        raise ValueError("请指定文件")
    selector = None
    if args.lines is not None:
        match = re.fullmatch(r"([1-9]\d*),([1-9]\d*)", args.lines)
        if not match or int(match[1]) > int(match[2]):
            raise ValueError("需要起止行号，例如 --lines 3,9")
        selector = args.lines
    if args.function is not None:
        if not re.fullmatch(r"[\w.]+", args.function):
            raise ValueError("请指定函数名，复杂名称用 --lines 指定行号")
        selector = ":" + re.escape(args.function)
    directory = next(p for p in target.parents if p.is_dir())
    repo = git(directory, "rev-parse", "--show-toplevel")
    if not repo or not git(repo, "rev-parse", "--verify", "HEAD"):
        warnings.append("没有可读的提交历史，仅查本地需求和验证记录")
        return []
    path = target.relative_to(repo).as_posix()
    if selector:
        data = log(repo, args.limit, "-L", selector + ":" + path)
        if data:
            return data
        warnings.append("未能定位指定函数或行，以下为文件历史。请核对行号后再判断原因")
    result = log(repo, args.limit, "--follow", "--", ":(literal)" + path)
    if result is None:
        warnings.append("文件历史查询失败，请核对 Git 版本、路径和当前仓库")
    return result or []


def log(repo, limit, *filters):
    data = git(repo, "log", "--no-patch", "--format=%H%x00%B%x00", "-n", str(limit), *filters)
    if data is None:
        return None
    rows = data.split("\0")
    result = []
    for commit, message in zip(rows[::2], rows[1::2]):
        commit = commit.strip()
        changed = required(repo, "diff-tree", "--root", "-r", "--no-commit-id",
                           "--name-only", "-z", commit)
        result.append({"commit": commit, "message": message.strip()[:1400],
                       "topics": sorted(requirements(message)), "files": sorted(names(changed))[:60]})
    return result


def sources(ws, warnings):
    yield ws, "current"
    if not ws.repo or Path(ws.repo) != ws.root:
        return
    common = (ws.root / required(ws.repo, "rev-parse", "--git-common-dir")).resolve()
    for tree, _ in checkouts(ws.repo):
        if tree == ws.root or not tree.is_dir():
            continue
        try:
            if (safe(tree).resolve() != tree or git(tree, "rev-parse", "--show-toplevel") != str(tree)
                    or (tree / required(tree, "rev-parse", "--git-common-dir")).resolve() != common):
                warnings.append(f"跳过未核实的工作树 {tree}")
                continue
            yield Workspace(tree), "other_worktree"
        except (ValueError, OSError) as exc:
            warnings.append(f"跳过工作树 {tree}，{exc}")


def bound(ws, topic, filename):
    progress = safe(safe(ws.plans / topic) / "PROGRESS.md")
    if not progress.is_file():
        return False
    text = progress.read_text(encoding="utf-8")
    if not text.startswith(HEADER):
        return False
    state = replay(text, ws.branch)
    return any(filename in step.get("files", {}) for step in state["steps"].values())


def excerpts(path, text, term):
    """保留原文、决定人标题和行号，供后续会话核实。"""
    section, owner = "", ""
    hits, reasons = [], []
    questions, answers, matches = {}, {}, set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith("## "):
            section, owner = line[3:], ""
        if line.startswith("### "):
            owner = line[4:]
        if not line or line.startswith(("#", "|---", "| 日期", "<!--", "<a id")):
            continue
        item = {"file": path.name, "line": number, "section": owner or section, "text": line[:420]}
        matched = term in line.casefold()
        if section == "确认事项" and line.startswith("|"):
            fields = [s.strip() for s in line.split("|")[1:-1]]
            if len(fields) == 6:
                key = fields[1]
                questions[key] = (fields[-1], item)
                if matched:
                    matches.add(key)
        if owner == "用户决策" and (answer := re.search(r"〔答复 ([\w.-]+)〕 ", line)):
            answers[answer[1]] = item
            if matched:
                matches.add(answer[1])
        if matched:
            hits.append(item)
        elif path.name == "TECH.md" or section in ("决策记录", "缺陷复盘", "非目标", "确认事项"):
            reasons.append(item)
    # 确认项按追加顺序排列。旧问题的关键词可能未出现在后来的答复里。
    related = []
    for key, (previous, question) in questions.items():
        if previous in matches:
            matches.add(key)
        if key in matches:
            related.append(question)
            if key in answers:
                related.append(answers[key])
    if related:
        hits = list(reversed(related)) + [item for item in hits if item not in related]
    return hits, reasons


def scan(ws, scope, args, term, tags, seen, warnings):
    root = safe(ws.docs / "prd")
    if not root.is_dir():
        return
    for folder in sorted(root.iterdir(), reverse=True):
        if folder.is_symlink() or not folder.is_dir():
            continue
        overview = safe(folder / "OVERVIEW.md")
        if not overview.is_file():
            continue
        topic = folder.name
        hits, reasons, feature, questions, documents = [], [], False, {}, None
        for path in sorted(folder.glob("*.md")):
            if path.is_symlink() or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            if path == overview:
                feature = any(term in line.casefold() for line in text.splitlines()
                              if line.startswith("features:"))
                if "## 确认事项" in text:
                    try:
                        info = inspect(ws, topic)
                        questions, documents = info["pending"], info["documents"]
                    except ValueError as error:
                        warnings.append(f"{topic} 确认事项无法核对，{error}")
            found, context = excerpts(path, text, term)
            hits.extend(found)
            reasons.extend(context)
        match = topic in tags or feature or term in topic.casefold() or bool(hits)
        if not match and args.file:
            try:
                match = bound(ws, topic, Path(args.file).as_posix())
            except (ValueError, OSError) as error:
                warnings.append(f"{topic} 进度无法核对，{error}")
        if not match and (not args.keyword or scope != "current"):
            continue
        # 每类保留一条依据，长用户决策表不能挤掉 Agent 的判断或缺陷根因。
        samples = {}
        for item in reasons:
            category = "TECH" if item["file"] == "TECH.md" else item["section"]
            samples[category] = item
        evidence = hits[:4]
        evidence.extend(item for item in list(samples.values())[:6] if item not in evidence)
        evidence.extend(item for item in reasons if len(evidence) < 10 and item not in evidence)
        revisions = tuple(documents[k]["revision"] for k in ("requirements", "stack")) if documents else ()
        identity = (topic, str(evidence), str(questions), revisions)
        if identity in seen:
            continue
        seen.add(identity)
        rank = 0 if topic in tags or feature or term == topic.casefold() else (1 if match else 2)
        yield rank, {"topic": topic, "path": str(overview), "scope": scope, "branch": ws.branch,
                     "evidence": evidence, "pending": questions, "documents": documents}


def recall(ws, args):
    if not 1 <= args.limit <= 20:
        raise ValueError("--limit 范围为 1 到 20")
    if not args.file and not args.keyword:
        raise ValueError("请提供非空关键词或文件路径")
    if not args.file and (args.lines is not None or args.function is not None):
        raise ValueError("--function 和 --lines 需配合 --file 使用")
    term = (inside(ws.root, args.file).relative_to(ws.root).as_posix()
            if args.file else clean(args.keyword))
    warnings, results, seen = [], [], set()
    commits = file_history(ws, args, warnings) if args.file else []
    tags = {t for c in commits for t in c["topics"]}
    for workspace, scope in sources(ws, warnings):
        results.extend(scan(workspace, scope, args, term.casefold(), tags, seen, warnings))
    results.sort(key=lambda pair: pair[0])
    docs = [item for rank, item in results if rank < 2]
    if args.keyword and ws.repo and git(ws.repo, "rev-parse", "--verify", "HEAD"):
        filters = ["--grep=" + term] + ["--grep=" + d["topic"] for d in docs[:args.limit]
                                         if d["scope"] == "current"]
        commits = log(ws.repo, args.limit, "--fixed-strings", "-i", *filters)
        if commits is None:
            warnings.append("无法按关键词查询 Git 历史，请核对当前仓库")
            commits = []
        tags = {t for c in commits for t in c["topics"]}
        docs.extend(item for rank, item in results if rank == 2 and item["topic"] in tags)
    return {"root": str(ws.root), "documents": docs[:args.limit], "total_documents": len(docs),
            "commits": commits, "unresolved": sorted(tags - {d["topic"] for d in docs
                                                             if d["scope"] == "current"}),
            "warnings": warnings}
