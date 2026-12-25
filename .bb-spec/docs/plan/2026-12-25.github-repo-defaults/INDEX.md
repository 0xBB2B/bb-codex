# 新建 GitHub 仓库的 PR 设置

## 01-github-defaults

覆盖 [需求](../../prd/2026-12-25.github-repo-defaults/OVERVIEW.md) 的四项验收。无新依赖，八个字段的类型、取值和来源见 [TECH](../../prd/2026-12-25.github-repo-defaults/TECH.md)。

1. 在 `tests/test_distribution.py` 对技能发布包中的建仓配置做独立核对。核实字段集合、值和布尔类型，排除额外写入。
2. 更新 `SKILL.md`、建仓步骤和 `assets/github-pr-defaults.json`。区分成功创建与复用仓库，回读校验，明确远端自动清理与本地保留的范围。
3. 对照截图、GitHub 接口与合并流程，模拟成功、无权限与回读不符。用独立 Codex 环境检查安装内容，并跑全量回归。验证不创建或修改真实 GitHub 仓库。
