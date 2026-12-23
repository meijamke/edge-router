# 架构一致性审计 · 修复工单计划（G1–G8 / D1–D6）

> 依据：`docs/audits/` 4 份审计报告（`02-decision-calibration.md`、`03-handoff-orchestration.md`、
> `04-evaluation-status.md`、`01-boundaries-constraints.md`）+ `docs/audits/README.md` 汇总。
> 审计基准：`main` @ `e74c85f`（= `9f233ca` 之后合入的汇总提交），`pytest` 实测 **218 passed**（本次复核 14.87s）。
> 本文档只产出**工单计划**、不改任何业务代码；`pytest` 仍 **218 passed**。
> 结论不重复审计原文，只引判定与代码证据（`文件:行`）。

## 0. 一句话结论

最关键的硬约束（零训练 / 本地统计 / 近零成本 p99≤10ms / 退化安全 / 五条「不做」/ 两个抽象接口）**无一违反**；
缺口集中在「决策信号接线」与「评估端到端可执行性」。本计划把 14 条缺口收敛成 **5 张可派发工单（FO-1~FO-5）**，
外加 **2 条后置 blocked（FO-B1/FO-B2）** 与 **2 条明确不做（G4/G5）**。

---

## 1. 逐条处置（G1–G8 / D1–D6）

| 缺口 | 处置 | 依据（审计判定 + 代码证据） |
|---|---|---|
| **G1** signals 三算子（confidence_margin/neg_entropy/difficulty）有实现但生产零调用；`route_step` 的 confidence/difficulty 是外部 float | **排工单 FO-1（与 G2 合并）** | 02 §2 第 3 行判定 ❌ 未接线：实现见 `signals.py:16-24,27-32,44-48`；消费点全仓仅 `tests/test_signals.py`；`route_step` 入参 `confidence`/`difficulty` 为外部 float（`orchestrator.py:71-73`），来源为调用方硬编码（`demo.py:35-39`）或真机代理取 `Step` 元组（`lianlian/runner.py:15,22`） |
| **G2** Wilson 统计容器与协议签名对不上（`_Stats.wilson_lb(device_id,slice_id)` vs `SliceStats.wilson_lb(slice_id,z)`）、无 adapter、无「设备×切片」容器 | **排工单 FO-1（与 G1 合并）** | 02 §2 第 2 行判定 ⚠️ 部分符合：`_Stats` 协议签名 `orchestrator.py:26-27`；`SliceStats.wilson_lb` 签名 `wilson.py:33-35`；位置参数错位、无 adapter、`SliceStats` 只有切片一维（`wilson.py:26-27`） |
| **G3** 时延 EMA 未实现（方案 §8 写了「时延：EMA」） | **排工单 FO-2** | 02 §3.3 判定 ❌ 设计有代码无：全仓 grep `ema/moving` 无 `src/` 实现；真机只采 wall（`lianlian/runner.py:28`、`llama_cpp.py:106`），无平滑、无按切片分桶 |
| **G4** 相似度（语义嵌入）未实现，只有 `hash_embed`（字符 n-gram）用于切片 | **不做 / 后置** | 02 §6-5 判定 🚫；语义嵌入需训练嵌入模型，违反方案 §2 零训练 + §3 不做训练型路由器；「粗排序」已由能力向量欧氏距离承担（`device_router.py:74-75`），`hash_embed` 仅作切片特征（`slicer.py:12-25`）。见 §4 不做清单 |
| **G5** ABC 一致性投票未接线（`consensus.py` 有实现，单步编排不含 fan-out） | **不做（维持现状，既定取舍）** | 02 §6-4 判定 ❌ 未接线但「文档化取舍」：`orchestrator.py:8` 明示「fan-out 共识由调用方按需触发，本编排只做单步决策」；fan-out 多设备并行采样与端侧省算力红线冲突（同 `开发工单.md:66` T-13 归档逻辑）。见 §4 |
| **G6** 降本三档 KV 两档只有决策、无数据面执行（`CacheRegistry` 仅 Protocol；`DeviceDataPlane.send` 不收 handoff；受 T-15 后端阻塞） | **后置 blocked（FO-B1，不派发）** | 03 §1.1/§1.2/§3.2 判定 ⚠️ 部分符合（决策✅/执行🚫）：`cache_registry.py:17-23` 仅 Protocol；`plane/data.py:22` 签名不传 KV/handoff；T-15 后端 llama.cpp 不暴露 KV（`真机执行日志.md:73-74`）。见 §4 |
| **G7** 评估端到端未落地（缺 oracle/PAIR 策略、5 种强 baseline、P1/P2/H 数据与两步走编排） | **拆两张：G7a → FO-3（可派发）；G7b → FO-B2（后置）** | 04 §10-1 判定 ⚠️：oracle 唯一落点 `routeability.py:32-33` 是「模型级 any-correct」，非「每步设备路由 oracle」；04 §10-6 判定 ❌：5 baseline 仅 `demo.py:42`/`tests/test_compare.py:27` 硬编码 2 个数字；04 §10-3 判定 ⚠️：loader 有（`bench_loader.py:47-71`）但 `results/` 无 `h-*.json`/`p1p2-*.jsonl` |
| **G8** 缺 p99 时延回归测试（p99≤10ms 红线无 CI 守护） | **排工单 FO-4** | 01 §1.3 判定 ⚠️ 测试缺口：本机微基准 p99≈2.0–2.3ms 是一次性实测；`tests/` 下无任何延迟/基准测试 |
| **D1** §12：176 测试 | **合并排工单 FO-5** | 实测 218 passed（04 §12-1）；`README.md:8,33,47`、`开发工单.md:97` 均已 218，仅 §12 未同步 |
| **D2** §12：16 模块；README 模块表 17 行漏 7 个 | **合并 FO-5** | 04 §12-3：`src/` 18 顶层 + 6 子包 = 24；缺 `virtual_group.py`/`cache_registry.py`/`drift.py`/`eval/harness.py`/`lianlian/*` |
| **D3** §12：4 张 blocked（T-12~T-15） | **合并 FO-5** | 04 §12-2：实为 2 归档 + 2 降级（`开发工单.md:95-99`、`README.md:48-49`） |
| **D4** §12：T-11 本地提交待合入 | **合并 FO-5** | 04 §12-4：已合入 main（`results/lianlian_result.json` tracked + pushed） |
| **D5** §5/§7：未写 W1/W2（虚拟组/粘性/前缀命中） | **合并 FO-5** | 03 §2：代码有、方案未写（`virtual_group.py:17-47`、`device_router.py:58-62,71-74`、`cache_registry.py:17-38`） |
| **D6** §1：「单设备：直接端云」措辞 | **合并 FO-5** | 04 §3：代码是「跳过端端 offload、直接进端云层 local/cloud 二选一」（`orchestrator.py:130-133`、`device_router.py:65-68`），非必然上云 |

