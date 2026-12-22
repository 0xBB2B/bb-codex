# Vue 项目约定

## 适用范围

适用于 Vue 模块和用户尚未指定技术栈的新前端。明确选择了其他框架，按该框架和项目约定处理。既有项目不因启动新功能更换框架、构建工具或包管理器。

## 技术选择

| 维度 | 新项目首选 | 约束 |
|---|---|---|
| 框架 | Vue 3 | 新代码采用组合式 API，既有页面维护尊重原风格 |
| 语言 | TypeScript | 单文件组件使用 `<script setup lang="ts">`，明确选 JavaScript 时按用户选择 |
| 构建 | Vite | 使用 Vue 官方集成方式，按项目配置核对开发和生产构建 |
| 样式 | Tailwind CSS | 优先使用工具类和项目设计变量 |
| 包管理 | Bun | 先查项目锁文件和自动构建命令 |

这些是建议的起点。引入前按[新技术和版本](../../references/core.md)核对是否已获授权和当前兼容版本，记录选择依据。除非需求或已有架构需要，避免增加第二套状态库、请求库或样式体系。需要解释原因时用项目语言写 JSDoc 或 TSDoc。

## 安装和验证

- `bun.lock`、`bun.lockb` 用 Bun，`package-lock.json` 用 npm，`pnpm-lock.yaml` 用 pnpm，`yarn.lock` 用 Yarn。工作区先检查最近的包和根清单的 `packageManager`、工作区配置与 CI。
- 同一包发现相互冲突的锁文件时先确认实际使用者。不同独立应用各用一套可以并存。未经授权不得删用户的锁文件或迁移工具链。
- 用选定的同一工具安装、运行和更新锁文件。已有项目尽量用锁定安装，检查依赖改动能否解释每处锁文件变化。
- 新项目确认选型后，可用 `bun create vite <项目名> --template vue-ts` 起步。引入 Tailwind 时核对[官方 Vite 集成](https://tailwindcss.com/docs/installation/using-vite)，验证生产样式也生效。
- 按项目现有脚本跑类型检查、组件测试与构建。涉及界面交互时，按[专项验收](../../references/acceptance.md)对应到用户操作和可观察的结果。
