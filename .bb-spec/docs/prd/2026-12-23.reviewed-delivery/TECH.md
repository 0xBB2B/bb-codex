# 技术决策

<a id="bb-20a341d8683e0232"></a>
## 分开本地完成、提交前复核、平台准入和合并后验证

Agent 决策 · 原版 git-push 工作流、1.1.0 的 pr-status 空检查返回 none 和未受保护的 main

沿用 pr-status 作为状态摘要。另设严格检查读取指定目标仓库的当前请求、提交、检查与批准。只读检查不产生合并授权，核验失败不得本地合并或直接推主线。

<a id="bb-c8e53673ac7dba1f"></a>
## 保留两轮确认。需求对齐后逐项确定新技术和关键算法，计划时按字段确认表、接口、数据格式及配置

用户决策 · 用户采纳技术确认选项第一项，原版 2026-12-10.tech-decisions

技术候选、推荐、版本、选择与决定人随需求写入 TECH.md。数据定义逐字段列操作、类型、要求、默认值、用途、影响与依据，批准后留最终原文。

<a id="bb-e9a0ec0a13249b1d"></a>
## 为需答复的关键问题分配编号，答复引用原问题，改选另记替代关系

Agent 决策 · tests/test_decisions.py 的 fields 未答问题复现，原版技术决策要求

在 OVERVIEW.md 保留按阶段登记的确认事项。技术、算法和契约回答必须带 TECH.md 依据。原有决定兼容读取，只有真实用户回答可以关闭已登记的待确认项。

<a id="bb-6f7407fd61ce5c40"></a>
## 开放请求的摘要只报具体阻塞或审核未核实。推送前先查所有提交、需求集合与 PR 草稿

Agent 决策 · 两平台旧版空检查返回 none，原版 branch-prds 与 create-pr 保留需求标记要求

本地 preflight 读取远端跟踪基线、已提交的实际分支、六段 PR 正文和理解检查结论，检查每条提交尾行及需求并集。pr-status 仅用于状态诊断，开放且检查全绿也返回 review_unverified。

<a id="bb-831b1c77a8c10442"></a>
## 在 GitHub Actions 用官方 checkout v7.0.1 与 setup-python v7.1.0，按固定提交分别跑 Python 3.9、3.13

用户决策 · 〔答复 ci〕 用户采纳 CI 组件选项第一项

gh api repos/actions/{checkout,setup-python}/releases/latest 与 commits/版本 查询。checkout v7.0.1 为 3d3c42e5aac5ba805825da76410c181273ba90b1，setup-python v7.1.0 为 6d4fd22b20465ccc0f7354476588e8df7c9ca0e0。pull_request 只读 contents，关闭凭据保留，无仓库密钥。

<a id="bb-66d1af3f5654936c"></a>
## 按 02-contracts.md 字段清单实施。开放请求的 pr-status 明确报告缺少 CI 或审核未核实，新增 pr-check 严格核对

用户决策 · 〔答复 delivery-fields〕 用户采纳第二轮字段确认第一项

字段、输入和兼容性按本主题计划 02-contracts.md 核准。已授权的 CI、非作者真人独立审核要求和本次答题跳过保持不变。

<a id="bb-38321b0d6caa12c4"></a>
## 可识别的平台合并命令须以同一请求的实时检查成功为前提，绑定当前工作分支提交

Agent 决策 · tests/test_hooks.py 第二轮复现 14 个合并命令反例

只接受真实插件路径 pr-check 与同仓同编号平台合并的 &amp;&amp; 串联。核对当前工作树 HEAD，禁用管理员、自动、跳过 CI 和顺带清理选项。钩子不访问网络。

<a id="bb-3b2efea5bb05ea00"></a>
## 新任务先核对远端默认分支，禁止借工作树继续写主分支

Agent 决策 · tests/test_worktree.py 中不相关功能、双远端和主分支独立目录三个旧版反例

查本地已获取的唯一远端 HEAD，不主动访问网络。多远端或默认分支不明时显式给 --base。纯本地保持 HEAD。复用已有任务不重新选择起点。

## 用户批准的最终定义

依据需求确认项 `delivery-fields`、`ci` 和 `approval`。下面记录批准范围内的最终输入、输出和工作流定义，运行时以对应源码和平台实际返回为准。

### 确认事项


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

### 推送和平台核对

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

### 本仓库 PR 检查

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

### 实际输入形式

```text
bb ask TOPIC KEY --stage STAGE --question QUESTION --options OPTIONS [--supersedes KEY]
bb decide TOPIC user CHOICE --why REASON --source SOURCE --resolves KEY [--against REJECTED] [--tech DETAILS]
bb preflight REMOTE/BASE --title TITLE --quiz passed|skipped|no-points [--docs-base REF] < BODY
bb pr-check github|gitlab NUMBER --repo OWNER/REPO --base BASE [--remote REMOTE] [--host HOST] [--source-repo SOURCE] [--docs-base REF] [--check NAME ...]
bb verify-merge github|gitlab NUMBER --repo OWNER/REPO --base BASE [--remote REMOTE] [--host HOST] [--source-repo SOURCE] --requirement TOPIC ...
```

- 对应代码仓库与目标分支以已读取的 Git 远端配置、远端跟踪提交与平台字段交叉核对。只在命令明确要求时调用 gh 或 glab。返回失败时退出码为 2，不能继续合并。
- GitHub 在一次只读查询中读取分支、最后提交、检查、最新有效审核与讨论。点名检查必须各有一项成功。GitLab 按请求读取差异版本、审批、账号、作业与目标分支，再读请求排除期间变更。即便不指定具体 GitLab 作业，也必须查到实际成功的作业。缺少足够证据时均不放行。
- 只使用平台可识别的账号类型。未核实账号、机器人、作者、旧版本批准均不计。本地钩子无法取代平台在写入瞬间的保护。

### 本仓库 CI

```yaml
name: BB-Spec CI

on:
  pull_request:

permissions:
  contents: read

jobs:
  test:
    name: BB-Spec / Python ${{ matrix.python }}
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    strategy:
      fail-fast: false
      matrix:
        python: ["3.9", "3.13"]
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: ${{ matrix.python }}
      - name: Run tests
        run: python -B -m unittest discover -s tests -v
```
