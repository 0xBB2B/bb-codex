"""绑定审阅正文与用户答复。只比较版本，真实答复由主会话核实。"""
import hashlib
import re

STAGES = {"prd-review": "requirements", "tech-review": "stack"}
VERDICTS = {"approve": "通过", "revise": "需修改", "defer": "暂缓"}
REVISION = re.compile(r"^〔(prd-review|tech-review) 版本 ([0-9a-f]{64})〕 (.+)$")
ANSWER = re.compile(r"^〔(通过|需修改|暂缓) ([0-9a-f]{64})〕 (.+)$")


def is_document(path):
    return str(path).lower().endswith((".md", ".rst", ".adoc"))


def revision(topic, filename, body):
    # 仅标题、元数据、注释或互链不构成一份可确认的文档。内容完整性仍需人工审阅。
    substance = re.sub(r"\A---\n.*?\n---(?:\n|$)|<!--.*?-->", "", body, flags=re.S)
    substance = re.sub(r"(?m)^ {0,3}#{1,6}(?:[ \t]+.*)?$|^[ *#_]*第\s*\d+\s*版.*$", "", substance)
    substance = re.sub(r"\[[^\]\n]*\]\((?:\./)?(?:OVERVIEW|TECH)\.md\)", "", substance)
    if not re.search(r"\w", substance):
        return None
    return hashlib.sha256("\0".join((topic, filename, body.strip("\n"))).encode()).hexdigest()


def parse_question(stage, question):
    """旧版只认识原有阶段。两份开工条件共用 requirement 列，在问题前记录具体审阅类型。"""
    match = REVISION.fullmatch(question)
    if match and stage == "requirement":
        return {"stage": match[1], "revision": match[2], "question": match[3]}
    if stage in STAGES or any(question.startswith("〔" + key + " ") for key in STAGES):
        raise ValueError("文档确认缺少有效阶段或正文版本，请核对原始提问")
    return {"stage": stage, "question": question}


def parse_answer(item, source):
    match = ANSWER.fullmatch(source)
    if not match or match[2] != item["revision"]:
        raise ValueError("文档答复缺少明确结论、来源或对应版本，请核对原始答复")
    return {"通过": "approved", "需修改": "revise", "暂缓": "defer"}[match[1]]


def status(topic, paths, bodies, questions, answers):
    result = {}
    for (stage, field), path, body in zip(STAGES.items(), paths, bodies):
        current = revision(topic, path.name, body)
        key = next((k for k in reversed(questions) if questions[k]["stage"] == stage), None)
        state = "pending"
        if not current:
            state = "missing"
        elif key and questions[key]["revision"] != current:
            state = "stale"
        elif key and key in answers:
            state = answers[key]
        result[field] = {"path": str(path), "revision": current, "key": key, "status": state}
    result["ready"] = all(item["status"] == "approved" for item in result.values())
    return result


def require(docs, *, drafts=False):
    failures = []
    labels = {"missing": "缺少正文", "pending": "待确认", "stale": "正文已变更",
              "revise": "需修改", "defer": "暂缓"}
    for field in STAGES.values():
        item = docs[field]
        if item["status"] == "missing" or (not drafts and item["status"] != "approved"):
            failures.append(f"{item['path']}（{labels[item['status']]}）")
    if failures:
        raise ValueError("请先准备并请用户确认两份现行文档，" + "、".join(failures))


def bind(args, values, info):
    """在同一个目录锁下核对当前正文，拒绝错题和过期答复。"""
    docs = info["documents"]
    if args.command == "ask":
        require(docs, drafts=True)
        item = docs[STAGES[args.stage]]
        if args.key != item["key"] and args.supersedes != item["key"]:
            raise ValueError(f"改选或重审请指定 --supersedes {item['key']}")
        values[1] = "requirement"
        values[2] = f"〔{args.stage} 版本 {item['revision']}〕 " + values[2]
        return
    pending = info["pending"].get(args.resolves)
    if not pending:
        raise ValueError(f"没有待确认项 {args.resolves}，改选时请用 ask --supersedes 另记问题")
    if pending["stage"] not in STAGES:
        if args.verdict:
            raise ValueError("--verdict 只用于需求文档或技术栈文档确认")
        return
    item = docs[STAGES[pending["stage"]]]
    if not args.verdict:
        raise ValueError("文档答复必须用 --verdict 明确通过、修改或暂缓")
    if item["key"] != args.resolves or item["status"] != "pending":
        raise ValueError(f"{item['path']} 缺少原版正文或版本已变化，请重新展示并确认")
    values[2] = f"〔{VERDICTS[args.verdict]} {item['revision']}〕 " + values[2]
