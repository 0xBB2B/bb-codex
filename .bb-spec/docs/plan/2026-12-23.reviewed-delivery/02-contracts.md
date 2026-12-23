# 本次补充的命令与配置

旧的 `start`、`decide`、`finish` 和历史 Markdown 仍可读取。下面的命令只做登记或查询。推送、合并、发布和清理都不属于这些命令的功能。

## 确认事项

| 字段 | 类型及约束 | 用途 |
|---|---|---|
| topic | 必填，现有主题名 | 对应这一次需求，不覆盖已合并历史 |
| key | 必填，主题内唯一短名 | 标识独立选项，避免答复串题 |
| --stage | 必填，requirement / interaction / technology / algorithm / contract / delivery | 依次表示需求、交互、技术、算法、契约和交付。中间三种技术问题回答时须有 TECH 依据 |
| --question | 必填，单行文本 | 原问题 |
| --options | 必填，单行文本 | 候选与影响 |
| --supersedes | 可选，同阶段旧编号 | 改选时保留前因，旧项不再等待 |
| decide --resolves | 可选，尚未回答的编号 | 限用户答复，Agent 决策或“无新增”不能消除待办 |
| pending | 只读对象，默认空 | status 与 recall 以编号列出阶段、问题、选项及替代关系。未答的阻止 finish |

## 推送和平台核对

| 字段 | 类型及约束 | 用途 |
|---|---|---|
| preflight 的 base | 必填，远端名/基线名 | 对照已拉取的实际远端分支，要求工作树干净 |
| --docs-base | 可选，默认同基线 | 独立文档仓库的基线 |
| --title | 必填，单行不超过 70 字 | PR/MR 标题 |
| --quiz | 必填，passed / skipped / no-points | 通过、明确跳过或无考点，正文需记依据 |
| 标准输入 | 必填，最多 50 行 | 背景、需求、方案、结果、测试、规范六段，尾行列全 Requirement |
| platform、number | 必填，github 或 gitlab 与正整数 | 当前目标项目内的 PR 编号或 MR 的 iid |
| --repo | 必填，组织/仓库或群组/项目 | 核对请求归属和远端地址 |
| --source-repo | 可选，默认同目标 | 叉仓时必须指定实际来源 |
| --remote、--host | 可选，默认 origin 和对应平台的公共域名 | 核对本地跟踪分支，自建实例显式指定 |
| --base | 必填，目标分支短名 | 从已核对的远端分支读取基线，工作分支和提交从当前独立工作树读取 |
| pr-check --check | 可重复，GitHub 至少一个，GitLab 默认查整条流水线 | 要求点名的检查成功。缺证据、代码变化、未审或冲突都不通过 |
| verify-merge --requirement | 必填，可重复，确无需求填 none | 对照提交前的完整集合，复查平台状态、可达提交和压缩合并说明 |
| ready、verified | 只读布尔值 | 各自只表示核对结果，不能代替本人授权。阻塞以非零状态退出 |
| pr-status 的 blocker | 只读文本 | 开放状态细分未跑 CI、审核未核实、要求改动等。依赖旧 none 值的调用方须迁移至 pr-check |

## 本仓库 PR 检查

| 字段 | 固定值 | 用途 |
|---|---|---|
| on | pull_request | 创建、重开和更新 PR 触发，包括草稿 |
| permissions.contents | read | 只读仓库代码，不传仓库密钥 |
| runs-on | ubuntu-24.04 | GitHub 托管的隔离运行环境 |
| strategy.matrix.python | 3.9、3.13 | 分开显示两档结果，互不取消 |
| timeout-minutes | 15 | 避免失控任务长期占用执行环境 |
| checkout.persist-credentials | false | 检出后不保留凭据 |
| setup-python.python-version | 当前矩阵版本 | 两个官方组件均固定到已确认的完整提交 |
| run | python -B -m unittest discover -s tests -v | 运行仓库测试。需要本地 Codex 的项在隔离本机补验 |

CI 只提供测试证据。是否强制要求这两个检查和独立审核，由仓库设置决定，本次不修改设置。