**合并说明**（对应要求 5）：

- **G1 + G2 → FO-1「决策信号接线」**：两处同属「实现有、生产链路没真正打通」的同构缺口，都落在 `route_step` 的**输入层**（置信度/难度 + Wilson 下界），分开修会产生「信号进来了但 Wilson 还是 mock」的半成品；合并后一次验收「route_step 的决定输入真由 `signals` + 真实容器产生」，二者是 README 建议的第 1 优先项。
- **G3 独立 → FO-2**：时延 EMA 与信号/统计无耦合，且其消费点（是否进决策排序）需单独定口径，独立成单避免污染 FO-1。
- **G7 拆为 G7a（策略逻辑，可离线）/ G7b（真实数据 + 编排，blocked）**：oracle + 5 baseline 是纯逻辑、无外部数据即可实现；P1/P2/H 真实数据与两步走脚本受外部 Async-RBench 数据阻塞，两者可交付性不同，须拆开。
- **G6、G7b 后置 blocked，不冒充 ready**：决策层已闭环，剩余「数据面执行 / 真实数据」受 T-15 后端与外部数据阻塞（`开发工单.md:73-75`、`真机执行日志.md:73-74`）。
- **D1–D6 → FO-5「文档口径同步」**：六条全是「代码已落地、文档落后」，一次性回填方案与 README，避免零散小修。

---

## 2. 工单计划表（可派发）

