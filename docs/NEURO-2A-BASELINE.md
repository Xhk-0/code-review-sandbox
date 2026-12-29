# 类脑第二大脑 · 阶段 2A 实现基线

> 记录时间：2026-12-29（Asia/Shanghai）。范围：仅 `code-review-sandbox` 仓库内阶段 2A。
> 本文件是审核仓库内的实现基线记录，不替代、也不改写桌面阶段 1 交付文档。

## 1. P1-1 双路径映射（锁定口径）

经项目维护者确认，审核仓库与生产插件之间的文件映射为：

| 审核仓库路径（本 PR 的实现/审核路径） | 本机生产路径（2B 验收后才允许回写） |
|---|---|
| `src/kb_viz_host.js` | `dsh-kb-viz/src/index.js` |
| `src/kb_viz_client.js` | `dsh-kb-viz/src/client.js` |
| `src/kb_viz_*.py` | `dsh-kb-viz/kb_viz_*.py`（生产根目录） |

由此，阶段 1 蓝图中应使用的真实生产路径为：

- `src/index.js`（宿主；对应审核仓库 `src/kb_viz_host.js`）
- `src/client.js`（客户端；对应审核仓库 `src/kb_viz_client.js`）
- `kb_viz_parts.py` 与 `kb_viz_data.py`（生产根目录 Python 文件）

不存在的 `src/kb_viz_host.js`、`src/kb_viz_registry.py`、`src/kb_viz_client.js` **不得作为生产改造目标**。本轮 2A 不修改上述任何生产文件；2B 另行验收授权。

## 2. P1-2 阈值下限修复（覆盖阶段 1 蓝图 §5.7 的旧公式）

旧公式 `θ_i = clamp(θ_base − 0.10·S_i, 0.35, θ_base)` 对 `sensory(θ_base=0.30)` 形成 `lower > upper` 的倒挂。2A 起统一改为：

```text
θ_min(θ_base) = min(0.35, 0.70 · θ_base)
θ_i = clamp(θ_base − 0.10 · S_i, θ_min(θ_base), θ_base)
τ_i = τ_base · (1 + 0.50 · S_i)
S_i = 0.45·I_imp + 0.25·I_conf + 0.20·I_risk + 0.10·I_recent
```

其中 `θ_min(θ_base) ≤ θ_base` 恒成立。默认区域参数：

| 区域 | θ_base | θ_min | 每步 top-k |
|---|---:|---:|---:|
| sensory | 0.30 | 0.21 | 8 |
| hippocampus | 0.50 | 0.35 | 5 |
| cortex | 0.65 | 0.35 | 6 |
| frontal | 0.90 | 0.35 | 3 |
| amygdala | 0.75 | 0.35 | 3 |
| thalamus | 0.40 | 0.28 | 4 |
| cerebellum | 0.60 | 0.35 | 4 |
| motor | 0.60 | 0.35 | 4 |

`sensory` 在 `S_i=1` 时 `θ_base − 0.10·S_i = 0.20`，而下限为 `0.21`，因此夹逼后为 `0.21`，不会出现 `θ_i > θ_base`；`S_i=0` 时保持 `0.30`。

**LTP/LTD 只作用于突触权重，不提供任何阈值学习接口**；2A 没有任何写阈值的持久化路径。

## 3. P2-3 `x_j(0)` 初值定义（补齐蓝图 §5.3）

```text
Seeds(q) = top-8 个 b_i(q) > 0.5 且 gate_i=1 的节点（同分按 b 降序、id 升序确定性截断）
x_j(0) = 1  若 j ∈ Seeds(q)
x_j(0) = 0  其他
I_i(t) = b_i(q) + g_i(q) · Σ_{j→i} w_eff(j→i) · x_j(t−1) · gate_i
x_i(t) = 1  iff  I_i(t) ≥ θ_i 且 gate_i=1 且非 quarantine，且通过区域 top-k 与全局预算
```

- 传播步 `t = 1..3`（`max_hops=3`）；`x_j(0)` 仅由查询种子确定，不由历史活动或文件状态决定。
- `g_i(q) = clamp(0.8 + 0.6·r_i(q), 0.8, 1.4)`；`r_i` 复用同一次查询的 `b_i` 相关度，仅本次查询有效，不落盘。
- `Seeds(q)` 至多 8 个；每步按区域 top-k 保留；全局 `max_fired=12`（按 `t≥1` 真正越过阈值的去重节点计数，种子不直接计入 fired）；扩展边预算累计 ≤200。
- `inhibit` 显式负反馈按 `w ← w − η_LTP·E·r·(1−|w|)·sign(polarity)` 缩小权重幅度；`reinforce` 按 LTP 公式放大权重幅度，均夹逼到 `[-1,1]`。E 缺省时，显式反馈的命中边视为 E=1（因为该事件本身声明了共激活）；调用方可传精确 eligibility trace。

## 4. 阶段 2A 实现范围

- 新增 `src/kb_viz_neuro.py`：纯 Python 标准库、无常驻服务、无第三方依赖；只读算法不触碰文件系统；显式反馈写入仅限调用方传入的 `{dataDir}/neuro/`（`state.json`、`events.jsonl`）。
- 新增 `tests/test_kb_viz_neuro.py`：用合成元数据与 `tmp_path`，不包含任何真实知识库正文、业务数据、凭据或私有路径内容。
- 写入契约：`state.json` 原子替换（临时文件 + `os.replace`），`events.jsonl` 追加入口带幂等 `event_id`；重复事件不重复加权；状态损坏可回退到基线并标记 degraded；kill switch 不调用神经逻辑。
- 只读激活不写任何文件（包括不写审计、不写缓存）；`decay`/`prune`/`consolidation` 只返回候选，不删除、不改写任何 KB/记忆文件；2A 不调用 `kb_viz_data`、`kb_memory` 或生产 CLI。

## 5. N01–N27 覆盖边界

2A 测试覆盖纯算法、只读、隐私、幂等、熔断、缓存、kill switch 与可回滚边界：

| 编号 | 2A 状态 | 说明 |
|---|---|---|
| N01–N23 | 2A 覆盖 | 全部以合成数据 + `tmp_path` 自动化测试 |
| N24 | 既有回归 | 由现有 `test_kb_viz_data.py` 等覆盖旧 `orphans/duplicates/health` 口径；2A 不改 `kb_viz_data.py` |
| N25 | 延后至 2B/3 | 涉及插件现有工具/页签/零件与 `view-neuro`/宿主集成；2B 视图形态已锁定为改造现有「关系图」，不新增零件，本仓库 2A 不测宿主 |
| N26 | 2A 覆盖（机器相关） | 1000 节点/5000 边合成图激活耗时与预算上限；记录实测值，不把本机数字声称为生产 SLA |
| N27 | 2A 覆盖（引擎级） | 只读激活→解释→无文件变更；显式反馈→状态更新→回滚；不涉及 JS/UI |

**延后/未验证声明**：2A 的 pytest/CodeQL 通过不等于插件宿主、路由、工具注册、前端页签或真实知识库已集成验证；这些属于 2B/阶段 3，须另行实跑并留证。

## 6. 参数来源

区域阈值、top-k、关系权重、可塑性参数来自 `04_类脑第二大脑架构与模块映射规范_v1.0.md` §5；本文件只记录本轮已授权的 P1/P2 修订与实现口径，不新增生物学主张。
