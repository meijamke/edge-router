# 架构一致性审计 3/4 · 降本三档与端到端编排（§7 / §5）

> 对照《方案设计文档.md》§7（降本三档）与 §5（两层架构/编排）审计代码实现是否与方案一致。
> 范围：`src/handoff.py`、`src/cache_registry.py`、`src/orchestrator.py`、`src/device_router.py`、
> `src/virtual_group.py`、`src/plane/data.py`、`src/async_adapter.py`，以及 W1/W2 已合入的扩展与相关测试。
> 本审计**只新增本文档，不改任何业务代码**；结论基于实际读到的代码，不预设「一定符合」。

> 基线：`main` @ e05a33f 之后的 W1/W2 落地状态（含 #35 决策粘性、#37 前缀命中者优先、#43 共享前缀口径修正、
> #45 粘性 vs 前缀命中优先级与 local/cloud 后重置粘性、#30 CacheRegistry、#31 VirtualGroup）。
> 验证：`python -m pytest -q` → **218 passed**（审计前后均为 218，未改代码）。

---

## 0. 一句话结论

端到端编排（§5 三出口）与降本三档的**决策层**完全符合方案，优先级顺序与 `prefix_in_cache` 语义均正确；
但 §7「动作」列中的 **「复用缓存 KV」与「KV 直传」只有决策、没有数据面执行**（仓库里 `CacheRegistry` 只是
Protocol、`DeviceDataPlane.send` 不接收 handoff 模式、无真实 KV 实现），属方案边界内的「路由层只决策」分工，
也是 T-15 真机后端阻塞的直接后果。W1/W2 扩展（虚拟组/粘性/前缀命中查询）**代码有、方案未写**，属文档滞后。

---

## 1. §7 三档逐条对照

方案 §7（`方案设计文档.md:54-60`）：

| 档 | 条件 | 动作 |
|---|---|---|
| 前缀缓存 | 前缀命中 | 复用缓存 KV |
| 同家族 KV 直传 | 两台同模型家族 | KV 直传 |
| 文本前缀接力 + 重算 | 其它 | 传文本、目标端重算 |

### 1.1 前缀缓存（前缀命中 → 复用缓存 KV）

**判定：⚠️ 部分符合**（决策层 ✅、数据面执行 🚫 未实现）

- **决策链路正确**：
  - `plan_handoff` 在 `prefix_in_cache=True` 时返回 `cache`：`src/handoff.py:29`。
  - `route_step` 用 `cache_hit(best, ph)` 解析「选中的目标设备本次是否命中」再传给 `plan_handoff`：`src/orchestrator.py:121-122`。
  - `prefix_hash` 对共享前缀做确定性 md5 哈希（含租户盐）：`src/cache_registry.py:27-38`。
  - 共享前缀口径（对 `prefix` 而非整段 context 求 key）在 `route_step` 显式接线：`src/orchestrator.py:114`。
- **「复用缓存 KV」无数据面执行**：
  - `CacheRegistry` 只是 Protocol，只有 `cache_hit(device_id, prefix_hash) -> bool` 一个查询方法：`src/cache_registry.py:17-23`。
  - 全仓库 grep 无任何真实 KV 存储/复用实现；`prefix_hash → CacheRegistry` 是「哪台设备缓存哪段前缀」的
    上报接口，真实 KV 由设备管理面/数据面实现者维护（`src/cache_registry.py:5`）。
  - `scripts/w_verify.py:19-20` 自身注释亦明言「后者仍是 Protocol，仓库无真实 KV 实现」。

### 1.2 同家族 KV 直传

**判定：⚠️ 部分符合**（决策层 ✅、数据面执行 🚫 未实现）

- 决策正确：`src_family == dst_family` 时返回 `kv_transfer`：`src/handoff.py:31-32`。
- 数据面执行缺失：`DeviceDataPlane.send(device_id, subtask, context)` 的签名只传文本，**不接收 KV、
  不接收 handoff 模式**：`src/plane/data.py:19-22`；决策产生的 `kv_transfer` 没有任何执行者。
- 真机阻塞确凿：T-15 后端 llama.cpp 经 `/v1/chat/completions` 不暴露 KV cache，无法跨设备直传 KV，
  已如实记为后端阻塞：`真机执行日志.md:73-74`。

