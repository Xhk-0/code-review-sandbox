# 类脑第二大脑 · 阶段 2B 集成说明

> 范围：仅 `code-review-sandbox` 审核仓库内的阶段 2B 集成改动。本轮未修改生产插件目录、知识库本体、规则文件或定时任务。

## 1. 改动摘要

1. **旧图谱采样修复（`src/kb_viz_data.py`）**
   - 原 `prioritized[:max_nodes]` 沿用路径字母序，导致 `模板库`/`输出` 在大规模库中挤占 `高价值` 节点名额。
   - 新增 `_select_visible_nodes()`：按目录配额（`高价值` 70%、`模板库` 15%、`输出` 15%，不足时按优先级顺延补齐）+ 连通度（`in + out`）确定性选点，保持 `stats` 与 `health`（含 `orphans` / `duplicates` / `structural_duplicates`）计算口径 100% 不变（N24 零回归）。

2. **类脑桥接 CLI（只读计算 + 显式反馈，`src/kb_viz_neuro_cli.py`）**
   - 基于 `kb_viz_neuro.py` 与 `kb_viz_data.py`（`include_all_folders=True`，上限 2,000 节点 / 10,000 边）构建**全库内部图**（覆盖 8 脑区含根目录规则/索引与收件箱），并只读扫描可选 `memory_root` 的 JSON/JSONL 元数据（不调用 `kb_viz_memory.py`，无审计副作用）。
   - `status`、`activate`、`candidates`、`feedback` 均运行在全库内部图上；`graph` 动作在计算全库脑区计数后，按 `--max-nodes` / `--max-edges`（默认 120 / 400）裁剪前端展示切片。
   - 只读动作（零写盘）：`status`、`graph`、`activate`、`candidates`（`proposal_only: true`）。
   - 显式反馈写动作（仅写 `<data_dir>/neuro/`）：`feedback`（`reinforce` / `inhibit`，幂等 `event_id`）、`rollback`。
   - `state.json` 缺失按基线运行，损坏自动降级回基线并标记 `degraded: true`。

3. **宿主路由、Kill Switch 与工具写动作（`src/kb_viz_host.js`）**
   - `Config` 的正式契约是 `neuroEnabled`（默认 `true`）；为兼容阶段 1 蓝图旧名，`neuro.enabled=false` 也识别。任一设为 `false` 即触发 `kill_switch`，跳过所有神经逻辑且不启动 Python 子进程。
   - `/plugins/dsh-kb-viz/neuro` 复用既有 `blockedOrigin`、`jsonContentType`、`readBody` 门禁：`GET` 仅允许只读动作，`POST` 才允许前端人工点击发起的 `feedback` / `rollback`。
   - 按维护者 2026-12-29 拍板，`kb_viz_neuro` 工具保留 `feedback` / `rollback` 写动作，不额外限制；写入仍仅限 `<data_dir>/neuro/`，并由显式事件参数约束。
   - 不改动 `src/kb_viz_parts.py`，不新增 `view-neuro` 零件。

4. **现有「关系图」升级（`src/kb_viz_client.js` 中的 `StarGraph`）**
   - 保持既有 6 页签（不增第 7 页签）；放宽 `StarGraph` 前端采样至按连通度优先的前 120 个已连接节点。
   - 增加「基础星图 / 类脑分区」模式切换、8 脑区筛选、只读「神经激活」查询与路径高亮、选中节点脑区/阈值/显著性/激活解释、手动点击触发的显式反馈与撤销按钮，以及只读候选提案折叠区。
   - 全程仅使用既有主题 CSS 变量（无硬编码色值）；`kill_switch` 或异常时平滑回退基础星图。

## 2. 审核过审后的生产回写映射（待验收授权）

| 审核仓库路径（本 PR） | 生产插件目标路径 |
|---|---|
| `src/kb_viz_data.py` | `dsh-kb-viz/kb_viz_data.py` |
| `src/kb_viz_neuro.py` | `dsh-kb-viz/kb_viz_neuro.py` |
| `src/kb_viz_neuro_cli.py` | `dsh-kb-viz/kb_viz_neuro_cli.py` |
| `src/kb_viz_host.js` | `dsh-kb-viz/src/index.js` |
| `src/kb_viz_client.js` | `dsh-kb-viz/src/client.js` |

## 3. 维护者契约拍板记录（2026-12-29）

1. Kill switch 的正式键名确定为 `neuroEnabled`；旧 `neuro.enabled=false` 作为兼容别名保留。
2. `kb_viz_neuro` 工具不限制为只读，保留 `feedback` / `rollback` 写动作及既有显式事件参数，不新增额外确认门禁。
3. 神经激活与候选改跑全库内部图；视图展示仍按 `maxNodes` / `maxEdges` 裁剪。当前实现设内部安全上限 2,000 节点 / 10,000 边，超出时需再审查容量策略。

## 4. 未覆盖声明

- 本仓库无生产 DSH 运行时依赖（`@deepseek-ai/schemastery` / `@deepseek-ai/dsh-tools` / 桌面端浏览器 DOM），因此本轮通过 Python 全量回归（含 CLI 集成）、静态契约断言与 `node --check` 语法校验完成门禁；真实宿主冷启动、前端实绘与真实知识库联动留待 2B PR 合并与授权回写后的阶段 3 冒烟复验。
