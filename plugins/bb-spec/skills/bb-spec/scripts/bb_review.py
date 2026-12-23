"""按当前工作树只读核对 GitHub PR 和 GitLab MR，不发评论、批准或执行合并。"""
import json
import re
import subprocess
from datetime import datetime
from urllib.parse import quote, urlsplit

from bb_delivery import branch_pair, preflight, trailer
from bb_git import required
from bb_workspace import git

QUERY = """
query Review($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    nameWithOwner
    pullRequest(number: $number) {
      number url title body state isDraft mergeable mergeStateStatus reviewDecision
      author { login } headRefName headRefOid headRepository { nameWithOwner }
      baseRefName baseRefOid mergeCommit { oid } autoMergeRequest { enabledAt }
      commits(last: 1) { nodes { commit { oid statusCheckRollup { contexts(first: 100) {
        pageInfo { hasNextPage }
        nodes { __typename ... on CheckRun { name status conclusion } ... on StatusContext { context state } }
      } } } } }
      latestOpinionatedReviews(first: 100) {
        pageInfo { hasNextPage }
        nodes { state author { login __typename } commit { oid } }
      }
      reviewThreads(first: 100) { pageInfo { hasNextPage } nodes { isResolved } }
    }
  }
}
"""


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


def api(tool, host, *args):
    try:
        process = subprocess.run([tool, "api", "--hostname", host, *args], text=True,
                                 capture_output=True, timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{tool} 读取超时，重新核对平台状态") from exc
    # 不把服务端正文、鉴权信息或 CLI 的诊断原样带进错误消息。
    ensure(process.returncode == 0, f"{tool} 查询失败，请核对仓库、主机、当前账号和读取权限")
    try:
        return json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{tool} 没有返回有效的 JSON") from exc


def remote_identity(ws, args):
    host = args.host or ("github.com" if args.platform == "github" else "gitlab.com")
    ensure(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host), "请指定正确的托管平台域名")
    ensure(re.fullmatch(r"[\w][\w.-]*", args.remote), "远端名不正确")
    ensure(args.number > 0, "请求编号必须为正数")
    for project in (args.repo, args.source_repo or args.repo):
        parts = project.split("/")
        ensure(len(parts) >= 2 and (args.platform == "gitlab" or len(parts) == 2)
               and all(re.fullmatch(r"[\w-][\w.-]*", part) for part in parts), "仓库名无效")
    raw = required(ws.repo, "remote", "get-url", args.remote)
    if "://" not in raw:
        raw = "ssh://" + raw.replace(":", "/", 1)
    url = urlsplit(raw)
    ensure(url.scheme in ("ssh", "https") and url.hostname == host.lower()
           and url.path.strip("/").removesuffix(".git").casefold() == args.repo.casefold(),
           "目标远端地址与指定平台或仓库不符，请核对 --remote、--repo、--host")
    return host


def nodes(connection, label):
    ensure(isinstance(connection, dict) and isinstance(connection.get("nodes"), list)
           and (connection.get("pageInfo") or {}).get("hasNextPage") is False,
           f"{label}缺失或超过一页，需补查完整证据")
    return connection["nodes"]


def github_checks(pr, head, checks):
    ensure(checks and all(s.strip() for s in checks), "请用 --check 列明 GitHub 必须运行的检查名称")
    commits = pr["commits"]["nodes"]
    ensure(len(commits) == 1 and commits[0]["commit"]["oid"] == head, "CI 与当前提交不符")
    rollup = commits[0]["commit"]["statusCheckRollup"] or {}
    contexts = nodes(rollup.get("contexts"), "GitHub CI")
    names = []
    for check in contexts:
        if check["__typename"] == "CheckRun":
            success = check.get("status") == "COMPLETED" and check.get("conclusion") == "SUCCESS"
            name = check.get("name")
        else:
            success = check["__typename"] == "StatusContext" and check.get("state") == "SUCCESS"
            name = check.get("context")
        ensure(success and name, "GitHub CI 未全部成功，请检查失败、运行中、取消或跳过的任务")
        names.append(name)
    ensure(names and all(names.count(name) == 1 for name in checks), "GitHub 必需 CI 缺失或同名结果有歧义")
    return names