### 1.3 文本前缀接力 + 重算

**判定：✅ 符合**

- 决策正确：跨家族且未命中时落到 `text_recompute`：`src/handoff.py:33`。
- **兜底可用**：这是三档中唯一真正可由数据面执行的档——`DeviceDataPlane.send` 传 `(subtask, context)`
  文本本身即「传文本、目标端重算」，现有数据面接口天然支持（`src/plane/data.py:22`）。该档是决策与执行都闭环的兜底。

### 1.4 三档优先级顺序与 `prefix_in_cache` 语义

- **优先级与 §7 表格顺序一致 ✅**：`plan_handoff` 分支顺序 = 缓存命中 → 同家族 → 重算
  （`src/handoff.py:29,31,33`），与方案「前缀缓存 > 同家族 > 文本重算」严格对应。
- **`prefix_in_cache` 语义 = 「目标设备本次命中」 ✅**：docstring 明确「由调用方用
  `cache_hit(dst_device_id, prefix_hash)` 解析后传入」（`src/handoff.py:25-27`）；调用处 `route_step`
  正是用选中目标 `best` 查 `cache_hit(best, ph)` 后传入（`src/orchestrator.py:121-122`），语义自洽，
  不是全局「某台设备命中」的布尔。跨家族目标命中前缀缓存也能正确落入第一档 cache——
  有单测 `test_offload_handoff_cache_when_cross_family_target_hits`（`tests/test_orchestrator.py:167`）。
- 备注（不算偏离）：`local` 分支返回 `handoff="cache"`、`cloud` 分支返回 `handoff="text_recompute"`
  （`src/orchestrator.py:96,132-133`）是占位标签，这些分支不经过三档交接选择，语义上「本机/上云无需跨设备手交」，
  与方案无冲突，但严格讲这些 `handoff` 值在生产中无人消费（见 §3.2）。

---

## 2. W1/W2 扩展对照（代码有、方案未写）

以下扩展均已合入 `main`，但**《方案设计文档.md》§5/§7 中根本没有这些内容**，属「代码有、方案未写」的文档滞后。
它们不与方案冲突（是 §5/§7 的细化而非违背），如实标注并建议回填文档。

| 扩展 | 代码位置 | 对应工单 | 方案 §5/§7 是否提及 | 判定 |
|---|---|---|---|---|
| `VirtualGroup` 组视图 + `membership_key` + `diff` | `src/virtual_group.py:17-25, 28-36, 39-47` | W1-1（#31） | 未提及 | 📝 代码有、方案未写 |
| `pick_device` `last_target` 决策粘性 | `src/device_router.py:27, 58-62` | W1-2（#35） | 未提及 | 📝 代码有、方案未写 |
| `Router._reset_sticky`（local/cloud 后清粘性） | `src/orchestrator.py:61-69, 95, 130` | #45 | 未提及 | 📝 代码有、方案未写 |
| `pick_device` `cache_hit`/`prefix_hash` 前缀命中者优先 | `src/device_router.py:28-29, 71-74` | W2-2（#37） | §7 有「前缀缓存」档，但未写「哪台设备命中哪段前缀」的查询机制 | 📝 部分方案未写（是 §7 的细化） |
| 粘性 > 前缀命中 的优先级口径（「谁省 prefill 多」量化） | `src/device_router.py:41-49`；`src/orchestrator.py:81-86` | #45 | 未提及 | 📝 代码有、方案未写 |

说明：
- 方案 §5（`方案设计文档.md:34-41`）只写「端端层/端云层 + 中心化临时协调者」，未写粘性、上下线 diff、前缀命中查询。
  这些是 W1/W2 工单（#27 拆解 → #30/#31/#35/#37/#43/#45）在「近零成本决策、退化安全」硬约束下补充的实现细节，
  方向与 §5/§7 一致、非越界。
- **建议（不改代码）**：在方案 §5 增补「中心化临时协调者」含三件套（成员指纹 diff → 上下线零停机重选；
  粘性先于前缀命中、local/cloud 后清粘性；前缀命中者优先），或在 §12 实现状态补一句 W1/W2 扩展清单，
  消除「代码有、方案未写」的滞后。

---

## 3. 编排实现（§5 落点）

