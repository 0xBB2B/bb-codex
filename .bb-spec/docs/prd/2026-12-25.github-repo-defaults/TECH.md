# 技术决策

<a id="bb-7178f49b9d046806"></a>
## 今后新建 GitHub 仓库只允许压缩合并，默认使用 PR 标题和描述。关闭合并提交、变基合并、始终建议更新分支及自动合并，开启合并后自动删除远端来源分支。

用户决策 · 2026-12-25 用户建仓请求及随附的 GitHub Pull Requests 设置截图

截图对应 allow_squash_merge=true、squash_merge_commit_title=PR_TITLE、squash_merge_commit_message=PR_BODY、allow_merge_commit=false、allow_rebase_merge=false、allow_update_branch=false、allow_auto_merge=false、delete_branch_on_merge=true。

<a id="bb-936313eace808b07"></a>
## 仅在确认本次成功创建目标仓库后应用。核对仓库身份和八项回读值。远端自动清理不触及本地工作树和分支。

Agent 决策 · 用户指定新建场景，参照 2026-12-23.reviewed-delivery 和 GitHub REST 仓库接口

复用现有 gh 和 GitHub REST 的仓库设置接口，按 https://docs.github.com/en/rest/repos/repos#update-a-repository 核验类型和字段。只写这八项，重新读取确认，失败时区分成功创建和设置未完成。
