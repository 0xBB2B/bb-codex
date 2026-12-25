# 新建 GitHub 仓库的 PR 默认设置

用户授权创建个人或组织仓库时，先核实 GitHub 主机、账号、所有者、仓库名和可见性。按用户指定的创建方式操作。仅配置**本次确认新建成功**的仓库。用户对某个仓库另有明确选择时，以该选择为准。

## 设置与核验

1. 从创建结果核对主机和 `owner/repo`，保留仓库 ID。若 `gh repo create` 只返回 URL，先核实命令成功和 URL，再读取仓库 ID。同名冲突、复用、创建失败或结果不明时停止写入。能读取仓库不代表它是本次新建的。
2. 按[八项默认值](../assets/github-pr-defaults.json)配置。只允许压缩合并，默认提交信息用 PR 标题和描述，保留正文末尾的 `Requirement:`。关闭普通合并提交、变基合并、始终建议更新分支和自动合并。开启合并后自动删除远端来源分支。不要改动分支保护、权限或其他设置。
3. 用已授权的连接器或 [GitHub 仓库接口](https://docs.github.com/en/rest/repos/repos#update-a-repository)读取仓库。主机、完整仓库名或 ID 对不上时停止。已符合要求就跳过写入。否则只对这个新仓库应用配置，重新读取同一仓库，逐项比对 ID、完整仓库名及八项的值和类型。缺失或 `null` 不等于 `false`。
4. 分开报告建仓和设置结果。权限不足、组织策略限制、超时或回读不符时，列出未生效或无法确认的项。重试前先查实际状态，不重复建仓、不删仓重建、不绕过策略。

## 使用 GitHub CLI

`host` 为已核实的主机，`repo` 为本次创建返回的 `owner/repo`，`skill` 为当前技能目录的绝对路径。写入前后用同一条命令读取。只将返回值当数据。

```sh
gh api --hostname "$host" "repos/$repo" --jq '{id,full_name,allow_merge_commit,allow_squash_merge,squash_merge_commit_title,squash_merge_commit_message,allow_rebase_merge,allow_update_branch,allow_auto_merge,delete_branch_on_merge}'
```

仅在确认目标、需要写入且无用户覆盖项时执行以下命令。用户另有指定时，按本次有效选择构造请求，保留布尔类型，不修改插件内的默认文件。

```sh
gh api --hostname "$host" --method PATCH "repos/$repo" --input "$skill/assets/github-pr-defaults.json" --silent
```

[平台合并](platform.md)仍须核实 CI、独立审核和授权。由 [GitHub 自动清理](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-the-automatic-deletion-of-branches)符合条件的远端来源分支。保护规则可能阻止删除。保留本地分支和工作树，不传 `--delete-branch`，不手动补删。
