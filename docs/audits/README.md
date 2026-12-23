# 架构一致性审计 · 汇总

> 审计对象：《[方案设计文档.md](../../方案设计文档.md)》（EdgeRouter 定稿）的 §1~§12 逐条，对照**真实代码**（main @ `9f233ca`、pytest **218 passed**）检查实现是否符合方案。
> 4 份审计报告全部由 dsh-superagent 按工单产出（#64~#67 → PR #70/#68/#69/#71），**只新增文档、未改业务代码**。
> 判定符号：✅ 符合 · ⚠️ 部分符合 · ❌ 不符合 · 🚫 设计有代码无（未实现）· 📝 代码有、方案未写（文档滞后）。

## 4 份报告

| 报告 | 对照章节 | 结论概览 |
|---|---|---|
| [01-boundaries-constraints.md](./01-boundaries-constraints.md) | §2 规模硬约束 · §3 边界（明确不做）· §4 两个抽象接口 · §9 过拟合审查 | ✅ 全部符合：零训练 / 本地统计 / 近零成本 / 退化安全 ✅；5 条「不做」均未违反；两个接口签名一致；无 per-pair 固定阈值。本机微基准 `route_step` **p99 ≈ 2.0–2.3ms**（< 10ms 红线）。⚠️ 缺 p99 回归测试 |
| [02-decision-calibration.md](./02-decision-calibration.md) | §5 两层架构 · §6 决策信号 · §8 自校准 | §5 两层流程 ✅；§6 只有「能力自评 8 维」✅，Wilson ⚠️、confidence margin/neg-entropy/难度 ❌、ABC ❌、相似度 🚫、隐藏态 🚫；§8 Wilson 公式 ✅ / ACI ✅ / 切片 K-means ✅ / **时延 EMA ❌** |
| [03-handoff-orchestration.md](./03-handoff-orchestration.md) | §7 降本三档 · §5 编排落点 | 决策层 ✅：三档优先级、`prefix_in_cache` 语义、`route_step` 三出口都对；⚠️ **KV 两档只有决策、没有数据面执行**；W1/W2 扩展 📝 代码有、方案未写；`handoff` 字段无数据面消费者 |
| [04-evaluation-status.md](./04-evaluation-status.md) | §10 评估方法 · §12 实现状态 · §1 场景与目标 | 纯函数骨架 ✅（gap_to_oracle / McNemar 含 Yates 校正 / drop-in device_log ✅）；⚠️ 真实三方对比 + 两步走缺；❌ 5 种强 baseline 未实现；§12 文档口径四处落后；§1 单/多设备路径 ✅（措辞建议） |

## 总体结论

**最关键的硬约束没有任何违反**：零训练、本地统计、近零成本（实测 p99 2.0–2.3ms）、退化安全、方案 §3 的五条「不做」、两个抽象接口——全部符合方案。两层决策主链（本机→端端卸载→端云兜底）与 Wilson 公式 / ACI / 切片 K-means 也逐项对得上。

**缺口集中在「信号接线」和「端到端可执行性」**：
- 多个信号/组件**实现了但没有接进 `route_step` 链路**（`signals.py` 置信度/难度/neg-entropy 零生产调用；ABC 投票未接线）；
- Wilson 的「设备×切片」统计容器与协议**签名对不上、无 adapter**；
- 方案里写了「时延 EMA」但**代码没有**；
- 降本三档的 KV 两档目前**只是决策字符串**（`CacheRegistry` 仅 Protocol；`DeviceDataPlane.send` 不接收 handoff 模式）——属既有分工 + T-15 后端阻塞；
- §10 评估的**可跑通端到端**尚未落地（缺 oracle/PAIR 策略、5 种强 baseline、P1/P2/H 数据与编排）。

## 缺口清单（不符合 / 部分符合 / 未实现）

