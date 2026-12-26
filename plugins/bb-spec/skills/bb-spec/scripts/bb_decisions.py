"""以需求 Markdown 为记录来源，按决定人、技术依据和缺陷原因追加事实。"""
import hashlib
import html
import re
from datetime import datetime, timezone
from pathlib import Path

import bb_documents as documents
from bb_git import names, required
from bb_records import clean, locked, name, save
from bb_workspace import checkouts, git, inside, safe

OWNERS = {"user": "用户决策", "agent": "Agent 决策"}
DECISION = "| 日期 (UTC) | 选择 | 理由 | 来源 | 未选方案及理由 | 技术细节 |"
DIAGNOSIS = "| 日期 (UTC) | 现象 | 根因 | 修复 | 回归证据 | 涉及文件 | 关联需求或提交 |"
QUESTION = "| 日期 (UTC) | 编号 | 阶段 | 问题 | 选项与影响 | 替代 |"
TECH_STAGES = ("technology", "algorithm", "contract")
STAGES = ("requirement", "interaction", *TECH_STAGES, "delivery", *documents.STAGES)


def files(ws, topic):
    folder = safe(safe(ws.docs / "prd") / name(topic))
    return safe(folder / "OVERVIEW.md"), safe(folder / "TECH.md")


def baseline_topics(directory):
    # 优先检查文档仓库的默认分支，兼容无远端和自定义默认分支的仓库。
    parent = next(p for p in (directory, *directory.parents) if p.is_dir())
    repo = git(parent, "rev-parse", "--show-toplevel")
    if not repo:
        return set()
    root = Path(repo)
    primary, _ = next(checkouts(repo), (root, None))
    refs = ["refs/remotes/origin/HEAD", "refs/heads/main", "refs/heads/master",
            git(primary, "symbolic-ref", "-q", "HEAD")]
    path = directory.relative_to(root).as_posix()
    topics = set()
    for ref in dict.fromkeys(filter(None, refs)):
        commit = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        if commit:
            entries = required(repo, "ls-tree", "-d", "--name-only", "-z", commit, "--",
                               ":(literal)" + path + "/")
            topics.update(Path(entry).name for entry in names(entries))
    return topics


def prose(text):
    """屏蔽围栏代码块，保留原始位置，避免把模板当成记录或将新行写进示例。"""
    visible, fence = [], None
    for line in text.splitlines(keepends=True):
        if not fence:
            match = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if not match:
                visible.append(line)
                continue
            fence = match[1]
        elif re.fullmatch(r" {0,3}" + re.escape(fence) + re.escape(fence[0]) + r"*\s*", line):
            fence = None
        visible.append(re.sub(r"[^\n]", " ", line))
    if fence:
        raise ValueError("需求中有未关闭的代码块，请核对原文")
    return "".join(visible)


def section(text, title):
    level = title.index(" ")
    starts = list(re.finditer(r"(?m)^" + re.escape(title) + r"[ \t]*$", text))
    if not starts:
        return None
    if len(starts) > 1:
        raise ValueError(f"发现重复标题 {title}，请核对需求原文")
    start = starts[0].end()
    stop = re.compile(r"(?m)^#{1," + str(level) + r"}[ \t]").search(text, start)
    return start, stop.start() if stop else len(text)


def table(text, owner):
    heading = "### " + OWNERS[owner] if owner in OWNERS else "## 缺陷复盘"
    header = DECISION if owner in OWNERS else DIAGNOSIS
    if owner == "question":
        heading, header = "## 确认事项", QUESTION
    area = section(text, heading)
    rows = []
    if area:
        start, end = area
        lines = text[start:end].splitlines()
        if header not in lines:
            if owner == "question" and any(line.startswith("| 日期 (UTC)") for line in lines):
                raise ValueError("确认事项表头已变化，请核对原文")
            return rows, area, heading, header
        index = lines.index(header)
        if index + 1 == len(lines) or not lines[index + 1].startswith("|---"):
            raise ValueError(f"{heading} 表头不完整，请先核对")
        for line in lines[index + 2:]:
            if not line.startswith("|"):
                break
            parts = [v.strip() for v in line.split("|")[1:-1]]
            if (len(parts) != header.count("|") - 1 or not all(parts) or not line.endswith("|")
                    or not re.fullmatch(r"\d{4}-\d\d-\d\d", parts[0])):
                raise ValueError(f"{heading} 表格不完整，请核对原文")
            rows.append(parts)
    return rows, area, heading, header


