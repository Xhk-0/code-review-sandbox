# 吞噬进化流水线（dsh-kb-viz）

本文记录插件市场检索、知识摄入胶囊、WorkBuddy 入库与模型每日进化的约定与操作命令。
所有写入都发生在 `dsh-kb-viz` 自己的数据目录（默认 `~/.dsh/kb-viz-evolution`）；知识库正文只由 WorkBuddy 通过独立 CLI 写入。

## 1. 市场适配器与配置

可用来源（`kb_viz_devour.py providers` 可查看启用状态）：

| id | 说明 | 备注 |
|---|---|---|
| `github` | GitHub 仓库搜索，经由 `gh` CLI | 代理只注入子进程环境（`ghProxy`），不改系统设置 |
| `gitcode` | GitCode / AtomGit 匿名搜索 | 结果链接指向 atomgit.com；文件抓取默认关闭（`markets.gitcode.fetch`） |
| `dshmarket` | `dsh-plugin-catalog` 索引 | 本地 6 小时 JSON 缓存，支持过期回退；可配置 `index_url` |
| `npm` | npm registry 搜索 | tarball 只读抓取默认开启，校验 shasum / integrity |
| `openvsx` | Open VSX 扩展市场匿名只读搜索 | 链接到规范扩展页；不抓取/不执行；默认不进入 `ranked`，需显式加入 `ranked.providers` |
| `ranked` | 并发聚合排序 | 合并去重、隔离单个市场失败、按配置顺序合并保证结果确定 |
| `local` | 本机 profile 已装插件 | 仅元数据与本地路径 |

可选的市场覆盖配置（JSON，不保存任何凭据）：

```json
{
  "markets": {
    "gitcode": { "enabled": true, "timeout": 20, "fetch": false },
    "dshmarket": { "enabled": true, "cache_ttl": 21600 },
    "npm": { "enabled": true, "fetch": true, "tarball_hosts": ["registry.npmjs.org"] },
    "ranked": { "enabled": true, "per_provider": 8, "max_workers": 4, "provider_timeout": 45 }
  }
}
```

`ranked.max_workers` 控制并发数（1–8，默认 4）。合并顺序始终按 `providers` 配置，不随网络完成先后变化。
`ranked.provider_timeout` 限制整体等待时间（默认 45 秒）；超时的来源记为失败，其余结果照常合并返回。

## 2. 待审核知识胶囊

`kb_viz_devour.py` 生成三类胶囊，均位于 `<data-dir>/capsules/<capsule-id>/`，包含
`capsule.md`、`manifest.json` 与 `checksums.sha256`（SHA-256 校验，`ingest` 会验证）：

- `capsule`：拆解来源插件后的结构化摘录；
- `market-capsule`：一次市场搜索的公开元数据；
- `evolution-capsule`：最近一次模型进化运行（`<data-dir>/evolution/last-run.json`）的提案与出处；
  模型 `run` 成功后默认自动生成（`evolutionStageCapsule` 可关闭）。

相同材料重复生成会按内容摘要去重。胶囊只是待审核草稿，来源描述和模型文本都按不可信数据处理。

## 3. WorkBuddy 入库 / 提案交接

```bash
# 只读查看待入库 / 已入库 / 冲突胶囊
python src/kb_viz_ingest.py scan --capsules-dir <data-dir>/capsules --kb-root <知识库根目录>

# 只读交接包：胶囊状态 + 零件提案摘要 + 精确命令
python src/kb_viz_ingest.py handoff --data-dir <data-dir> --kb-root <知识库根目录>

# 同一只读交接包也可通过插件只读动作获取（GET 安全，不写知识库；UI 提供“WorkBuddy 交接”按钮）
python src/kb_viz_devour.py handoff --data-dir <data-dir> --kb-root <知识库根目录>

# 单胶囊 dry-run（默认不写）
python src/kb_viz_ingest.py plan <胶囊目录> --kb-root <知识库根目录>

# 人工审核后显式写入；幂等，遇到冲突不覆盖
python src/kb_viz_ingest.py apply <胶囊目录> --kb-root <知识库根目录> --apply
```

WorkBuddy 周期任务建议顺序：`handoff` / `scan` → 人工或 WorkBuddy 审核 → `plan`（必要时 `--body-file`
提供 curated note）→ 明确批准后 `apply --apply`。零件提案保存在 `<data-dir>/part-proposals.json`，
状态固定为 `proposed`，不可安装、不会自动启用，必须经过公开审核仓库的实现与 pytest/CodeQL 门槛。

WorkBuddy 侧尚未创建的周期任务可直接采用以下提示词模板与命令（只读扫描，不自动写入）：

```text
每轮先运行 python src/kb_viz_ingest.py handoff --data-dir <data-dir> --kb-root <知识库根目录>；
只处理 status=pending 的胶囊：逐个运行 plan 核对出处、许可证、链接与风险，必要时用 --body-file 提供 curated note；
仅在明确批准后对单个胶囊运行 apply --apply；遇到 conflict 或 invalid 立即停止并报告；
part-proposals.json 中状态为 proposed 的零件只做汇总与风险标注，不安装、不启用、不改静态目录；
最后输出本轮新增/已入库/冲突/提案变更摘要。
```

## 4. 模型与每日进化

宿主可选集成 `ctx.llm`、`ctx.agentDefaultModel` 与 `ctx.schedule`（服务缺失时自动降级）：

- `evolutionProvider` / `evolutionModel`：覆盖 DSH 默认模型选择；插件不保存 API 密钥。
- `evolutionProviders`：逗号分隔的远程市场子集（默认 `github,gitcode,dshmarket`；可包含 `npm`、`openvsx`、`ranked`，最多 5 个）。
- `evolutionQuery`：默认检索词。
- `evolutionStageCapsule`：模型运行成功后是否自动生成 `evolution-capsule`（默认开启）。
- `dailyEvolution` / `dailyEvolutionTime` / `dailyEvolutionTimeZone` / `dailyEvolutionPrompt`：
  注册每日调度任务，提示词调用 `kb_viz_evolution run`，并引导对最多两个可抓取候选执行
  `dissect` / `capsule` / `propose-parts`。调度提示词禁止执行下载代码、禁止启用提案、禁止写知识库。

模型输出只作为排序建议：响应必须是严格 JSON，且推荐链接必须与候选清单精确匹配，否则被忽略。
运行时会读取本地账本最近事件作为不可信历史上下文（`history_events` 记录条数），用于避免重复推荐并从历史经验学习；
默认模型选择兼容字符串与 `{id, name}` 对象（含嵌套 `selection`），缺少 `ctx.llm` 时状态明确标记 `llmReady=false` 且不尝试调用。

## 5. 审核边界

- 知识库写入只由 WorkBuddy 通过 `kb_viz_ingest.py` 显式完成；插件宿主不调用写入路径。
- 抓取与拆解只读，产物只进入隔离缓存与数据目录；不执行下载的插件代码。
- 代码变更与新零件必须走公开审核仓库 PR + pytest + CodeQL。
- 新零件只保存在 `part-proposals.json` 中作为提案，不修改静态目录，也不启用。
