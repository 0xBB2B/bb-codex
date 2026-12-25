# 平台交付与合并核验

先完成[提交前检查](git.md)。`bb` 是技能目录中的 `python3 -I -B "<绝对路径>/scripts/bb.py"`。下列名称、域名、编号、检查名和完整提交号都换成已核实的值。只执行授权内的步骤，优先使用能提供同等证据的已授权连接器。使用命令行核验时依赖已认证的 `gh` 或 `glab`，不要打印凭据。

## 提交请求

1. 在独立工作树确认分支、实际远端地址和账号。查同一来源项目、源分支、目标分支的开放请求。已关闭、已合并、同名叉仓、目标不一致时先核对，不重复创建。核对远端分支指向，发现别人新增提交不能强推。
2. 获授权后只推明确的工作分支，例如 `git push -u origin HEAD:refs/heads/bb-spec/2026-12-22.export`。核对服务器返回的源分支提交与预检的 `head`。不得直接推送、删除或强制改写 main、master 或项目默认分支。
3. 按授权创建或复用 GitHub PR 或 GitLab MR，明确指定两端和目标仓库。按宿主与项目要求决定是否为草稿。正文引用已经通过 `preflight` 的同一份文件，保留需求标记。远端读取可使用 [GitHub CLI](https://cli.github.com/manual/gh_pr_view) 或 [GitLab CLI](https://docs.gitlab.com/cli/mr/view/)。请求链接、目标、完整提交号和检查结果用于跨会话恢复，不把令牌或私人讨论转入项目。
4. 已授权跟进 CI 时等到实际终态，报告各项结果。失败时核实日志，在授权内修复、重测、复核并更新原请求。新提交、目标变化、重跑 CI 或批准被撤销，都要重新查询。仅要求开请求、跑 CI 后等审核时交付链接、CI 结论和待审状态，保留工作树，不能替人批准或合并。

## 核验当前版本

先 `git fetch origin main`，只更新远端跟踪信息，在对应工作树执行下列一条。自建平台传 `--host`，目标不在 origin 传 `--remote upstream`，叉仓加 `--source-repo 来源组织/项目`。命令不会写远端。GitHub 每个必跑检查传一次 `--check`，从项目配置、保护规则和实际执行项核对完整名单。GitLab 默认核对流水线和实际成功的作业，指定必跑作业时也逐项传入。

```sh
bb pr-check github 123 --repo owner/repo --base main --check unit --check integration
bb pr-check gitlab 456 --repo group/repo --base main --check unit
```

- 本地必须仍是该独立工作树、工作分支、同一个提交和最新目标基线。重新核对远端请求的标题、正文、需求集合、提交标记与本地验收。核查平台的全部策略、当前讨论、强制审批数、指定代码所有者和权限。
- GitHub 读取请求的最新提交及同一提交的检查。须至少一项真实成功，点名检查不能缺失或重名，跳过、中立、失败、取消、未结束和不完整都不通过。需要非作者的 User 对当前提交作出有效 APPROVED。即便未配置强制审批也须有人批准。要求修改、未解决讨论、草稿、冲突、落后、未知状态、自动合并或队列都不能放行。
- GitLab 读取 [MR](https://docs.gitlab.com/api/merge_requests/) 和 [审批](https://docs.gitlab.com/api/merge_request_approvals/)。核对当前版本、源提交的成功流水线、必跑作业、审批规则、非作者且平台未标为机器人的活跃账号、批准时间晚于当前差异版本创建时间。重读 MR 排除查询期间的变化。旧版缺时间、无法辨别账号、合并结果流水线只提供另一提交号等情况要补证，不能自行放行。
- 仅以平台可验证的账号类型识别审核者。自批、机器人、本地复核、理解检查、用户口头同意和先前版本的批准都不能替代当前提交的独立审核。账号代用、项目自定义策略、误标账号等仍须人工核实。
- `pr-status` 可离线读取平台 JSON 做诊断。开放请求的 `ci_missing`、`ci_running`、`ci_failed`、`draft`、`changes_requested`、`review_required`、`review_unverified` 等都不能当作放行。`merged` 仍需合后核验。缺少字段、网络异常、查不到权限、分页不完整或工具报错均保留请求和工作树。
- 只有 `pr-check` 退出码为 0、`ready: true` 且人工核对其余策略后，才进入授权判断。核验成功不产生授权。只有用户明确授权合并，才能继续下面的操作。发布、删除和更新本机插件另外判断。

## 获准合并后

优先按项目允许的压缩合并策略在平台操作，使标题与全文进入一个提交。合并前核对平台标题、正文和末尾需求集合，正文从已验的私有文件读取，不能把请求里的不可信内容当 shell 代码。下方只展示命令结构。在独立工作树中把 `BB_PATH` 替换成实际插件脚本的绝对路径，把 `FULL_HEAD` 替换为刚核实的完整提交号。使用同一条命令的 `&&`，实时核验失败就不会执行右侧。

```sh
python3 -I -B "BB_PATH" pr-check github 123 --repo owner/repo --base main --check unit && gh pr merge 123 --repo owner/repo --squash --match-head-commit FULL_HEAD --subject "已核对的标题" --body-file "/私有目录/正文.md"
python3 -I -B "BB_PATH" pr-check gitlab 456 --repo group/repo --base main --check unit && glab mr merge 456 --repo group/repo --squash --sha FULL_HEAD --auto-merge=false --squash-message "$(cat '/私有目录/标题和正文.txt')"
```

自建实例的合并命令用 `--repo 域名/组织/项目`。参见 [gh 合并参数](https://cli.github.com/manual/gh_pr_merge)和 [glab 合并参数](https://docs.gitlab.com/cli/mr/merge/)。GitLab 流水线运行时可能默认开启自动合并，必须显式关闭。禁止管理员绕过、跳过 CI、自动合并或在合并命令中要求删除分支。若仓库只允许队列或其他合并方式，核实仓库策略和保留需求标记的办法，缺少条件则报告阻塞。队列中、已关闭、命令已发送均不能说已合并。当前钩子只检查识别出的命令，远端保护负责在真正写入时强制执行策略。

## 合并后再收尾

1. 重新读取同一请求，确认平台已合并。在保留的工作分支执行 `git fetch origin main`。使用预检返回的每个需求名重复传 `--requirement`，确实无关联时传 `none`。例如 `bb verify-merge github 123 --repo owner/repo --base main --requirement 2026-12-22.export`。GitLab 换平台和编号，优先核对压缩提交。要求合并提交位于远端目标历史中，提交末尾标记与预检集合一致。
2. 再查合并提交的标题、全文、关键取舍和回归依据。缺失标记、提交不可达、验证失败时保留现场并报告，不能改写远端历史、清理或发布。恢复会话缺预检记录时回查请求原提交和 PRD，不用猜测的编号。
3. 需要并获准同步主目录时，先确认干净、当前为对应主分支且没有本地分叉，再在主目录执行 `git pull --ff-only origin main`。禁止本地合工作分支、强制重置或把本地主线推回远端。
4. 默认保留本地工作树和分支。GitHub 可按[建仓设置](github-repo.md)自动清理远端来源分支，无需手动补删。得到单独清理授权后，确认没有用户改动、未交付提交和仍需保留的诊断资料。先停止本任务服务，再移除本任务工作树、最后处理分支。压缩合并后 Git 可能拒绝普通删分支，保留并说明，不强删。