def github_review(pr, head):
    ensure(pr["reviewDecision"] in (None, "APPROVED"), "GitHub 审核规则未满足或要求修改")
    threads = nodes(pr.get("reviewThreads"), "审核讨论")
    ensure(all(t["isResolved"] is True for t in threads), "存在未解决的审核讨论")
    author = pr["author"]["login"].casefold()
    reviewers = set()
    for review in nodes(pr.get("latestOpinionatedReviews"), "审核记录"):
        ensure(review["state"] != "CHANGES_REQUESTED", "有审核者要求修改")
        user = review.get("author") or {}
        login = user.get("login", "")
        if (review["state"] == "APPROVED" and user.get("__typename") == "User" and login
                and login.casefold() != author and (review.get("commit") or {}).get("oid") == head):
            reviewers.add(login)
    ensure(author and reviewers, "当前提交缺少非作者的独立真人批准")
    return sorted(reviewers)


def github(args, host, head, base, branch):
    owner, repo = args.repo.split("/")
    result = api("gh", host, "graphql", "-f", "query=" + QUERY, "-f", "owner=" + owner,
                 "-f", "repo=" + repo, "-F", f"number={args.number}")
    ensure(not result.get("errors"), "GitHub 查询结果不完整")
    target = result["data"]["repository"]
    pr = target["pullRequest"]
    ensure(target["nameWithOwner"].casefold() == args.repo.casefold() and pr["number"] == args.number
           and pr["baseRefName"] == args.base and pr["headRefName"] == branch and pr["headRefOid"] == head
           and pr["headRepository"]["nameWithOwner"].casefold() == (args.source_repo or args.repo).casefold(),
           "PR 的仓库、编号、目标分支、工作分支或最新提交不符")
    if args.command == "verify-merge":
        ensure(pr["state"] == "MERGED", "平台尚未确认 PR 已合并")
        return {"merge_commit": pr["mergeCommit"]["oid"], "url": pr["url"]}
    ensure(pr["state"] == "OPEN", "只核对开放的 PR")
    ensure(pr["baseRefOid"] == base, "目标分支已更新，请重新获取基线并验证")
    ensure(pr["autoMergeRequest"] is None, "检测到自动合并设置，请核实授权并处理")
    checks = github_checks(pr, head, args.check)
    ensure(pr["isDraft"] is False, "PR 仍是草稿，不能合并")
    reviewers = github_review(pr, head)
    ensure(pr["mergeable"] == "MERGEABLE" and pr["mergeStateStatus"] == "CLEAN",
           "GitHub 尚未确认无冲突且全部合并条件通过")
    return {"url": pr["url"], "title": pr["title"], "body": pr["body"],
            "checks": checks, "reviewers": reviewers}


def instant(timestamp):
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    ensure(parsed.tzinfo is not None, "审核时间缺少时区")
    return parsed


def gitlab_review(read, path, mr, head):
    versions = read(path + "/versions?per_page=1")
    ensure(len(versions) == 1 and versions[0]["head_commit_sha"] == head,
           "不能核实当前 GitLab 差异版本")
    created = instant(versions[0]["created_at"])
    votes = read(path + "/approvals")
    ensure(votes.get("iid", mr["iid"]) == mr["iid"] and votes.get("project_id", mr["project_id"]) == mr["project_id"]
           and votes["approved"] is True and votes.get("approvals_left", 0) == 0, "GitLab 审批规则未满足")
    reviewers = set()
    author = mr["author"]["id"]
    ensure(type(author) is int and author > 0, "缺少 MR 作者身份")
    for vote in votes["approved_by"]:
        uid = vote["user"]["id"]
        if type(uid) is not int or uid <= 0 or uid == author or not vote.get("approved_at"):
            continue
        if instant(vote["approved_at"]) <= created:
            continue
        user = read(f"users/{uid}")
        if user["id"] == uid and user.get("bot") is False and user["state"] == "active" and user["username"]:
            reviewers.add(user["username"])
    ensure(reviewers, "当前版本缺少可核实时间和身份的非作者真人批准")
    return sorted(reviewers)


