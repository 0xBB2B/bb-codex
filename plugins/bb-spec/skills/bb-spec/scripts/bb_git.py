"""追溯需求、保留理解检查快照，解析合并请求状态。"""
import hashlib
import json
import re

from bb_records import save
from bb_rules import read_json
from bb_workspace import git, safe


def main_branches(repo):
    branches = {"main", "master"}
    refs = git(repo, "for-each-ref", "--format=%(symref)", "refs/remotes/*/HEAD") or ""
    for ref in refs.splitlines():
        parts = ref.split("/", 3)
        if len(parts) == 4 and parts[:2] == ["refs", "remotes"]:
            branches.add(parts[3])
    return branches


def github_blocker(data):
    mergeable, detail = data.get("mergeable"), data.get("mergeStateStatus")
    if mergeable == "CONFLICTING" or detail == "DIRTY":
        return "conflict"
    if mergeable == "UNKNOWN" or detail == "UNKNOWN":
        return "computing"
    if data.get("isDraft") is True:
        return "draft"
    checks = data.get("statusCheckRollup")
    if not isinstance(checks, list) or not all(isinstance(check, dict) for check in checks):
        raise ValueError("缺少完整的 GitHub 状态检查结果")
    states = []
    for check in checks:
        if check.get("__typename") == "StatusContext":
            states.append(check.get("state"))
        elif check.get("__typename") == "CheckRun":
            status = check.get("status")
            states.append(check.get("conclusion") if status == "COMPLETED" else status)
        else:
            states.append(None)
    if any(s in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE")
           for s in states):
        return "ci_failed"
    if any(s in ("PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED") for s in states):
        return "ci_running"
    if any(s != "SUCCESS" for s in states):
        return "other:checks"
    if data.get("reviewDecision") in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
        return data["reviewDecision"].lower()
    if mergeable != "MERGEABLE" or not isinstance(detail, str) or not detail:
        raise ValueError("无法确认 GitHub 合并条件")
    if detail not in ("CLEAN", "HAS_HOOKS"):
        return f"other:{detail}"
    return "review_unverified" if states else "ci_missing"


def gitlab_blocker(data):
    detail = data.get("detailed_merge_status")
    if data["state"] == "locked" or detail in ("checking", "unchecked", "preparing", "approvals_syncing"):
        return "computing"
    if not isinstance(detail, str) or not detail:
        raise ValueError("缺少 GitLab 合并条件")
    if detail in ("conflict", "need_rebase"):
        return "conflict"
    if data.get("draft") or data.get("work_in_progress"):
        return "draft"
    pipeline = data.get("head_pipeline")
    if pipeline is not None and not isinstance(pipeline, dict):
        raise ValueError("GitLab 流水线状态格式有误")
    status = pipeline.get("status") if pipeline else None
    if status in ("failed", "canceled"):
        return "ci_failed"
    if detail == "ci_still_running" or status in ("created", "pending", "running", "preparing",
                                                  "waiting_for_resource", "scheduled"):
        return "ci_running"
    if detail == "mergeable":
        if not pipeline:
            return "ci_missing"
        return "review_unverified" if status == "success" else "other:checks"
    return f"other:{detail}"


def pr_status(platform, data):
    if not isinstance(data, dict) or not isinstance(data.get("state"), str):
        raise ValueError("需要一份含 state 的合并请求 JSON 对象")
    github = platform == "github"
    states = ({"MERGED": "merged", "CLOSED": "closed", "OPEN": "open"} if github else
              {"merged": "merged", "closed": "closed", "opened": "open", "locked": "open"})
    state = states.get(data["state"])
    if not state:
        raise ValueError("无法确认合并请求状态，请核对来源和平台")
    blocker, commit = "none", ""
    if state == "open":
        blocker = github_blocker(data) if github else gitlab_blocker(data)
    if state == "merged":
        if github:
            ref = data.get("mergeCommit")
            if ref is not None and not isinstance(ref, dict):
                raise ValueError("GitHub 合并提交格式有误")
            commit = ref.get("oid", "") if ref else ""
        else:
            commit = data.get("squash_commit_sha") or data.get("merge_commit_sha") or ""
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-fA-F]{0,64}", commit):
            raise ValueError("合并提交编号无效")
    return {"state": state, "merge_commit": commit, "blocker": blocker}


