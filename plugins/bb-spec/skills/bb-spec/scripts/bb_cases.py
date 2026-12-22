"""读取测试用例中的 JSON，验证布局和依赖，不执行任何动作。"""
import json
import re
from heapq import heapify, heappop, heappush

from bb_workspace import inside

ACTIONS = {
    "api": {"request", "expect", "extract", "advanceTime", "resetTime", "expireEntity",
            "triggerJob", "seed", "cleanup", "waitFor", "sleep"},
    "webview": {"navigate", "click", "fill", "fillForm", "hover", "press", "select", "waitFor",
                "assertVisible", "assertText", "assertUrl", "assertConsoleNoError", "screenshot", "evaluate"}
}


def load_case(path, kind, folder):
    parts = path.relative_to(folder).parts
    if len(parts) != 3 or path.suffix != ".md":
        raise ValueError(f"用例应放在 服务/类别/用例名.md 目录下 {path}")
    body = path.read_text(encoding="utf-8-sig")
    pieces = re.split(r"(?m)^##\s+测试流程[^\n]*\n", body)
    if len(pieces) != 2:
        raise ValueError("需要一节 测试流程")
    section = re.split(r"(?m)^## ", pieces[1], maxsplit=1)[0]
    blocks = re.findall(r"(?ms)^```json[ \t]*\n(.*?)\n```[ \t]*$", section)
    if len(blocks) != 1:
        raise ValueError("测试流程中需要一个 JSON 代码块")
    case = json.loads(blocks[0])
    service_key = "scope" if kind == "api" else "target"
    if (not isinstance(case, dict) or case.get(service_key) != parts[0]
            or case.get("category") != parts[1] or case.get("id") != path.stem
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path.stem)):
        raise ValueError("用例服务、类别或编号与路径不符")
    deps = case.get("dependsOn", [])
    if not isinstance(deps, list) or not all(isinstance(k, str) for k in deps) or len(deps) != len(set(deps)):
        raise ValueError("dependsOn 应为无重复的用例名列表")
    for phase in ("setup", "steps", "teardown"):
        seq = case.get(phase, [])
        if not isinstance(seq, list) or (phase == "steps" and not seq):
            raise ValueError(f"{phase} 格式有误或缺少用例步骤")
        for index, step in enumerate(seq, 1):
            action = step.get("action") if isinstance(step, dict) else None
            if not isinstance(action, str) or action not in ACTIONS[kind]:
                raise ValueError(f"{phase} 第 {index} 步的动作无效")
            if action == "sleep":
                value = re.fullmatch(r"(\d+)(ms|s)", str(step.get("duration", "")))
                if not value or int(value[1]) * (1000 if value[2] == "s" else 1) > 5000:
                    raise ValueError("sleep 需要不超过 5 秒的整数秒或毫秒")
            if action == "cleanup" and (not isinstance(step.get("filter"), dict) or not step["filter"]):
                raise ValueError("禁止空条件清理")
            if action == "expect" and not {"status", "headers", "jsonPath", "bodyContains"}.intersection(step):
                raise ValueError("expect 缺少断言")
    if kind == "api":
        before = case.get("setup", []) + case["steps"]
        if any(step["action"] == "advanceTime" for step in before) and not any(
                step["action"] == "resetTime" for step in case.get("teardown", [])):
            raise ValueError("推进时钟后需要在 teardown 中复位")
    return case


def order_cases(cases):
    position = {key: i for i, key in enumerate(cases)}
    children = {key: [] for key in cases}
    required = {}
    for key, case in cases.items():
        deps = case.get("dependsOn", [])
        required[key] = len(deps)
        for parent in deps:
            if parent not in cases:
                raise ValueError(f"用例 {key} 缺少前置用例 {parent}")
            children[parent].append(key)
    ready = [(position[key], key) for key in cases if not required[key]]
    heapify(ready)
    order = []
    while ready:
        _, key = heappop(ready)
        order.append(key)
        for child in children[key]:
            required[child] -= 1
            if not required[child]:
                heappush(ready, (position[child], child))
    if len(order) != len(cases):
        raise ValueError(f"循环依赖影响的用例 {sorted(set(cases) - set(order))}")
    return order


def check_cases(ws, kind, files, show):
    folder = inside(ws.docs, "test/" + kind)
    paths = files or sorted(p.relative_to(folder).as_posix() for p in folder.glob("*/*/*.md"))
    if not paths:
        raise ValueError(f"没有找到用例 {folder}")
    cases = {}
    for item in paths:
        path = inside(folder, item)
        try:
            case = load_case(path, kind, folder)
        except ValueError as error:
            raise ValueError(f"{item}，{error}") from error
        key = case["id"]
        if key in cases:
            raise ValueError(f"用例编号重复 {key}")
        cases[key] = case
    order = order_cases(cases)
    result = {"kind": kind, "count": len(order), "order": order}
    if show:
        result["cases"] = [cases[k] for k in order]
    return result