方案 §5（`方案设计文档.md:34-41`）：

```
task/step
  ├─ 端端层（设备选择）：本机 Wilson 达标 且 难度低 → 本机；群内有达标 → 卸载最优设备
  └─ 端云层（上云兜底）：置信度 < θ(slice) → 云；否则本机兜底
```

### 3.1 `route_step` 三出口 vs 方案流程

**判定：✅ 符合**

| 出口 | 代码 | 方案对应 |
|---|---|---|
| local | `wilson_lb(self) >= bar and difficulty < diff_th` → local（`src/orchestrator.py:93-96`） | 「本机 Wilson 达标 且 难度低 → 本机」✅ |
| offload | `pick_device` 找到达标候选 → offload（`src/orchestrator.py:115-123`） | 「群内有达标 → 卸载最优设备」✅ |
| cloud / local 兜底 | `cloud_gate.decide(confidence, slice_id)=="cloud"` → cloud，否则本机兜底（`src/orchestrator.py:130-133`） | 「置信度 < θ(slice) → 云；否则本机兜底」✅ |

- 决策循环注释与方案一致，且端云层是单机置信度判断、`decide` 不收 K（`src/orchestrator.py:126-127`），
  与方案 §8「阈值不含 K 项」口径一致（`方案设计文档.md:65`）。
- 中心化临时协调者语义：`route_step` 以请求入口设备为当次协调者、不持持久 master（`src/orchestrator.py:3-8`），
  与方案 §5「无持久 master、无 gossip」一致 ✅。

### 3.2 `RoutingDecision.handoff` 是否有人消费/执行

**判定：⚠️ 部分符合**（决策闭环 ✅、执行闭环 ❌）

- 生产侧：`RoutingDecision.handoff` 由 `route_step` 生产（`src/orchestrator.py:38, 122-123`）。
- **执行侧缺失**：全 `src/` 内没有任何数据面消费者执行 `handoff` 三档动作。
  - `async_adapter.run_bench` 只用 `d.target` 映射 device_log，不读 `d.handoff`：`src/async_adapter.py:32-34`。
  - `demo.py` 构造 `Router` 时甚至未注入 `cache_registry`，端到端 demo 不演练前缀命中路径：`src/demo.py:34`。
  - `DeviceDataPlane.send` 签名不接收 `handoff`/`prefix`（`src/plane/data.py:19-22`）——
    即使想执行「复用缓存 KV / KV 直传」也无入参通道。
- 观测侧：`handoff` 仅被验证脚本读取以断言「决策正确」——真机脚本读 `d.handoff`（`scripts/device_run_2026-12-19.py:90-91`）、
  `w_verify.py` 读 `.handoff` 记录接线结论（`scripts/w_verify.py:154-211`），都不执行 KV。
- 结论：`handoff` 字段「被生产、被验证脚本观测，但无数据面执行者」。这与方案 §4「路由层只查询、只决策，不实现协议」的
  边界一致，但意味着 §7「动作」列的 KV 两档目前**只停留在决策字符串**，端到端执行靠实现者的数据面补齐（当前 T-15 后端阻塞）。

---

## 4. 测试覆盖

**判定：✅ 覆盖良好（决策层）；执行层因无实现而无从覆盖。**

| 测试文件 | 覆盖条款 | 证据 |
|---|---|---|
| `tests/test_handoff.py` | 三档优先级 + cross-family 命中仍走 cache | `test_prefix_hit_wins_even_cross_family` (:9)、`test_same_family_transfers_kv` (:14)、`test_cross_family_recomputes` (:19) |
| `tests/test_cache_registry.py` | prefix_hash 确定性/盐/空文本/int/mock 协议 | :5, :10, :16, :23, :28, :35 |
| `tests/test_virtual_group.py` | membership_key 确定性/去重/空组 + diff 增删/不变 + 纯函数无副作用 | :12, :17, :23, :33, :39, :43, :69, :76 |
| `tests/test_device_router.py` | 粘性 hold/装不下/Wilson 垮/下线/向后兼容；缓存命中者优先/组内距离/全不命中/向后兼容；粘性>命中 | :41, :50, :57, :65, :72, :82, :95, :105, :114, :126 |
| `tests/test_orchestrator.py` | 三出口；粘性跨步/下线/阈值/重置(local、cloud)；命中者优先/跨家族命中/全不命中/无注册表退化；共享前缀稳定 vs 整段 context 变化 | :34, :41, :50, :57, :66, :80, :94, :109, :128, :151, :167, :180, :193, :205, :222 |