| # | 缺口 | 类型 | 严重度 | 出处 |
|---|---|---|---|---|
| G1 | `signals.py`（`confidence_margin` / `neg_entropy` / `difficulty`）有实现但**生产零调用**；`route_step` 的 `confidence`/`difficulty` 是外部传入 float，提取算子未接线 | ❌ 不符合（未接线） | 高 | 02 §2 第 3 行 |
| G2 | **Wilson 统计容器与协议签名对不上**：`_Stats.wilson_lb(device_id, slice_id)` vs `SliceStats.wilson_lb(slice_id, z)`；无 adapter；`SliceStats` 只有「切片」一维，缺「设备×切片」容器 | ⚠️ 部分符合 | 高 | 02 §2 第 2 行 |
| G3 | **时延 EMA 未实现**（方案 §8 写了「时延：EMA」） | ❌ 设计有代码无 | 中 | 02 §3.3 |
| G4 | **相似度（语义嵌入）未实现**；只有 `hash_embed`（字符 n-gram）用于切片，排序用能力向量距离 | 🚫 未实现 | 中 | 02 §6-5 |
| G5 | **ABC 一致性投票未接线**（`consensus.py` 有实现，单步编排不含 fan-out，文档化取舍） | ❌ 未接线 | 低（既定取舍） | 02 §6-4 |
| G6 | **降本三档的 KV 两档只有决策、没有数据面执行**：`CacheRegistry` 仅 Protocol、`DeviceDataPlane.send` 不收 handoff 模式、无真实 KV 实现（受 T-15 后端阻塞） | ⚠️ 部分符合 | 中 | 03 §1.1 / §1.2 / §3.2 |
| G7 | **评估端到端未落地**：三方对比缺 oracle/PAIR 策略实现；5 种强 baseline 几乎没有实现（仅 2 个硬编码占位数字）；P1/P2(150)→H(20) 数据与两步走编排脚本缺 | ⚠️/❌ | 中 | 04 §10 |
| G8 | **缺 p99 时延回归测试**（p99 红线无 CI 守护；本次微基准 2.0–2.3ms 是一次性实测） | ⚠️ 测试缺口 | 低 | 01 §1.3 |

## 文档滞后（方案 / README 落后于代码）

| # | 文档口径 | 代码现状 | 出处 |
|---|---|---|---|
| D1 | §12：176 测试 | 实测 **218 passed** | 04 §12 |
| D2 | §12：16 模块 | `src/` **18 顶层 + 6 子包 = 24 个**；README 模块表 17 行还漏 7 个（`virtual_group.py`/`cache_registry.py`/`drift.py`/`eval/harness.py`/`lianlian/*`） | 04 §12 |
| D3 | §12：4 张 blocked（T-12~T-15） | **2 归档 + 2 降级**（T-12/T-13 归档、T-14 已重做、T-15 降级） | 04 §12 |
| D4 | §12：T-11 本地提交待合入 | 已合入 main | 04 §12 |
| D5 | §5/§7：未提 W1/W2 | W1（`virtual_group`/`last_target` 粘性）、W2（`cache_hit`/`prefix`）已合入 | 03 §2 |
| D6 | §1：「单设备：直接端云」 | 实际是「直接进端云层（`local`/`cloud` 二选一）」，并不必然上云 | 04 §3 |

## 建议（供决策，尚未排修复工单）

1. **先修高优先**：G1（signals 接线）与 G2（Wilson 容器/adapter）——它们决定「决策信号是否真的按方案工作」。
2. **再修中优先**：G3（时延 EMA）、G6（KV 交接到数据面，受 T-15 阻塞）、G7（评估 oracle/baseline/harness）。
3. **低优先**：G5（ABC 接线已有取舍，可维持）、G8（p99 回归测试）。
4. **文档同步**：D1~D6 一次性回填方案 §12 / §5/§7 / §1 与 README 模块表。

（本汇总为 lead 整理，数字/判定均取自上述 4 份报告的汇总结论表。）