| ID | 标题 | 优先级 | 对应缺口 | 依赖（前置） | 范围与修复要点 | 验收标准 | 规模 |
|---|---|---|---|---|---|---|---|
| **FO-1** | 决策信号接线：`signals.py` → 数据面 + Wilson「设备×切片」容器/adapter | **P0** | G1、G2 | 无 | 见 §4-FO-1 | `pytest` 218 passed + 新增单测；`DeviceSliceStats` 与 `_Stats` 签名对齐、二维隔离、冷启动 0 退化；信号 helper 与 `confidence_margin`/`difficulty` 逐字等价 | M |
| **FO-2** | 时延 EMA 自校准（per 设备×切片） | **P1** | G3 | 无（与 FO-1 可并行） | 见 §4-FO-2 | 218 passed + EMA 纯函数/二维隔离/首样本/退化测试；真机记录接线；不引入排序时延项 | S |
| **FO-3** | 评估策略补齐：理想 oracle + 5 种强 baseline | **P1** | G7a | 建议 FO-1 后合（软依赖，可并行开发） | 见 §4-FO-3 | 218 passed + 6 个策略产出 device_log + scorecard；消除 `demo.py:42` 硬编码；修 `paire_acc` 拼写 | M |
| **FO-4** | p99 时延回归测试（≤10ms 门禁） | **P2** | G8 | 建议 FO-1 后合（测真实路径） | 见 §4-FO-4 | 218 passed + 慢基准：三路径 p99 < 10ms（含保守 slack） | S |
| **FO-5** | 文档口径同步（§12/§5/§7/§1 + README 模块表） | **P2** | D1–D6 | 无（可并行，建议最后收口） | 见 §4-FO-5 | 纯文档改动，`pytest` 仍 218 passed（无代码变化）；§12/README 口径与 `开发工单.md:95-99` 一致 | S |

**后置 / blocked（不派发，登记跟踪）：**

| ID | 缺口 | 状态 | 解锁条件 |
|---|---|---|---|
| **FO-B1** | G6：降本三档 KV 数据面执行 | ⛔ blocked | T-15 后端暴露 KV（llama.cpp 目前不暴露，`真机执行日志.md:73-74`）+ lead 裁决 `DeviceDataPlane.send` 是否扩展 KV/handoff 入参 |
| **FO-B2** | G7b：真实 P1/P2/H 数据 + 两步走编排 | ⛔ blocked | 外部 Async-RBench 数据（`h-*.json`/`p1p2-*.jsonl`）+ 真机到位 |

---

## 3. 排序与依赖（推荐执行顺序）

**推荐顺序：先 FO-1（P0 地基）→ 再 FO-2 / FO-3 并行 → FO-4 在 FO-1 合入后跑 → FO-5 任意时点（建议最后统一收口）。**

- **可并行**：
  - `FO-1`（signals/wilson/orchestrator/device_router/lianlian）、`FO-2`（新 `latency` 模块 + `lianlian/runner.py`）、`FO-3`（新评估策略模块 + `compare`/`demo`）、`FO-5`（纯文档）彼此文件级冲突很小，可并行开发。
  - `FO-3` 在合成数据下可先行开发（策略逻辑不依赖真实容器），但「oracle / strongest_device 的品质断言」要等 FO-1 的真实 `DeviceSliceStats` 才有意义 → 标记为**软依赖**。
- **必须串行**：无强串行依赖。
- **「先合」建议**：`FO-1` 先合入。它是评估策略（FO-3）与性能回归（FO-4）的共同地基——信号/统计先真正接线，后两项测的才是「真实 route_step 全路径」而非 mock。
- **约束一致性（全部工单共同遵守）**：
  - **零训练**：不引入 torch/sklearn/numpy 等（现状仅 `requirements.txt:1-2` pytest+paramiko）；所有新实现为纯 Python 规则/统计。
  - **本地统计**：所有新增状态均为实例内、按（设备 × 切片）分桶，无全局聚合。
  - **近零成本 p99≤10ms**：新接线不往 `route_step` 热路径加模型推理；由 FO-4 门禁守护。
  - **退化安全**：每处新增都保持「缺省即现状等价」（如 FO-1 未注入真实容器时退化为 mock/`None`，FO-2 未记录时 EMA=0 不影响排序）。
  - **不引入训练或新依赖**。

---

## 4. 「哪些不做、为什么不做」（要求 6）+ 各工单派发正文

### 4.0 不做 / 后置清单（依据）

