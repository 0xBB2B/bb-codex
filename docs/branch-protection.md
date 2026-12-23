# 主分支保护建议

本页只给出建议。安装插件、接入项目和运行 CI 都不会修改仓库权限。命令钩子依赖客户端把命令传给已信任的插件。要防止其他终端、网页或自动脚本直接推主线，需要由仓库管理员在平台开启保护。

## GitHub

在仓库 Settings → Rules → Rulesets 新建分支规则集，或使用 Branches 的经典保护。目标设为默认分支及项目明确指定的发布分支。

1. **必须走 PR**。启用 Require a pull request before merging，至少 1 个批准。启用新提交撤销过期批准、最近一次可审核推送必须由他人批准，以及合并前解决讨论。有代码所有者规则的项目按模块要求相应批准。
2. **必须通过 CI**。本仓库的 [PR 工作流](../.github/workflows/ci.yml) 首次运行成功后，按 GitHub 实际显示的名称选择 `BB-Spec / Python 3.9` 和 `BB-Spec / Python 3.13`。指定预期的 GitHub Actions 来源，保持名称唯一，并要求分支包含最新目标提交。其他项目换成自己的必跑作业。不要把 Pages 部署当 PR 测试。
3. **限制绕过**。规则设为 Active，不给常用账号、管理员或机器人配置跳过权限。经典保护开启 Do not allow bypassing。禁用强推和删除。允许压缩合并时让默认说明包含 PR 标题和正文，以便保留 `Requirement:`。启用合并队列的项目另行配置队列测试和授权。
4. **先验证审核人可用**。在测试 PR 上检查缺少批准、CI 失败和新推送后的状态，确认具备权限的独立维护者能批准。只有一个维护者时，先落实另一位符合条件的审核者。插件不会因缺人而自动放行。

以上选项以 [GitHub 分支保护](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) 和[规则集支持的规则](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)为准。分支规则、组织策略和计划可能影响具体可用选项。

## GitLab

1. 在 Settings → Repository → Branch rules 保护目标分支。Allowed to merge 只授予符合项目要求的角色，Allowed to push and merge 明确设为 No one。禁用强推，核对同名和通配规则的叠加效果。见 [GitLab 受保护分支](https://docs.gitlab.com/user/project/repository/branches/protected/)。
2. 在 Merge requests 中启用 [Pipelines must succeed](https://docs.gitlab.com/user/project/merge_requests/auto_merge/)，不把跳过当通过，要求讨论解决。为 MR 的当前提交配置可运行的流水线，按项目确定必跑作业。
3. 设置至少 1 位有资格的非作者批准，禁止作者自批和自行放宽规则，源分支更新后清除旧批准。按版本与套餐核对[审批选项](https://docs.gitlab.com/user/project/merge_requests/approvals/settings/)。平台没有强制审批或不能提供充分证据时仍需保留 MR 等待核实。

## 证据与边界

`preflight` 检查本地事实，`pr-check` 只读平台的即时状态，`verify-merge` 检查平台和获取到的远端历史。批准可能被撤销，CI 可能被重跑，绑定完整提交号只能防止合错代码版本。服务端保护负责在实际合并时再执行策略。任一层的成功都不能替用户授权发布或删除工作树。
