# 从需求到 PR 的流程对照

对照 [bb-spec 16.4.0 的固定版本](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855)，覆盖 [11 个工作流入口及其分支](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855/plugins/bb-spec-workflow/skills)、[角色和交接](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855/plugins/bb-spec-workflow/agents)、[通用规则和钩子](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855/plugins/bb-spec-core) 及[流程回归用例](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855/tests)。基线是 bb-codex 1.1.0。具体选择和原因见[本次需求](../.bb-spec/docs/prd/2026-12-23.reviewed-delivery/OVERVIEW.md)。

## 跨阶段容易遗漏的决定

所有开发入口都先做[开工确认](../plugins/bb-spec/skills/bb-spec/references/document-review.md)。主会话同时展示需求和技术栈两份 Markdown 的链接与版本。用户明确通过两份当前文档后才写开发计划、制作原型、编写测试和实现。恢复任务时重新核对版本与用户答复。

| 环节 | 要确认、核对或保留什么 | 在 Codex 中从哪里接续 |
|---|---|---|
| git-clone | 多个地址可能是一个工作区或多个项目。先核对目录、文档归属、各仓账号和基线，避免写到错误项目 | [接入](../plugins/bb-spec/skills/bb-spec/references/setup.md)与[工作树](../plugins/bb-spec/skills/bb-spec/references/git.md) |
| prd | 先查有无相同能力、旧决定、非目标与冲突。导入材料按出处编号，每项有去向。明确目标后再决定新技术、影响结果或数量级的算法 | [需求](../plugins/bb-spec/skills/bb-spec/references/design.md)、[追溯](../plugins/bb-spec/skills/bb-spec/references/context.md)。区分用户指定、采纳建议和 Agent 判断 |
| prototype | 先定设计规范，再对照现状确认页面操作、变化状态及例外。审美确认与功能验收分别记录 | [原型](../plugins/bb-spec/skills/bb-spec/references/acceptance.md)。尊重项目对浏览器、数据和操作环境的限制 |
| plan | 对照已批准的技术、依赖和并行计划。表、接口、数据格式、配置逐字段列出差异和最终定义。决定改变就重查关联步骤 | [计划](../plugins/bb-spec/skills/bb-spec/references/design.md)与[模板](../plugins/bb-spec/skills/bb-spec/references/templates.md)。最终定义随 TECH 留存 |
| exec | 测试以外部预期为准，能运行且断言因目标行为失败才算复现。实现遵守已确认的定义。逐项只读复核，重试有上限 | [执行](../plugins/bb-spec/skills/bb-spec/references/delivery.md)、[进度](../plugins/bb-spec/skills/bb-spec/references/persistent.md)。验证文件变化后重新验证 |
| revise | 确定本窗口的任务，分清实现、计划、需求、预期改变。查全同根因路径，无关发现另列。记录触发、漏检、修法和回归 | [修订](../plugins/bb-spec/skills/bb-spec/references/delivery.md)。基线上的历史 PRD 冻结，另开主题关联 |
| test-api | 先核对服务、隔离数据、测试专用端点、初始化和清理。共享状态串行，依赖失败要报告 | [专项验收](../plugins/bb-spec/skills/bb-spec/references/acceptance.md)。`cases` 只校验和排序，真实调用另留结果 |
| test-webview | 按实际浏览器能力和项目权限验证操作、可观测结果及清理。受阻的步骤逐项标出 | [网页用例](../plugins/bb-spec/skills/bb-spec/references/webview-testcase-format.md)。未实测不能用静态检查替代 |
| doc-update | 区分文档过期、需求漂移、实现违规和规则冲突。现状进项目说明，决策和批准的最终定义进本次需求 | [文档同步](../plugins/bb-spec/skills/bb-spec/references/delivery.md)。保留断点证据，已完成主题默认隐藏 |
| quiz | 推送前给出答题或明确跳过的选择。选功能、算法、分支判断中误解代价最大的至多三点。区分答错和实际交付偏差 | [理解检查](../plugins/bb-spec/skills/bb-spec/references/git.md)。文件变化只重查相关题，未处理的偏差阻止推送 |
| git-push | 分仓核对账号、目标和最新基线。全量验证、理解检查、只读自查、处理发现、写六段正文。只推工作分支，复用同源同目标请求 | [平台交付](../plugins/bb-spec/skills/bb-spec/references/git.md)。核对同一提交的 CI、独立审核、授权。平台合并后回查远端历史和 `Requirement:` |

## 保留原因，按宿主条件执行

- [技术决策的原始需求](https://github.com/0xBB2B/bb-spec/blob/19a8ec7c98e1169c1010be6fdeaf4680880f6855/.bb-spec/docs/prd/2026-12-10.tech-decisions/OVERVIEW.md)指出，若选择只写在计划或问答中，删计划后就查不到理由。需求对齐和计划确认分别留证，拒绝、授权、改选和未决要能区分。下一次先查 `recall` 和相关提交，再读现行实现。
- 原版测试、实现、需求审查、分支自查、调查、脚本、原型、网页验收八个角色分别有输入和产出。[Codex 角色](../plugins/bb-spec/skills/bb-spec/references/delegation.md)按授权使用。单会话分阶段复核不能冒充独立审核。长任务等实际结果，保留证据，清理仅限本次资源。
- 原版可以选择普通分支，Codex 项目按已确认的策略，写入前定位独立工作树。默认保留分支、目录和任务历史。分仓交付逐一检查，上游未合并时不得把下游当作已就绪。
- 原版 [git-push](https://github.com/0xBB2B/bb-spec/tree/19a8ec7c98e1169c1010be6fdeaf4680880f6855/plugins/bb-spec-workflow/skills/git-push) 的合并和清理分支按本项目要求收紧。无 CI、无有效审核、平台拒绝或证据不完整时停在 PR/MR。合并、发布、清理是三项独立授权。不得退回本地合并、直接推主线或管理员绕过。
- 规范包按实际路径和标签叠加。新项目的网页登录按已选的 HttpOnly Cookie 默认值处理，旧项目先查既有方案。工作流无需预设框架、语言或游戏引擎。

## 哪些由程序检查

- 自动测试覆盖工作树和主分支命令、需求与缺陷记录、待确认项、交付正文和平台响应。解析器、命令钩子及 CI 都有明确作用范围。
- 授权是否真实、用户是否理解、说明是否准确、测试是否覆盖业务、审核意见是否已妥善处理，需要逐项读原文和验收证据。平台规则负责保护其他客户端和未触发钩子的操作。
- 真实远端演练只到当前 PR 的 CI。GitLab 和合并后的异常路径用模拟响应与临时 Git 仓库覆盖，不为测试合并真实主分支。