- **G4 相似度（语义嵌入）= 不做**。语义嵌入需要预训练嵌入模型（torch/transformers 或外部 embedding 服务），直接违反方案 §2「零训练」与 §3「不做训练型路由器 / 技能提示」。且 §6 把相似度标为「仅粗排序（OOD 不可靠）」，而粗排序这一用途当前已由能力向量欧氏距离承担（`device_router.py:74-75`）；`slicer.hash_embed`（字符 n-gram）只服务切片分桶。结论：**不排工单**。若未来要零训练「字符 n-gram 特征向量余弦」作粗排序，另行提案，默认不做。
- **G5 ABC 一致性投票 = 不做（维持现状）**。`consensus.py:22-35` 实现保留，但其 fan-out（多设备并行采样再投票）与「近零成本 + 端侧省算力红线」冲突，且方案 §5 明确「中心化临时协调、单步决策」（`orchestrator.py:8`）。审计也定性为「文档化取舍」而非缺陷。结论：**维持现状，`consensus` 由调用方需要时按需触发，不排工单。**
- **G6 KV 数据面 = 后置（FO-B1）**。路由层只决策、不实现协议是方案 §4 边界（`cache_registry.py:5,17-23`）；真实 KV 存储/直传是数据面实现者职责，且受 T-15 后端（llama.cpp 不暴露 KV）阻塞；`DeviceDataPlane.send` 扩 KV/handoff 入参是接口设计、需 lead 裁决。决策层三档已闭环（`handoff.py:29,31,33`），文本重算兜底可用（`handoff.py:33`）。
- **G7b 真实评估数据 = 后置（FO-B2）**。仓库 `results/` 只有 seed/device_run/lianlian，无 `h-*.json`/`p1p2-*.jsonl`；两步走编排依赖外部 Async-RBench 数据 + 真机到位。
- **neg_entropy（G1 内）= 维持「保留不接线」**。route_step 接口无 neg_entropy 消费位（`orchestrator.py:71-73`），Pro-Router 消融信号在方案里无对应消费点；FO-1 不强行扩 route_step 签名引入未定义语义，`neg_entropy`（`signals.py:27-32`）保留给未来「答案多确定」消融使用。

---

### FO-1 · 决策信号接线（G1 + G2）—— P0 / M

**问题**
方案 §6 的「置信度 margin / neg-entropy / 难度」与「Wilson 下界」都要求本地免训练信号真正驱动 `route_step`，但当前：
- `signals.py` 三算子（`signals.py:16-48`）生产零调用，`route_step` 的 `confidence`/`difficulty` 是外部传入 float（`orchestrator.py:71-73`），来源为 `demo.py:35-39` 硬编码或真机代理从 `Step` 元组取数（`lianlian/runner.py:15,22`）；真机另有一套 `llama_cpp.margin_mean`（`llama_cpp.py:43-51`）与 `signals.confidence_margin` 口径不同、互不引用。
- Wilson 隔离点：`_Stats.wilson_lb(device_id, slice_id)`（`orchestrator.py:26-27`）与 `SliceStats.wilson_lb(slice_id, z)`（`wilson.py:33-35`）位置参数错位；无 adapter；`SliceStats` 只有切片一维，装不下「群内每台候选各自的下界」（`wilson.py:22-35`）。

**修复**
1. （G2）`wilson.py` 新增「设备 × 切片」容器 `DeviceSliceStats`：`record(device_id, slice_id, correct)` + `wilson_lb(device_id, slice_id, z=1.96)`，内部按 device 嵌套 `SliceStats`；签名对齐 `_Stats` 协议（`orchestrator.py:26-27`），可直接注入 `Router`/`pick_device`。同时保留 `SliceStats` 与纯函数 `wilson_lb` 向后兼容。
2. （G1）`signals.py` 新增信号接线 helper（建议 `route_signals(logprobs, prompt, vocab_size) -> (confidence, difficulty)`，内部调 `confidence_margin` + `difficulty`）；把「产生 `TaskResult.confidence`」与「传入 `route_step` 的 `difficulty`」改为由该 helper 计算，替换 `demo.py:35-39` 的手写 float 与真机代理的外部取数（`lianlian/runner.py:22`）。
3. （G1）统一口径：`llama_cpp.margin_mean`（跨 token 平均，`llama_cpp.py:43-51`）与 `signals.confidence_margin`（单分布，`signals.py:16-24`）二选一，建议收敛到 `signals` 单一入口。真机 logprobs 入口已存在（`llama_cpp.send_chat_logprobs` 一次拿到答案 + logprobs，`llama_cpp.py:79-117`），但当前 `run_lianlian` 走的是只返回 (answer, seconds) 的 `send_fn`、未接 logprobs —— FO-1 把真机路径改接 `send_chat_logprobs → extract_pairs/signals`；`ssh_ollama` 等不暴露 logprobs 的路径保留「外部传入」退化，不阻塞本单 ready。