- 覆盖缺口（与「未实现」结论一致，不属测试遗漏）：
  1. 无任何测试断言「handoff 三档被数据面执行」——因为 `DeviceDataPlane.send` 根本无此入参、无执行者。
  2. 无任何测试覆盖真实 KV 命中——因为 `CacheRegistry` 只是 Protocol，测试仅有 dict/lambda mock（`tests/test_orchestrator.py:19-26`）。

---

## 5. 汇总结论表

| # | 条款 | 判定 | 关键证据 |
|---|---|---|---|
| 1.1 | 前缀缓存：前缀命中→复用缓存 KV | ⚠️ 部分符合（决策✅/执行🚫） | `handoff.py:29`；`cache_registry.py:17-23`；`orchestrator.py:121-122`；无真实 KV |
| 1.2 | 同家族 KV 直传 | ⚠️ 部分符合（决策✅/执行🚫） | `handoff.py:31-32`；`plane/data.py:22` 不传 KV；`真机执行日志.md:73-74` |
| 1.3 | 文本前缀接力 + 重算 | ✅ 符合 | `handoff.py:33`；`plane/data.py:22` 传文本兜底可执行 |
| 1.4 | 三档优先级 = §7 顺序 | ✅ 符合 | `handoff.py:29,31,33` |
| 1.4 | `prefix_in_cache` = 目标设备本次命中 | ✅ 符合 | `handoff.py:25-27`；`orchestrator.py:121-122` |
| 2 | VirtualGroup/membership_key/diff | 📝 代码有、方案未写 | `virtual_group.py:17-47`；方案 §5 未提 |
| 2 | last_target 粘性 / _reset_sticky | 📝 代码有、方案未写 | `device_router.py:58-62`；`orchestrator.py:61-69` |
| 2 | cache_hit/prefix_hash 命中者优先 | 📝 部分方案未写（§7 细化） | `device_router.py:71-74` |
| 3.1 | route_step 三出口 vs §5 流程 | ✅ 符合 | `orchestrator.py:93-96, 115-123, 130-133` |
| 3.2 | handoff 字段有人消费/执行 | ⚠️ 部分符合（决策✅/执行🚫） | `orchestrator.py:38,123`；`async_adapter.py:34`；`plane/data.py:22` |
| 4 | 测试覆盖 | ✅（决策层）；执行层无实现不可覆盖 | 上表五文件 |

判定符号：✅ 符合 / ⚠️ 部分符合 / ❌ 不符合 / 🚫 设计有代码无（未实现）/ 📝 代码有、方案未写（文档滞后）。

---

## 6. 建议（仅建议，不改代码）

1. **文档回填（消除滞后）**：在方案 §5/§7 或 §12 补记 W1/W2 扩展清单（组成员指纹 diff、粘性>前缀命中、
   local/cloud 后清粘性、CacheRegistry 前缀命中查询），使「代码有、方案未写」的条目有据可依。
2. **数据面执行闭环（方案既定分工，非本审计范围）**：`DeviceDataPlane.send` 需在未来接收 KV/交接方式
   （或新增 KV 传输接口），才能让第 1/2 档从「决策字符串」变为可执行动作；当前受 T-15 后端不暴露 KV 阻塞。
3. **端到端 demo 补前缀命中路径**：`src/demo.py` 未注入 `cache_registry`，全链 demo 未演练 §7 第 1 档，
   建议（另行工单）注入一个 `CacheRegistry` mock 使 demo 覆盖 offload + handoff=cache。

## 7. 自审

- 本审计只新增 `docs/audits/03-handoff-orchestration.md`，未改任何业务代码、未改其它文档。
- `python -m pytest -q` 前后均为 **218 passed**，无回归。
- 所有结论均来自对上述源文件与测试的实际阅读；「未实现」项（真实 KV、数据面 handoff 执行）经
  `src/`、`scripts/` 全局 grep 确认无对应实现，并有 `真机执行日志.md` T-15 后端阻塞记录与
  `w_verify.py` 注释交叉印证。