def required(repo, *args):
    if not repo:
        raise ValueError("未找到 Git 仓库，请在对应代码仓库里执行")
    result = git(repo, *args)
    if result is None:
        raise ValueError(f"{repo} 中 Git 查询 {args[0]} 失败，请核对基线、提交历史与共同祖先")
    return result


def revisions(repo, base):
    if not base or base.startswith("-") or ":" in base:
        raise ValueError(f"无效的基线 {base!r}")
    ref = required(repo, "rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    head = required(repo, "rev-parse", "--verify", "HEAD^{commit}")
    required(repo, "merge-base", ref, head)
    return ref, head


def names(output):
    return set(output.rstrip("\0").split("\0")) if output else set()


def requirements(messages):
    return {v.strip() for line in re.findall(r"(?m)^Requirement:[ \t]*(.*)$", messages)
            if not re.match(r"none\s*[(（]", line)
            for v in re.split(r"[,，]", line) if v.strip() not in ("", "none")}


def trace(ws, base, docs_base):
    code_ref, code_head = revisions(ws.repo, base)
    directory = next(p for p in (ws.docs, *ws.docs.parents) if p.is_dir())
    docs_repo = git(directory, "rev-parse", "--show-toplevel")
    if not docs_repo:
        raise ValueError("未找到文档仓库，无法判定需求是否已合并")
    ref, head = revisions(docs_repo, docs_base or base)
    folder = safe(ws.docs / "prd")
    prefix = folder.relative_to(docs_repo).as_posix() + "/"
    pattern = re.compile(re.escape(prefix) + r"([^/]+)/OVERVIEW\.md")

    def outlines(rev):
        paths = required(docs_repo, "ls-tree", "-r", "--name-only", "-z", rev, "--",
                         ":(literal)" + prefix.rstrip("/"))
        return {m[1] for p in names(paths) if (m := pattern.fullmatch(p))}

    merged = outlines(ref)
    committed = outlines(head)
    files = {p.parent.name for p in folder.glob("*/OVERVIEW.md")
             if safe(p.parent) and safe(p).is_file()}
    messages = required(ws.repo, "log", "--format=%B", f"{code_ref}..{code_head}")
    tags = requirements(messages)
    pathspec = ":(literal)" + prefix.rstrip("/")
    changed = names(required(docs_repo, "diff", "--no-renames", "--name-only", "-z",
                             f"{ref}...{head}", "--", pathspec))
    changed |= names(required(docs_repo, "diff", "--no-renames", "--name-only", "-z",
                              head, "--", pathspec))
    changed |= names(required(docs_repo, "diff", "--cached", "--no-renames", "--name-only", "-z",
                              head, "--", pathspec))
    changed |= names(required(docs_repo, "ls-files", "--others", "--exclude-standard", "-z",
                              "--", pathspec))
    touched = {p[len(prefix):].split("/")[0] for p in changed if p.startswith(prefix)}
    return {"new": sorted((committed - merged) & touched), "merged": sorted(merged & tags),
            "drafts": sorted(files - committed - merged), "unknown": sorted(tags - merged - committed - files),
            "modified_frozen": sorted(merged & touched)}


def quiz_diff(ws, base, write):
    ref, head = revisions(ws.repo, base)
    if not ws.branch:
        raise ValueError("当前不在分支上，无法隔离理解检查记录")
    paths = names(required(ws.repo, "diff", "--no-renames", "--name-only", "-z", f"{ref}...{head}"))
    current = {p: "deleted" for p in paths}
    if paths:
        for entry in required(ws.repo, "ls-tree", "-r", "-z", head).rstrip("\0").split("\0"):
            if not entry:
                continue
            meta, path = entry.split("\t", 1)
            if path in current:
                current[path] = meta
    key = hashlib.sha256(f"{ws.repo}\0{ws.branch}".encode()).hexdigest()[:24]
    directory = safe(ws.cache / "quiz")
    path = safe(directory / f"{key}.json")
    old = read_json(path) if path.exists() else {}
    if not isinstance(old, dict) or not all(isinstance(v, str) for v in old.values()):
        raise ValueError(f"理解检查快照格式错误 {path}")
    result = {"branch": ws.branch, "snapshot": str(path), "new": sorted(current.keys() - old.keys()),
              "changed": sorted(p for p in current.keys() & old.keys() if current[p] != old[p]),
              "gone": sorted(old.keys() - current.keys())}
    if write:
        ws.prepare_cache()
        directory.mkdir(exist_ok=True)
        save(path, json.dumps(current, ensure_ascii=False, sort_keys=True) + "\n")
    return result