**验收**
- `pytest` 基线 218 passed + 新增单测全绿，现有 `tests/test_orchestrator.py` 234 行、`tests/test_signals.py` 不回归。
- `DeviceSliceStats`：`record("d1",0,True)`×3、`record("d1",0,False)`×1 → `wilson_lb("d1",0) == wilson_lb(3,4)`；冷启动 `wilson_lb("d2",0) == 0.0`；d1/s0 记录不影响 d2/s0、d1/s1。
- 用真实 `DeviceSliceStats` 注入跑通 `route_step` 本机闸/精判（替换 `tests/test_orchestrator.py:9-16` 的 `_Stats` mock）。
- `route_signals` 返回值与 `signals.confidence_margin`/`signals.difficulty` 逐值相等。
- 退化安全：未注入真实容器/未提供 logprobs 时行为与现状等价，不炸旧调用。

**自审**
只改 `src/`（signals/wilson 等接线），不引入训练与新依赖；`pytest` 仍 218 passed；变更接口仅做「向后兼容的加法」，缺省退化到现状。

---

### FO-2 · 时延 EMA 自校准 —— P1 / S

**问题**
方案 §8 写「时延：EMA」、§2 写「本地统计自校准：Wilson 下界、置信度阈值、时延」，但代码无 EMA 估计器（02 §3.3）：真机只在 `lianlian/runner.py:28`、`llama_cpp.py:106` 采 wall 原始值，无平滑、无按切片分桶；`async_adapter.py:5` 明示 `seconds` 仍是占位。

**修复**
1. 新增 `src/latency.py`：`LatencyEMA`（实例内、per 设备×切片）：`record(device_id, slice_id, seconds)` + `ema(device_id, slice_id)`，EMA 系数 α 配置、首样本取初值、未记录返回 0.0。
2. 真机记录接线：`lianlian/runner.py:28` 把 wall 秒数按（目标设备, `slice_id`）记入 `LatencyEMA`（`slice_id` 取自 `RoutingDecision.slice_id` 或 runner 内重算 `slicer.assign`）。
3. **消费点决策（写进 PR 自审）**：方案 §6/§5 决策路径不含时延项，故 EMA 先作自校准观测（与 `gain_offset.py:24-38` 的相对时延口径互补），**不在 `pick_device` 排序中引入时延项**，保持退化安全与「排序 = 能力距离」（`device_router.py:74-75`）不变；是否做 latency-aware 排序另行设计，不在本单默认范围。

**验收**
- `LatencyEMA`：首样本 `ema == 该样本值`；序列 `[1,1,1]` 平滑后 ≈1；空/未记录 → 0.0；d1/s0 与 d1/s1 互不影响。
- 真机记录接线：runner 注入 mock EMA 后，一次 send 后对应（target, slice_id）的 `ema > 0`。
- `pytest` 218 passed + 新增测试；不引入排序时延项、不引入新依赖。

**自审**
新增纯函数模块 + 真机记录接线；不改变 `route_step`/`pick_device` 现有决策语义；218 不回归。

---

### FO-3 · 评估策略补齐：理想 oracle + 5 种强 baseline —— P1 / M

**问题**
方案 §10「三方对比 + 强 baseline」目前只有纯函数骨架：`build_scorecard`（`compare.py:34-37`）与 `gap_to_oracle`（`compare.py:13-15`）只是把正确率数字当入参收下，5 种 baseline 仅 `demo.py:42`/`tests/test_compare.py:27` 硬编码 2 个占位数字；oracle 唯一落点 `routeability.py:32-33` 是「模型级 any-correct」，非 §10 的「每步设备路由理想 oracle」。

**修复**
1. 新增评估策略模块（建议 `src/eval/strategies.py`）：
   - `oracle_policy`：P1/P2 每步取「任一台候选设备可答对」的 oracle 上界，产出 device_log → `metrics.accuracy`；
   - 5 baseline：`locals_all`（恒本机）、`escalate_all`（恒上云）、`strongest_device`（恒最强设备）、`random`（随机候选）、`fixed_confidence_theta`（固定置信度阈值策略）。
2. 复用 `async_adapter.run_bench`（`async_adapter.py:27-35`）产出 device_log，接 `build_scorecard`（`compare.py:34-37`）与 `mcnemar_significant`（`compare.py:18-31`）在合成数据上跑通三方对比。
3. 消除 `demo.py:42` 硬编码：scorecard 的 oracle/baselines 改由策略计算；修 `compare.py:34` 参数名 `paire_acc` → `pair_acc`。