def ledger(text):
    """问题只追加，用户决策引用问题编号。改选时另开编号，保留旧问答。"""
    questions, replaced, answered, latest = {}, set(), {}, {}
    for _, key, stage, question, options, old in table(text, "question")[0]:
        if name(key) in questions or stage not in STAGES:
            raise ValueError(f"确认项编号重复或阶段无效 {key}")
        item = documents.parse_question(stage, html.unescape(question))
        stage = item["stage"]
        if old != "—":
            if old not in questions or old in replaced or questions[old]["stage"] != stage:
                raise ValueError(f"无法确认 {key} 的替代关系，请核对 {old}")
            replaced.add(old)
        questions[key] = {**item, "options": html.unescape(options), "supersedes": None if old == "—" else old}
        if stage in documents.STAGES:
            if latest.get(stage) != questions[key]["supersedes"]:
                raise ValueError(f"文档确认 {key} 须接续同一份文档的最近一次提问")
            latest[stage] = key
    for row in table(text, "user")[0]:
        match = re.match(r"^〔答复 ([\w.-]+)〕 ", row[3])
        if not match:
            continue
        key = match[1]
        if key not in questions or key in answered or row[1] == "无新增决策":
            raise ValueError(f"请核对确认项 {key} 与对应的用户答复")
        if questions[key]["stage"] in TECH_STAGES and not re.fullmatch(
                r"\[详见\]\(TECH.md#bb-[0-9a-f]+\)", row[-1]):
            raise ValueError(f"确认项 {key} 需要 --tech 把技术选择和依据写进 TECH.md")
        answered[key] = None
        if questions[key]["stage"] in documents.STAGES:
            answered[key] = documents.parse_answer(questions[key], row[3][match.end():])
    pending = {k: v for k, v in questions.items() if k not in replaced and k not in answered}
    return questions, answered, pending


def requirement_body(raw, visible):
    """只去掉本工具维护的标题和表格。正文、围栏示例和表格后的补充仍参与版本核对。"""
    spans = [m.span() for m in re.finditer(
        r"(?m)^(?:## (?:决策记录|确认事项|缺陷复盘)|### (?:用户决策|Agent 决策))[ \t]*\n?", visible)]
    for owner in (*OWNERS, "diagnosis", "question"):
        rows, area, _, header = table(visible, owner)
        if not area:
            continue
        start, end = area
        match = re.compile("^" + re.escape(header) + "$", re.M).search(visible, start, end)
        if match:
            lines = visible[match.start():end].splitlines(keepends=True)
            spans.append((match.start(), match.start() + sum(map(len, lines[:len(rows) + 2]))))
    for start, end in sorted(spans, reverse=True):
        raw = raw[:start].rstrip("\n") + "\n\n" + raw[end:].lstrip("\n")
    return raw.strip("\n")


def tech_key(owner, values, detail):
    return "bb-" + hashlib.sha256("\0".join([owner, *values, detail]).encode()).hexdigest()[:16]


def stack_body(raw, records):
    """只有与决策表一致的完整追溯块免于重审，手改技术说明仍会引起版本变化。"""
    visible = prose(raw)
    blocks = re.finditer(r'(?m)^<a id="(bb-[0-9a-f]{16})"></a>\n## (.+)\n\n(.+)\n\n(.+)$', visible)
    spans = []
    for match in blocks:
        if match[1] not in records:
            continue
        owner, values = records[match[1]]
        if (match[2] == values[0] and match[3] == f"{OWNERS[owner]} · {values[2]}"
                and tech_key(owner, values, match[4]) == match[1]):
            spans.append(match.span())
    for start, end in reversed(spans):
        raw = raw[:start] + raw[end:]
    return raw.strip("\n")


def insert(text, owner, values):
    visible = prose(text)
    if owner in OWNERS and not section(visible, "## 决策记录"):
        text = text.rstrip("\n") + "\n\n## 决策记录\n"
        visible = prose(text)
    rows, area, heading, header = table(visible, owner)
    if any(row[1:] == values for row in rows):
        return text
    if not area:
        pos = section(visible, "## 决策记录")[1] if owner in OWNERS else len(text)
        if owner == "user" and section(visible, "### Agent 决策"):
            pos = visible.index("### Agent 决策")
        text = text[:pos].rstrip("\n") + "\n\n" + heading + "\n\n" + text[pos:]
        visible = prose(text)
        area = section(visible, heading)
    start, end = area
    part = visible[start:end]
    date = datetime.now(timezone.utc).date().isoformat()
    row = "| " + " | ".join([date, *values]) + " |\n"
    if header in part:
        position = part.index(header) + len(header)
        lines = part[position:].splitlines(keepends=True)
        if len(lines) < 2 or not lines[1].startswith("|---"):
            raise ValueError(f"{heading} 表头不完整，请先核对")
        position += len(lines[0]) + len(lines[1])
        for line in lines[2:]:
            if not line.startswith("|"):
                break
            position += len(line)
        pos = start + position
        return text[:pos].rstrip("\n") + "\n" + row + text[pos:]
    sep = "|---" * (header.count("|") - 1) + "|"
    suffix = "\n" + text[end:] if text[end:] else ""
    return text[:end].rstrip("\n") + f"\n\n{header}\n{sep}\n{row}" + suffix


