"""按文件、模块标记和显式标签筛选 Markdown 规范。"""
import fnmatch
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from bb_workspace import SKILL, relative, safe

NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"


def read_json(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"字段重复 {key}")
            value[key] = item
        return value

    try:
        return json.loads(safe(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except ValueError as error:
        raise ValueError(f"{path} 的 JSON 无效，{error}") from error


def fields(data, allowed, required=()):
    if not isinstance(data, dict):
        raise ValueError("应为 JSON 对象")
    extra, missing = set(data) - set(allowed), set(required) - set(data)
    if extra or missing:
        raise ValueError(f"多余字段 {sorted(extra)}，缺少字段 {sorted(missing)}")


def strings(data, key, pattern=None):
    if key not in data:
        return []
    items = data[key]
    if (not isinstance(items, list) or not items
            or not all(isinstance(t, str) and t.strip() for t in items)
            or len(set(items)) != len(items)):
        raise ValueError(f"{key} 应为非空且无重复的字符串数组")
    for item in items:
        if pattern:
            if not re.fullmatch(pattern, item):
                raise ValueError(f"{key} 名称无效 {item!r}")
        else:
            relative(item)
    return items


def validate_rule(folder, rule):
    fields(rule, {"file", "files", "tags", "exclude", "within"}, {"file"})
    if not isinstance(rule["file"], str) or not re.fullmatch(NAME + r"\.md", rule["file"]):
        raise ValueError("规则正文应为当前目录里的短横线命名 .md 文件")
    path = safe(folder / rule["file"])
    if not path.is_file() or not path.read_text(encoding="utf-8").strip():
        raise ValueError(f"缺少规则正文 {path}")
    if not {"files", "tags", "within"}.intersection(rule):
        raise ValueError(f"{path} 缺少匹配条件")
    strings(rule, "files")
    strings(rule, "exclude")
    strings(rule, "tags", NAME)
    if "within" in rule:
        scope = rule["within"]
        fields(scope, {"files", "marker", "keys"}, {"files", "marker"})
        marker = scope["marker"]
        if not isinstance(marker, str) or len(relative(marker).parts) != 1 or "/" in marker:
            raise ValueError("marker 应为单个文件名")
        strings(scope, "files")
        strings(scope, "keys", r"[^.\s]+(?:\.[^.\s]+)*")
    return path


def matches(path, patterns):
    def match(pattern):
        parts = Path(pattern).parts

        @lru_cache(None)
        def fits(i, j):
            if j == len(parts):
                return i == len(path.parts)
            if parts[j] == "**":
                return fits(i, j + 1) or (i < len(path.parts) and fits(i + 1, j))
            return (i < len(path.parts) and fnmatch.fnmatchcase(path.parts[i], parts[j])
                    and fits(i + 1, j + 1))
        return fits(0, 0)
    return any(match(p) for p in patterns)


def has_key(data, key):
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            return False
        data = data[part]
    return True


def within(root, path, scope):
    if not scope or not matches(path, scope["files"]):
        return False
    folders = [root]
    for part in path.parent.parts:
        folders.append(safe(folders[-1] / part))
    for folder in reversed(folders):
        marker = safe(folder / scope["marker"])
        if marker.is_file():
            if "keys" not in scope:
                return True
            data = read_json(marker)
            return any(has_key(data, key) for key in scope["keys"])
    return False


class Catalog:
    def __init__(self, ws):
        self.root = ws.root
        self.packs = {}
        self.rules = {}
        personal = Path(os.environ.get("BB_SPEC_HOME") or Path.home() / ".bb-spec")
        for source, root in [("bundled", SKILL), ("personal", personal), ("project", ws.base)]:
            folder = safe(root / "packs")
            if not folder.exists():
                continue
            for item in sorted(folder.iterdir()):
                if item.name.startswith(".") or not safe(item).is_dir():
                    continue
                try:
                    self.load(item, source)
                except ValueError as error:
                    raise ValueError(f"规范包 {item}，{error}") from error
        settings = safe(ws.base / "rules.json")
        config = read_json(settings) if settings.exists() else {}
        fields(config, {"disable"})
        disabled = set(strings(config, "disable", NAME + r"(?:/" + NAME + ")?")
                       if config.get("disable") != [] else [])
        unknown = disabled - self.packs.keys() - self.rules.keys()
        if unknown:
            raise ValueError(f"未知的禁用项 {sorted(unknown)}")
        self.disabled = disabled
        self.enabled = {key: data for key, data in self.rules.items()
                        if key not in disabled and key.split("/")[0] not in disabled}

    def load(self, folder, source):
        info = read_json(folder / "pack.json")
        fields(info, {"id", "description", "rules"}, {"id", "description", "rules"})
        name = folder.name
        if info["id"] != name or not re.fullmatch(NAME, name):
            raise ValueError("id 应与目录同名，仅用英文小写字母、数字和单个短横线")
        if name in self.packs:
            raise ValueError(f"id 重复 {name}，请为扩展取独立名称")
        if not isinstance(info["description"], str) or not info["description"].strip():
            raise ValueError("description 应写明适用范围")
        if not isinstance(info["rules"], list) or not info["rules"]:
            raise ValueError("rules 应为非空数组")
        self.packs[name] = {"source": source, "description": info["description"]}
        for rule in info["rules"]:
            path = validate_rule(folder, rule)
            key = f"{name}/{path.stem}"
            if key in self.rules:
                raise ValueError(f"规则重复 {key}")
            self.rules[key] = path, rule

    def summary(self):
        packs = {}
        for name, info in self.packs.items():
            rules = [rule for key, (_, rule) in self.enabled.items() if key.startswith(name + "/")]
            if rules:
                packs[name] = {**info, "tags": sorted({t for r in rules for t in r.get("tags", [])})}
        return {"packs": packs, "disabled": sorted(self.disabled), "rule_count": len(self.enabled)}

    def select(self, files, tags, packs, show):
        paths = [relative(f) for f in files]
        available = self.summary()["packs"]
        unknown = set(packs) - available.keys()
        known_tags = {t for pack in available.values() for t in pack["tags"]}
        bad = set(tags) - known_tags
        if unknown:
            raise ValueError(f"未知或已禁用的规范包 {sorted(unknown)}，可选 {sorted(available)}")
        if bad:
            raise ValueError(f"未注册的规范标签 {sorted(bad)}。可选 {sorted(known_tags)}，仅按路径匹配时省略 --tag")
        selected = []
        for key, (path, rule) in sorted(self.enabled.items()):
            reasons = ["tag:" + t for t in rule.get("tags", []) if t in tags]
            if key.split("/")[0] in packs:
                reasons.append("pack:" + key.split("/")[0])
            for item in paths:
                if matches(item, rule.get("exclude", [])):
                    continue
                if matches(item, rule.get("files", [])) or within(self.root, item, rule.get("within")):
                    reasons.append("file:" + item.as_posix())
            if reasons:
                row = {"id": key, "path": str(path), "reason": sorted(set(reasons))}
                if show:
                    row["text"] = path.read_text(encoding="utf-8")
                selected.append(row)
        return {"rules": selected}