**验收**
- `locals_all` 的 node 恒 == 本机；`escalate_all` 恒 == cloud；`strongest_device` 恒选能力最强；`random` 的 node ∈ 候选∪本机；`fixed_theta` 的 node 由阈值分段决定。
- 合成数据上 `oracle_policy` 正确率 == 「每步任一候选设备可答对」的步数 / 总步数（与 `routeability.py:32-33` 的模型级 any-correct 口径独立、按步重定义）。
- 合成 scorecard 输出含 8 键（新算法/oracle/PAIR/5 baseline），`demo` 不再有手写 0.75/0.92/0.70。
- `pytest` 218 passed + 新增测试；不覆盖真实数据（见 FO-B2）。

**自审**
新增纯逻辑策略 + 挂接既有 scorecard/McNemar；不引训练/依赖；218 不回归；`paire_acc` 拼写修正为参数名级小改，不改变语义接口。

---

### FO-4 · p99 时延回归测试 —— P2 / S

**问题**
方案 §2 近零成本红线 p99≤10ms 目前仅靠一次性本地微基准（01 §1.3 实测 2.0–2.3ms），`tests/` 无任何时延/基准测试，红线无 CI 守护。

**修复**
新增延迟回归测试（建议 `tests/test_latency_regression.py`），用合成 mock 容器（同 `tests/test_orchestrator.py:9-16`）连续 N=1000 步跑 `route_step` 三条路径（local/offload/cloud），取 99 分位断言 < 10ms；设保守 slack（如 < 25ms）吸收 CI 机器抖动，并标记 `@pytest.mark.slow` 供 `pytest -m slow` 选用，不污染 218 快速基线。

**验收**
- 三路径 p99 各自 < slack 值；测试可 `-m slow` 独立运行，不默认跑。
- 快速基线 `pytest` 仍 218 passed（新增测试默认跳过或计入 slow 集合）。

**自审**
只新增测试文件，不改业务代码；218 快速基线不回归。

---

### FO-5 · 文档口径同步（D1–D6）—— P2 / S

**问题**
方案与 README 落后于已落地代码：方案 §12「176 测试 / 16 模块 / 4 blocked / T-11 待合入」（`方案设计文档.md:89`）四处过期；README 模块表（`README.md:10-28`）漏 7 个已存在模块；§5/§7 未写 W1/W2；§1「单设备：直接端云」措辞易误读为「必然上云」。

**修复**
1. 方案 §12 同步：176→**218** 测试、16→「**18 顶层 + 6 子包 = 24**」模块、4 blocked→「**2 归档 + 2 降级**」、T-11「待合入」→「已合入」（依据 `开发工单.md:95-99`、`results/lianlian_result.json`）。
2. README 模块表补 7 个：`virtual_group.py`、`cache_registry.py`、`drift.py`、`eval/harness.py`、`lianlian/{llama_cpp,runner,ssh_ollama}.py`。
3. 方案 §5/§7 补 W1/W2 清单：虚拟组/成员指纹 diff（`virtual_group.py:17-47`）、决策粘性 + local/cloud 清粘性（`device_router.py:58-62`、`orchestrator.py:61-69`）、前缀命中查询（`cache_registry.py:17-38`、`device_router.py:71-74`）。
4. 方案 §1（`方案设计文档.md:9`）措辞改为「单设备：直接进端云层（local/cloud 二选一，无端端 offload）」。

**验收**
- 纯文档改动，`pytest` 仍 218 passed（无代码变化）。
- §12/README 数字与 `开发工单.md:95-99`、`README.md:48-49` 完全一致；模块表覆盖全部 24 个模块。

**自审**
只改 `方案设计文档.md` 与 `README.md` 文档；不改代码；218 不回归。

---

## 5. 自审（写入 PR）

- 本次仅新增 `docs/audits/fix-plan.md` 一个文件，未改任何业务代码、未改其它文档；`pytest` 实测 **218 passed**（14.87s，本地复核）。
- 每条处置引用审计报告判定与真实代码 `文件:行`，不重复审计原文；14 条缺口逐条有处置与依据（5 派发 / 2 后置 blocked / 2 不做 / 1 合并派生）。
- 所有工单遵守硬约束：零训练、本地统计、近零成本（p99≤10ms 由 FO-4 守护）、退化安全、不引入训练与新依赖。
- 合并/拆分理由、后置解锁条件、不做依据均已在 §1/§3/§4 写明，lead 可直接按 §4 派发。