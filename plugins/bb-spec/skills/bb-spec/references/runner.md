# 接口执行约定

适用于已有 BB-Spec 测试环境。默认使用项目能运行的语言和工具，原生 Bun 项目可在 `<cache>/test-api-gen` 生成 `runner.ts` 与 `cases.json` 并运行 `bun run runner.ts`，不得未经批准新增运行时。用例与脚本分开，执行前审阅实际目标和脚本，不拼接可执行代码。

## 输入和顺序

- 先用 `bb cases api` 检查用例和依赖，`--show` 可输出排序后的完整 `cases`。输入只能含测试数据。将 INDEX 的 `env.backends` 和 `testEndpointsPrefix`（默认 `/test`）加入计划。缺服务、缺依赖、依赖成环、未知操作或未授权目标都在发请求前停止。
- 每个用例单独建立 `baseUrl`、`vars`、`lastResp`。严格按依赖顺序串行。上游非通过标 `skipped`，其余先 `setup` 后 `steps`，失败后停止业务步骤并在清理段执行 `teardown`。记录首个失败步骤和额外的清理错误。共用时钟无法复位时停止受影响用例。
- 只从已核实的测试地址构造请求。禁止凭用例中的跨域地址发送凭据，重定向也检查来源。变量仅在数据字段替换一次，缺变量或复杂表达式报错，不对字符串求值。
- 测试基于 Cookie 的会话时，每条用例独享一份 Cookie 存储，按域、路径、有效期和安全属性处理。请求携带项目需要的 CSRF 防护字段。不得在日志或输出中保存凭据。

## 操作映射

| 操作 | 行为 |
|---|---|
| `request` | 对路径、参数、头、正文或表单做变量替换。发送有超时的请求，保存状态、响应头、文本和可解析的 JSON。非 2xx 留给断言 |
| `expect` | 同时检查声明的状态、响应头、正文子串、JSON 字段。支持 `$.a.b[0].c`，缺失与 null 分开。陌生语法报错 |
| `extract` | 读取上一步响应，按显式映射保存变量。每个用例隔离，日志不输出凭据 |
| `advanceTime`、`resetTime`、`expireEntity` | 依次对应测试前缀下的 `/advance-time`、`/reset-time`、`/backdate`，按[接口协议](test-only-endpoints.md)发送 POST |
| `triggerJob`、`seed`、`cleanup` | 对应 `/trigger-job`、`/seed`、`/cleanup`。只操作本次测试数据，清理条件不得为空 |
| `waitFor` | 按 `interval` 有界执行 `request` 和 `expect`，达到 `timeout` 仍不满足记失败 |
| `sleep` | 真实等待不超过 5 秒。长时间业务流程使用逻辑时钟 |

## 输出与复核

`result.json` 记录 `startedAt`、`finishedAt`、`summary`（四种状态的数量与 total）、`results`。每个结果包括 `caseId`、`scope`、`category`、`status`、`durationMs`、`failedStep`（阶段、位置、动作、原因）、`skippedBy` 和脱敏证据。输出落盘后退出，有失败或异常返回非零。对照用例清单核对已执行数量、依赖跳过和清理结果。零用例、没有结果或清理异常都不能报告全量通过。
