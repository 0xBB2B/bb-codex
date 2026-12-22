"""可重放的进度记录。每次只追加已经发生的事实，状态由记录推导。"""
import hashlib
import html
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from bb_workspace import inside, safe

HEADER = """# BB-Spec 任务进度
<!-- bb-spec:progress:1 -->

| 时间 (UTC) | 步骤 | 事件 | 证据或说明 |
|---|---|---|---|
"""
PHASES = {"red": {"pending"}, "baseline": {"pending"},
          "green": {"red", "baseline"}, "review": {"green"}}
EVENTS = (*PHASES, "add", "note", "fail", "blocked", "resume", "reopen")


def name(value):
    if not re.fullmatch(r"[^\W_][\w.-]{0,99}", value) or value.endswith("."):
        raise ValueError(f"无效的主题或步骤名 {value!r}，请用文字、数字、点、短横线或下划线")
    return value


def clean(value):
    line = " ".join(value.splitlines()).strip()
    if not line or "\0" in line:
        raise ValueError("请填写目标、实际证据或原因")
    return line


def row(step, event, text):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    body = html.escape(clean(text), quote=False).replace("|", "&#124;")
    return f"| {now} | {step} | {event} | {body} |\n"


@contextmanager
def locked(directory):
    # 目录锁由操作系统在进程退出时释放，替换进度文件不会换掉锁。
    if os.name == "nt":
        import msvcrt
        with safe(directory / ".bb-spec.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            yield
    else:
        import fcntl
        fd = os.open(directory, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def advance(steps, key, event, detail):
    if event == "add":
        if key in steps:
            raise ValueError(f"步骤已存在 {key}")
        steps[key] = {"phase": "pending", "failures": 0, "blocked": False, "last": detail}
        return
    if key not in steps:
        raise ValueError(f"未知步骤 {key}")
    step = steps[key]
    phase = step["phase"]
    if event == "files" and phase == "green" and "files" not in step:
        files = json.loads(detail)
        if not isinstance(files, dict) or not files or not all(
                isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in files.values()):
            raise ValueError(f"{key} 文件记录损坏")
        step["files"] = files
        return
    if event == "note":
        pass
    elif event == "resume" and step["blocked"]:
        step.update(blocked=False, failures=0)
    elif step["blocked"]:
        raise ValueError(f"{key} 已阻塞，复核原因后用 resume 说明新证据或方案")
    elif event == "reopen" and phase != "pending":
        step.update(phase="pending", failures=0)
        step.pop("files", None)
    elif phase in PHASES.get(event, set()):
        step.update(phase=event, failures=0)
    elif event == "fail" and phase != "review":
        step["failures"] += 1
        if step["failures"] >= 3:
            step["blocked"] = True
    elif event == "blocked":
        step["blocked"] = True
    else:
        raise ValueError(f"{key} 当前阶段为 {phase}，不能记录 {event}")
    step["last"] = detail


def replay(text, branch):
    if not text.startswith(HEADER) or not text.endswith("\n"):
        raise ValueError("进度文件格式不完整或属于旧版，请核对原文，保留旧记录")
    steps, goal, start_branch, done = {}, None, None, False
    for number, line in enumerate(text[len(HEADER):].splitlines(), 1):
        parts = line.split("|")
        if len(parts) != 6 or parts[0] or parts[-1]:
            raise ValueError(f"进度记录第 {number} 行损坏")
        stamp, key, event, detail = [s.strip() for s in parts[1:-1]]
        detail = clean(html.unescape(detail))
        if not stamp or (done and event != "reopen"):
            raise ValueError("任务已结束或记录有误，如需返工请用 reopen")
        if number == 1 and event == "goal" and key == "-":
            goal = detail
        elif number == 2 and event == "branch" and key == "-":
            start_branch = detail
        elif event == "finish" and key == "-":
            if not steps or any(s["phase"] != "review" or s["blocked"] for s in steps.values()):
                raise ValueError("仍有未复核或受阻的步骤，不能结束")
            done = True
        else:
            advance(steps, name(key), event, detail)
            done = False
    if not steps or goal is None:
        raise ValueError("进度文件缺少目标或步骤")
    todo = [k for k, s in steps.items() if s["phase"] != "review" or s["blocked"]]
    ready = [k for k in todo if not steps[k]["blocked"]]
    next_step = ready[0] if ready else (None if todo or done else "finish")
    state = "done" if done else ("blocked" if todo and not ready else "active")
    if start_branch is not None and start_branch != branch and not done:
        state, next_step = "other-branch", None
    return {"goal": goal, "state": state, "branch": start_branch, "next": next_step, "steps": steps}


def fingerprint(path):
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_files(ws, state):
    for key, step in state["steps"].items():
        files = step.pop("files", {})
        if not files or state["state"] in ("done", "other-branch"):
            continue
        changed = []
        for item, saved in files.items():
            try:
                current = fingerprint(inside(ws.root, item))
            except (OSError, ValueError):
                current = None
            if current != saved:
                changed.append(item)
        if changed:
            step["changed"] = changed
            if state["state"] == "active" and not step["blocked"]:
                state.update(state="stale", next=key)


def summary(ws, path, text):
    data = {"topic": path.parent.name, "path": str(path)}
    if text.startswith(HEADER):
        data.update(replay(text, ws.branch))
        check_files(ws, data)
    elif "<!-- bb-spec:progress:" in text:
        raise ValueError(f"未知或损坏的进度格式 {path}")
    else:
        rows = re.findall(r"(?m)^\s*\|\s*\d+\s*\|[^|]+\|\s*([^|]+?)\s*\|", text)
        data["state"] = "done" if rows and all(r == "done" for r in rows) else "legacy"
    return data


def location(ws, topic):
    return safe(safe(ws.plans / name(topic)) / "PROGRESS.md")


def tasks(ws, topic, include_done):
    if topic:
        paths = [location(ws, topic)]
    elif ws.plans.is_dir():
        paths = [safe(safe(p) / "PROGRESS.md") for p in sorted(ws.plans.iterdir())
                 if p.is_dir() and (p / "PROGRESS.md").is_file()]
    else:
        return []
    result = []
    for path in paths:
        info = summary(ws, path, path.read_text(encoding="utf-8"))
        if include_done or topic or info["state"] != "done":
            result.append(info)
    return result


def update(ws, args):
    path = location(ws, args.topic)
    if args.command == "start":
        data = HEADER + row("-", "goal", args.goal)
        if ws.branch:
            data += row("-", "branch", ws.branch)
        for key in args.step:
            data += row(name(key), "add", key)
        result = summary(ws, path, data)
        path.parent.mkdir(exist_ok=True, parents=True)
        with locked(path.parent):
            if path.exists():
                raise ValueError(f"主题已存在，先查看 status {args.topic}")
            save(path, data)
        return result

    with locked(path.parent):
        before = path.read_text(encoding="utf-8")
        state = replay(before, ws.branch)
        if state["branch"] and state["branch"] != ws.branch:
            raise ValueError(f"任务属于分支 {state['branch']}，请核对工作树")
        if args.command == "finish" or args.event == "review":
            check_files(ws, state)
            for key, step in state["steps"].items():
                if step.get("changed") and (args.command == "finish" or key == args.step):
                    raise ValueError(f"{key} 的验证文件已变化，请 reopen 后复验 {step['changed']}")
        if args.command == "finish":
            detail = f"回归 {clean(args.tests)} / 验收 {clean(args.acceptance)} / 文档 {clean(args.docs)}"
            new = row("-", "finish", detail)
        else:
            new = row(name(args.step), args.event, args.evidence)
            if args.file:
                if args.event != "green":
                    raise ValueError("仅 green 事件能绑定验证文件")
                files = {}
                for item in args.file:
                    source = inside(ws.root, item)
                    digest = fingerprint(source)
                    if digest is None or source == path:
                        raise ValueError(f"无法绑定此文件 {item}")
                    files[source.relative_to(ws.root).as_posix()] = digest
                new += row(args.step, "files", json.dumps(files, ensure_ascii=False, sort_keys=True))
        data = before + new
        result = summary(ws, path, data)
        save(path, data)
        return result