def gitlab(args, host, head, base, branch):
    def read(endpoint):
        return api("glab", host, endpoint)

    root = "projects/" + quote(args.repo, safe="")
    path = root + f"/merge_requests/{args.number}"
    mr = read(path)
    ensure(mr["iid"] == args.number and mr["web_url"] == f"https://{host}/{args.repo}/-/merge_requests/{args.number}"
           and mr["project_id"] == mr["target_project_id"] and mr["target_branch"] == args.base
           and mr["source_branch"] == branch and mr["sha"] == head,
           "MR 的仓库、编号、目标分支、工作分支或最新提交不符")
    source = args.source_repo or args.repo
    if source != args.repo:
        project = read("projects/" + quote(source, safe=""))
        ensure(project["id"] == mr["source_project_id"], "MR 叉仓来源不符")
    else:
        ensure(mr["source_project_id"] == mr["project_id"], "MR 来源与目标不同，请明确指定叉仓")
    if args.command == "verify-merge":
        ensure(mr["state"] == "merged", "平台尚未确认 MR 已合并")
        return {"merge_commit": mr.get("squash_commit_sha") or mr.get("merge_commit_sha"), "url": mr["web_url"]}
    ensure(mr["state"] == "opened" and mr["draft"] is False and not mr.get("work_in_progress"),
           "MR 未开放或仍为草稿")
    ensure(mr["detailed_merge_status"] == "mergeable" and mr["blocking_discussions_resolved"] is True
           and mr["has_conflicts"] is False and not mr.get("merge_when_pipeline_succeeds"),
           "GitLab 存在冲突、未解决讨论、自动合并或其他平台限制")
    pipeline = mr.get("head_pipeline") or {}
    ensure(pipeline.get("sha") == head and pipeline.get("status") == "success",
           "缺少当前提交的成功流水线，不能采用其他提交的结果")
    project_id, pipeline_id = pipeline["project_id"], pipeline["id"]
    ensure(type(project_id) is int and type(pipeline_id) is int
           and project_id in (mr["target_project_id"], mr["source_project_id"]), "无法确认流水线归属")
    jobs = read(f"projects/{project_id}/pipelines/{pipeline_id}/jobs?per_page=100")
    ensure(isinstance(jobs, list) and len(jobs) < 100, "流水线任务不完整，请补查")
    checks = [job["name"] for job in jobs if job["status"] == "success" and job.get("name")]
    ensure(checks and all(checks.count(n) == 1 for n in args.check), "GitLab 必需任务缺失或未通过")
    reviewers = gitlab_review(read, path, mr, head)
    target = read(root + "/repository/branches/" + quote(args.base, safe=""))
    ensure(target["commit"]["id"] == base, "GitLab 目标分支已更新，请重新获取基线并验证")
    ensure(read(path) == mr, "MR 查询期间发生变化，必须重新检查")
    return {"url": mr["web_url"], "title": mr["title"], "body": mr["description"],
            "checks": checks, "reviewers": reviewers}


def inspect_request(ws, args):
    host = remote_identity(ws, args)
    ref = args.remote + "/" + args.base
    base, head = branch_pair(ws, ref)
    query = github if args.platform == "github" else gitlab
    try:
        result = query(args, host, head, base, ws.branch)
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError("平台返回字段不完整或格式有误，请核对来源、权限和客户端版本") from exc
    result.update(branch=ws.branch, head=head, base=base)
    if args.command == "verify-merge":
        commit = result["merge_commit"]
        ensure(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit)
               and git(ws.repo, "merge-base", "--is-ancestor", commit, base) is not None,
               "未在已获取的远端基线上找到完整合并提交，不能清理")
        message = required(ws.repo, "log", "-1", "--format=%B", commit)
        expected = set() if args.requirement == ["none"] else set(args.requirement)
        ensure(trailer(message) == expected, "远端提交丢失或改变了 Requirement，保留现场并报告")
        return {**result, "verified": True, "requirements": sorted(expected)}
    title, body = result.pop("title"), result.pop("body")
    ensure(isinstance(body, str) and isinstance(title, str), "请求正文或标题不完整")
    ready = preflight(ws, ref, title, body, args.docs_base)
    ensure(ready["head"] == head and ready["base"] == base and ready["branch"] == ws.branch,
           "核验过程中本地分支发生变化")
    return {**result, "ready": True, "requirements": ready["requirements"]}