def inspect(ws, topic, fix=False):
    path, tech = files(ws, topic)
    raw = path.read_text(encoding="utf-8") if path.is_file() else ""
    text = prose(raw)
    questions, answered, pending = ledger(text)
    records = {}
    result = {"path": str(path), "missing": [], "pending": pending}
    details = tech.read_text(encoding="utf-8") if tech.is_file() else ""
    for owner in OWNERS:
        rows = table(text, owner)[0]
        # 文档批准独立核对，不能代替对本次业务决策的梳理。
        result[owner] = len(rows) - (sum(v is not None for v in answered.values()) if owner == "user" else 0)
        if not result[owner]:
            result["missing"].append(owner)
        for row in rows:
            link = re.fullmatch(r"\[详见\]\(TECH.md#(bb-[0-9a-f]+)\)", row[-1])
            if link:
                records[link[1]] = owner, row[1:-1]
                if f'<a id="{link[1]}"></a>' not in details and "TECH.md" not in result["missing"]:
                    result["missing"].append("TECH.md")
    result["diagnoses"] = len(table(text, "diagnosis")[0])
    if fix and not result["diagnoses"]:
        result["missing"].append("diagnose")
    result["documents"] = documents.status(
        topic, (path, tech), (requirement_body(raw, text), stack_body(details, records)), questions, answered)
    result["missing"].extend("待确认 " + key for key in result["pending"])
    return result


def cell(value):
    return html.escape(clean(value), quote=False).replace("|", "&#124;")


def record(ws, args, goal=None, fix=False):
    path, tech = files(ws, args.topic)
    if args.topic in baseline_topics(path.parent.parent):
        raise ValueError(f"基线已有需求 {args.topic}，保留历史，用新主题关联原需求")
    detail = None
    if args.command == "ask":
        owner = "question"
        values = [name(args.key), args.stage, cell(args.question), cell(args.options),
                  name(args.supersedes) if args.supersedes else "—"]
    elif args.command == "decide":
        if bool(args.choice) == args.none or (args.none and (args.tech or args.against)):
            raise ValueError("填写具体决定，或仅在确实没有新增决策时用 --none 并说明依据")
        owner = args.owner
        values = [cell(args.choice or "无新增决策"), cell(args.why), cell(args.source),
                  cell(args.against) if args.against else "—"]
        if values[2].startswith("〔答复 "):
            raise ValueError("答复编号由 --resolves 指定")
        if args.resolves:
            if args.none or owner != "user":
                raise ValueError("只有明确的用户答复才能解决待确认项")
            name(args.resolves)
        elif args.verdict:
            raise ValueError("--verdict 需要对应的 --resolves 文档确认编号")
        if args.tech:
            detail = cell(args.tech)
    else:
        owner = "diagnosis"
        for item in args.file:
            inside(ws.root, item)
        values = [cell(s) for s in (args.symptom, args.cause, args.fix, args.proof,
                                    "、".join(args.file), args.origin)]
    path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path.parent):
        before = path.read_text(encoding="utf-8") if path.exists() else f"# {cell(goal or args.topic)}\n"
        if owner == "question":
            if args.stage in documents.STAGES:
                documents.bind(args, values, inspect(ws, args.topic))
            elif documents.REVISION.fullmatch(values[2]):
                raise ValueError("文档版本由审阅阶段自动登记")
        if owner in OWNERS:
            if args.resolves:
                documents.bind(args, values, inspect(ws, args.topic))
                values[2] = f"〔答复 {args.resolves}〕 " + values[2]
            if detail:
                key = tech_key(owner, values, detail)
                values.append(f"[详见](TECH.md#{key})")
            else:
                values.append("—")
        text = insert(before, owner, values)
        ledger(prose(text))
        if detail:
            body = tech.read_text(encoding="utf-8") if tech.exists() else "# 技术决策\n"
            anchor = f'<a id="{key}"></a>'
            if anchor not in body:
                save(tech, body.rstrip("\n") + f"\n\n{anchor}\n## {values[0]}\n\n"
                     f"{OWNERS[owner]} · {values[2]}\n\n{detail}\n")
        if text != before:
            save(path, text)
        return {"changed": text != before, **inspect(ws, args.topic, fix)}
