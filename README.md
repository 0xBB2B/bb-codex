# BB-Spec · Codex 版

[项目主页](https://0xbb.me/bb-codex/) · [工作流示例](https://0xbb.me/bb-codex/#workflow) · [安装与接入](https://0xbb.me/bb-codex/#install)

`bb-spec@0xbb` 把开发约束、需求、测试、实现和复核放在一个 Codex 插件里。可以从已有的 `.bb-spec` 项目接着做，也可以只用需要的技术规范。长任务把目标、进度和证据留在项目中，换会话后可核对再继续。

## 安装

需要支持插件的 Codex 客户端、Python 3.9 或更高版本和 Git。插件脚本只用 Python 标准库。平台核验另需已登录对应仓库的 GitHub CLI（`gh`）或 GitLab CLI（`glab`）。可直接从 GitHub 安装。

```sh
codex plugin marketplace add 0xBB2B/bb-codex
codex plugin add bb-spec@0xbb
codex plugin list --marketplace 0xbb
```

从本地源码安装时，在本仓库根目录把第一条命令换成 `codex plugin marketplace add "$PWD"`。同一个 `0xbb` 市场只需选择一种来源。

看到 `bb-spec@0xbb` 已安装并启用后，在目标项目新开会话。桌面端若未刷新，重启客户端。首次使用自动检查时，在 Codex CLI 输入 `/hooks`，或在桌面设置的 Hooks 中审阅三个钩子。钩子是特定事件发生时调用的本地脚本，未信任时不会运行。[官方插件说明](https://developers.openai.com/plugins/build/plugins) · [钩子与信任](https://learn.chatgpt.com/docs/hooks)

桌面端可用 `@` 选择 **BB-Spec**，命令行可用 `$` 选中 `bb-spec:bb-spec`。下面是可以直接发给 Codex 的请求。

```text
$bb-spec:bb-spec 接入当前项目，保留已有项目规则，列出可用规范。
```

每个项目通常只需接入一次。接入会按需创建 `.bb-spec.yaml`、缓存忽略文件，并给项目 `AGENTS.md` 追加开发指引。重复接入保留已写内容。之后可直接描述开发任务，想明确指定时再点名技能。只想试一次，可以跳过接入，直接指定技能和任务。

## 在 Persistent 下开发

桌面端选择 **GPT-6.3 Astra**，点推理滑块旁的 **∞**，确认显示 **Persistent**。若没有按钮，先在常规设置启用该功能。模式由客户端控制，插件沿用现有模型、权限与审批。参见 [OpenAI 持续工作说明](https://learn.chatgpt.com/docs/long-running-work?surface=app#app-use-persistent-mode)。

```text
按 BB-Spec 做完订单导出。只导出当前筛选且有权限查看的订单，顺序与列表一致。
沿用现有技术栈。先给我看需求和技术栈两份文档，等我确认后再开发。不要提交或推送。
```

中途可以追加“再覆盖空列表，原有要求保留”。恢复时可说“继续订单导出，先核对断点和真实改动”。明确交付范围内的工作会接续推进。涉及未决的产品取舍、未获授权的外部操作或无法验证的必要条件时，先完成其他独立工作，再报告缺口。

### 开工前你会收到两份 Markdown

新项目、功能迭代、修复和重构都会在同一条消息中给出两份可编辑的文件链接和版本。文件位于 `<base_dir>/docs/prd/<主题>/`。

| 文件 | 你可以核对和调整的内容 |
|---|---|
| `OVERVIEW.md` 需求文档 | 目标、范围、不做什么、约束和逐条验收标准。例如“R1 只导出最近 30 天”。 |
| `TECH.md` 技术栈文档 | 现用技术、版本依据、保留或更换的建议、可选方案和代价。沿用现有技术也会列清单。 |

Codex 分别询问通过、修改或暂缓。你可以一次明确批准两份，也可以回复“需求通过，T2 改用 XLSX”。如果只影响技术栈，就只重审技术栈。两份当前版本都得到明确批准后才写开发计划、原型、测试和代码。直接编辑文件、恢复会话时也会核对版本。

仅咨询、审查、整理文档或执行平台操作按委托范围处理。文档批准和推送、合并、发布的授权分开。[查看两份模板](plugins/bb-spec/skills/bb-spec/references/templates.md) · [开工确认和旧任务续作](plugins/bb-spec/skills/bb-spec/references/document-review.md)

### 开发时发生什么

1. 先查相关需求、旧决定、已知缺陷和当前代码。只问原因或审查时保持只读。
2. Git 项目在写需求、测试或代码前创建独立工作树，默认位于 `~/.bb-spec/worktrees/<项目>/<主题>/`，分支为 `bb-spec/<主题>`。已有 Codex 工作树时核对后复用。任务完成默认留下分支和目录。已有任务以原工作树为准，新任务核对远端默认分支和起点。
3. 先按上面的流程确认两份文档。涉及其他取舍时，用当前可用的 [Codex 提问工具](plugins/bb-spec/skills/bb-spec/references/questions.md)列出选项和影响。需求对齐后确认新技术和关键算法，计划时展开表、接口、格式和配置字段。你已经决定或授权的部分直接记录。预选和超时都不代表同意。
4. 用户决定、Agent 自主判断及其理由分栏保存在同一份需求文档 `OVERVIEW.md`。技术明细在同目录的 `TECH.md`。修复任务还记录触发条件、根因、修法、回归依据和原始出处。进度表用于续作。未答问题按编号保留，换会话能查到，不能当作已完成。

### 新建 GitHub 仓库

委托 BB-Spec [创建 GitHub 仓库](plugins/bb-spec/skills/bb-spec/references/github-repo.md)时，默认只允许压缩合并，提交信息使用 PR 标题和正文。关闭自动合并和始终建议更新分支，开启合并后自动删除远端来源分支。创建后会回读核对。已有仓库保持原设置，本地工作树和分支默认保留。

### 把工作树的改动交给审核

```text
请推送本次功能分支并开 GitHub PR，跟进 CI 到出结果，保留工作树等审核。不要合并。
```

1. 本地验收通过后，核对本次工作分支、目标仓库、最新基线与授权。推送前可选择做最多三题的理解检查或明确跳过。`preflight` 会查干净工作树、提交说明、需求编号和 PR 草稿。
2. **只推工作分支**，创建或复用 GitHub PR / GitLab MR。要合回时，`pr-check` 必须确认当前提交的 CI 成功、至少一位非作者真人在平台批准这一提交、平台其他要求也满足。缺少检查、自批、旧提交批准和机器人批准都不能放行。
3. 明确获准后只在平台合并。`verify-merge` 再核对远端主线的提交和 `Requirement:` 标记。不在本地合入主分支再推送。保留工作树、清理和发布按授权分别处理。

[11 个流程入口对照](docs/workflow-audit.md) · [平台命令与核验](plugins/bb-spec/skills/bb-spec/references/platform.md) · [GitHub / GitLab 主分支保护建议](docs/branch-protection.md)

钩子只覆盖客户端传给它的操作。更新插件后需要在客户端复核已变更的钩子。要让其他终端和网页也遵守相同限制，请由仓库管理员配置分支保护。

### 下次直接问原因

在原项目新开会话可以直接说“上次为什么按这个顺序导出，谁定的？”或“上次漏单是怎么造成的，当前分支修了没有？先查，不改代码。”想明确指定时在请求前加 `$bb-spec:bb-spec`。

插件会按功能、文件或代码行[查原文与提交记录](plugins/bb-spec/skills/bb-spec/references/context.md)，把其他工作树里的记录单独标出。旧版项目已有的 `features:`、`Requirement:`、PRD、TECH 和修复提交正文都可以作为依据。找不到的原因会说明缺口。

### 常用任务

| 需要做什么 | 可以直接这样说 | 入口参数 |
|---|---|---|
| 只整理需求或计划 | 导入这份需求，列出冲突，先不要改代码 | `prd`、`plan` |
| 完整开发或断点续作 | 从上次没通过的步骤继续，直到验收 | `exec` |
| 修复和文档核对 | 复现并修复这个问题，检查同一根因的其他入口 | `revise`、`doc-update` |
| 做原型和专项验收 | 做原型给我确认，或按用例验收现有页面和接口 | `prototype`、`test-webview`、`test-api` |
| 取代码、理解检查、推送 | 只检查分支改动和验收缺口，不推送 | `git-clone`、`quiz`、`git-push` |

这些是同一技能里的任务类型，可跟在技能名后面。它们不注册全局斜杠命令。提交、推送、开 PR、合并等操作只在相应授权范围内进行。

默认在当前会话分阶段完成。需要分工时，可以明确说“让独立的测试、实现、复核角色分别处理”。[8 个可选角色](plugins/bb-spec/skills/bb-spec/references/delegation.md)沿用当前模型配置。不同上下文仍可能共享文件权限，不能视为访问隔离。

## 内置和扩展规范

| 包 | 何时使用 |
|---|---|
| `frontend` | 请求、状态管理、错误展示。可用于非 Vue 前端 |
| `vue` | Vue 文件或最近的包清单声明了 Vue。新前端未指定选型时可用 `new-frontend` 讨论方案 |
| `go` | Go 代码分层、测试组织、版本和依赖约束 |
| `backend` | 按需选择 `rest`、`database`、`auth`、`authz`、`config`、`observability`、`service` |

通用开发约束独立于技术栈。单个项目可以同时使用多种语言。按文件和已注册的标签选规则，未识别的栈沿用项目约定。`--tag` 的可选值来自 `status`，不要填写业务需求名。

**新增规范只需清单和 Markdown 正文**。把一个包放入下列任一位置，按 [扩展格式](plugins/bb-spec/skills/bb-spec/references/setup.md) 写适用范围、例外和验证方法。

| 使用范围 | 放置位置 |
|---|---|
| 仅当前项目 | `<base_dir>/packs/<包名>/`，默认 `.bb-spec/packs/` |
| 个人多个项目 | `~/.bb-spec/packs/<包名>/`，可用 `BB_SPEC_HOME` 指定个人根 |
| 作者随插件分发 | `plugins/bb-spec/skills/bb-spec/packs/<包名>/` |

[Godot 4 与 GDScript](examples/packs/godot) 和 [Rust](examples/packs/rust) 是可选示例，复制到相应目录后才参与匹配。可在项目 `<base_dir>/rules.json` 写 `{"disable":["vue","go/golang-testing"]}` 按包或单条禁用。不同来源用不同包名，重复名称会报错。

## 在源码目录试用工具

以下命令在本仓库根运行。`check` 检查规范包，`rules` 显示规则来自哪里，`status` 查看项目和任务。操作其他项目时在子命令前加 `--root "/目标项目"`。

```sh
BB="$PWD/plugins/bb-spec/skills/bb-spec/scripts/bb.py"
python3 -B "$BB" check
python3 -B "$BB" rules --file web/src/Login.vue --tag auth
python3 -B "$BB" rules --file internal/service/order.go --tag rest --show
python3 -B "$BB" status
python3 -B -m unittest discover -s tests -v
```

`--show` 包含正文。完整命令见 `python3 -B "$BB" --help`。安装后一般由技能调用这些工具，不要求开发者手动记进度。

## 记录、升级和限制

- 旧版 `.bb-spec.yaml` 的 `base_dir` 可沿用工作区内相对路径，含 `./`。需求在 `<base_dir>/docs/prd`，计划和 `PROGRESS.md` 在 `<base_dir>/docs/plan`，专项用例在 `<base_dir>/docs/test`。旧版表格可识别、人工接续，脚本不重写旧格式。
- 新记录按步骤保留证据。`green --file` 可绑定已测文件，内容改变后会提示重新验证。`finish` 还会检查双方决策、技术记录的链接和修复任务的根因。记录是否真实、是否漏记仍需对照原始证据核实。
- 新工作树基于已提交的代码，保留原目录的用户改动。单仓项目尚未提交的独立规范包和本地禁用列表可只读使用。Git 仓库需要有首次提交和可写的独立目录。钩子只检查 Codex 实际传递的事件，包括可识别的补丁和部分写文件命令。
- 从 GitHub 安装时，先执行 `codex plugin marketplace upgrade 0xbb` 刷新市场。从本地安装时，先更新源码目录。再执行 `codex plugin add bb-spec@0xbb` 并新开会话，改过的钩子需重新审核。
- 卸载用 `codex plugin remove bb-spec@0xbb`。个人与项目规范、既有文档和项目指引保留。
- [迁移边界与测试](docs/verification.md) · [断点与持续执行](plugins/bb-spec/skills/bb-spec/references/persistent.md) · [项目接入与扩展](plugins/bb-spec/skills/bb-spec/references/setup.md)

基于 [0xBB2B/bb-spec 16.4.0](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855) 移植。遵循 [MIT 许可证](LICENSE)。
