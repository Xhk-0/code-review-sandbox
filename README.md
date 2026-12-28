# code-review-sandbox

公开的**代码测试 / 审核演练仓库**：用于跑自动化测试、静态安全扫描与 PR 审查流程验证。不存放任何隐私或经营数据。

## 本仓库做什么

| 能力 | 实现 |
|---|---|
| 单元测试 | GitHub Actions `CI`：push / PR 自动跑 `pytest` |
| 安全扫描 | 原生 **CodeQL**（Python）静态分析 |
| 依赖安全 | **Dependabot**（pip + GitHub Actions 每周检查） |
| 清理规则 | PR 关闭 / 手动触发时自动清理构建产物、测试数据与已合并分支；详细规则见 [`docs/CLEANUP-RULE.md`](docs/CLEANUP-RULE.md) |

## 审核测试完成后清理数据（硬规则）

> **任何审核 / 测试流程完成后，必须清理本次产生的临时数据**：测试数据、缓存、构建产物、临时分支、日志与 Actions artifacts 均不得残留；仓库只保留源码、测试用例、工作流与规则文档。
> 完整定义、清理范围与保留期见 `docs/CLEANUP-RULE.md`。自动清理见 `.github/workflows/cleanup.yml`。

## 本地使用

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## 目录

```
src/                 示例被测代码
tests/               pytest 用例
.github/workflows/   ci.yml / codeql.yml / cleanup.yml
.github/dependabot.yml
docs/CLEANUP-RULE.md 清理规则
```
