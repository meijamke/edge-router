# 架构一致性审计 1/4 · 边界、硬约束与接口（§2/§3/§4/§9）

> 审计对象：`方案设计文档.md` §2（规模硬约束）、§3（边界 · 明确不做）、§4（两个抽象接口）、§9（过拟合审查）。
> 审计方式：逐条对照源码（`src/**/*.py` 全部 26 个 Python 文件 + `requirements.txt`），辅以依赖检索、全量测试、本地微基准。
> 结论口径：只判「代码实现是否符合方案」，发现不符合**只给建议、不改业务代码**（本次仅新增本文档）。
> 测试基线：`pytest` **218 passed**（Python 3.12.10，22.25s）。

---

## 1. §2 规模硬约束（四条）

### 1.1 零训练模型 —— ✅ 符合

**判决：代码无任何训练出的神经网络、无训练/微调库、无训练逻辑（梯度更新/反向传播）。**

证据：
- 依赖只有调测与真机 SSH 库：`requirements.txt:1-2`（`pytest>=8.0`、`paramiko>=3.0`），无 torch / tensorflow / sklearn / numpy / transformers / peft 等。
- 全 `src/` 检索 `train|gradient|backward|backprop|finetune|lora|optimizer|loss|Adam|SGD|torch|tensorflow|sklearn|numpy|\.fit\(|predict\(|weights|coef`：仅 `drift.py:55`、`eval/harness.py:433` 两处命中，且都是注释「无 numpy / 不引入 numpy」；无任何训练逻辑。
- 决策链全部免训练：`slicer.py:12-25`（字符 n-gram 特征哈希嵌入）、`slicer.py:32-63`（K-means 在线分桶，非训练）、`wilson.py:11-19`（Wilson 下界纯统计）、`device_router.py:24-75`（能力粗筛 + Wilson 查表 + 距离排序）。

说明：`online K-means`（`TaskSlicer.update` 在线移动质心）属免训练统计聚类，符合方案 §2/§8 口径，不算训练。

### 1.2 本地统计自校准 —— ✅ 符合

**判决：Wilson / 切片 / ACI（置信度阈值）状态均为每设备本地、按切片分桶的实例内状态，无集中式全局统计。**

证据：
- `wilson.py:22-35`：`SliceStats` 是实例内 `{slice_id → success/trials}` 字典，`record`/`wilson_lb` 只读写自身，无共享/全局聚合。
- `cloud_gate.py:23-62`：`ACIThreshold`（每切片一个）与 `CloudGate._base: Dict[int, ACIThreshold]` 均为实例内状态，`update` 只改本实例本切片的阈值。
- `slicer.py:35-63`：`TaskSlicer._centroids` 是实例内状态，在线归簇。
- 全 `src/` 检索 `global|central|server|master|gossip`：仅 `ssh_ollama.py:39`（`global _NODES_CACHE`，设备凭据缓存，非路由统计）与 `orchestrator.py:3`（注释「无持久 master、无 gossip」）。

### 1.3 近零成本决策（p99 ≤ 10ms）—— ✅ 符合（⚠️ 缺 p99 回归测试）

**判决：决策路径为「查表 + 排序 + 统计」，本地微基准 p99 ≈ 2.0–2.3ms，远低于 10ms 红线。**

微基准（本次实测，如实报数）：
- 环境：Python 3.12.10，Windows 开发机，无 GPU。
- 方法：`timeit` 跑 `Router.route_step` 三种路径各 N=2000 次（每次调用含 `Router/TaskSlicer/CloudGate/DeviceInfo` 对象构造，属保守上界；纯决策本身更快）；另取 200 次重复的 99 分位。

| 路径 | 单次耗时（含对象构造） | p99（200 次重复） |
|---|---|---|
| local | 1.21 ms | ≈ 2.06 ms |
| offload | 1.34 ms | ≈ 2.26 ms |
| cloud | 1.18 ms | ≈ 2.05 ms |

说明/建议：
- 决策实现符合「查表 + 排序 + 统计」：`device_router.py:65-75`（粗筛过滤 + Wilson 查表 + 距离排序）、`slicer.py:49-55`（K-means 最近质心查表）、`cloud_gate.py:56-58`（阈值查表比较）。无模型推理在决策热路径上。
- ⚠️ **仓库缺 p99 时延回归测试**：`tests/` 下无任何延迟/基准测试，p99 红线目前无 CI 守护。建议新增一个宽松门禁（如 `route_step` 连续 N 步 p99 < 10ms 的冒烟基准），防未来回归；本次不实现（只新增本审计文档）。

### 1.4 退化安全 —— ✅ 符合

**判决：缺省参数均落到安全/历史等价行为。**

证据：
- 不注入 `CacheRegistry`：`orchestrator.py:45,57-59`（`cache_registry=None → _cache_hit() → None`，`cache_hit=None` 退化为现状）；`device_router.py:71-75`（`cache_hit=None → 距离排序`）。
- `last_target=None`：`orchestrator.py:54-55` 初始为 `None`；`device_router.py:58-62` 粘性分支只在 `last_target is not None` 时生效，且 docstring 明示「last_target=None 时与历史行为逐字等价（向后兼容）」；`plan_handoff` 的 `prefix_in_cache=False` 缺省退到同家族/重算（`handoff.py:29-33`）。
- Wilson 冷启动：`wilson.py:13-14`（`trials=0 → 0.0`，最保守）。
- 信号边界：`signals.py:19-24`（空分布 → 0 无信号）、`slicer.py:15-16`（空文本 → 零向量）。

---

## 2. §3 边界 · 五条「不做」

### 2.1 LoRA / 微调 —— ✅ 不违反（未做）

无 LoRA/微调代码与依赖（见 §1.1 的 `requirements.txt` 与全量检索）。

### 2.2 技能提示 / ICL / 质量类提示 —— ✅ 不违反（未做）

- 真机数据面只透传原始 user prompt，不注入 skill/few-shot/质量提示：`ssh_ollama.py:53-58`（`messages=[{role,user,content}]`）、`llama_cpp.py:89-96`（同）。
- 全 `src/` 检索 `skill|few-shot|in-context|ICL|system prompt`：仅 `cache_registry.py:30`、`orchestrator.py:76,111` 三处命中，都是**注释**里解释「共享前缀 = system prompt + few-shot + 稳定会话前缀」由数据面/引擎定义、路由层不解析——不是技能提示实现。
- 置信度信号来自 logprobs 纯函数（`signals.py:16-32`），非 judge 模型，非 RSI 式上下文工程。

### 2.3 跨家族 KV 翻译 —— ✅ 不违反（未做，且显式拒绝）

`handoff.py:8` docstring 明确「不做跨家族 KV 翻译（O(家族²) mapper，需训练、过拟合）」；`handoff.py:21-33` 只在 `src_family == dst_family` 时给 `kv_transfer`，跨家族/无缓存落到 `text_recompute`（文本接力 + 重算）。同家族 KV 直传属方案 §7 允许项（免重算三档之一），非跨家族翻译。

### 2.4 训练型路由器（RouteLLM BERT/MF、SkillEval NCDM）—— ✅ 不违反（未做）

路由器为免训练规则（`device_router.py`、`orchestrator.py`、`cloud_gate.py`、`wilson.py`、`slicer.py`），无 per-pair/per-模型训练的分类器/矩阵分解。

### 2.5 去中心化共识 / 拜占庭容错 —— ✅ 不违反（ABC 投票 ≠ BFT 共识）

`consensus.py:22-35` 实现的是 §6 允许的「ABC 一致性投票」：归一化答案的多数计数（最大簇占比 ≥ 0.67 采纳，否则升级）。它**不是** BFT/去中心化共识——无拜占庭容错、无节点间状态复制、无投票权/账本。`orchestrator.py:3` 明示「请求入口设备 = 当次协调者，无持久 master、无 gossip」，属方案 §5 的「中心化临时协调」。

---

## 3. §4 两个抽象接口

### 3.1 设备管理面 —— ✅ 符合

方案：`DeviceAccess.query() -> List[DeviceInfo]`（device_id、endpoint、8 维能力向量、model_family）。

实现（`src/plane/management.py`）：
- `DeviceInfo`（`management.py:14-19`）：`device_id: str`、`endpoint: str`、`capability: List[float]`（docstring 注明 8 维能力向量：规模/量化/吞吐/内存/电量/负载/胜任度/RTT）、`model_family: str = ""`。字段与方案一一对应。✅
- `DeviceAccess.query() -> List[DeviceInfo]`（`management.py:22-26`）：签名一致，`Protocol` 结构抽象，可 mock。✅

### 3.2 设备数据面 —— ✅ 符合

方案：`DeviceDataPlane.send(device_id, subtask, context) -> TaskResult`（answer、confidence）。

实现（`src/plane/data.py`）：
- `TaskResult`（`data.py:13-16`）：`answer: str`、`confidence: float = 0.0`。✅
- `DeviceDataPlane.send(self, device_id: str, subtask: str, context: str) -> TaskResult`（`data.py:19-23`）：签名与字段一致。✅

### 3.3 路由层只依赖两抽象、不实现发现/传输协议 —— ✅ 符合

- 路由核心（`orchestrator.py` / `device_router.py` / `cloud_gate.py` / `slicer.py` / `wilson.py` / `handoff.py` / `consensus.py` / `virtual_group.py` / `cache_registry.py`）**import 图不含任何传输/发现实现**：`orchestrator.py:15-19` 只导入 `DeviceInfo`、`pick_device`、`plan_handoff`、`prefix_hash`、`diff`；数据面 `DeviceDataPlane` 甚至不被路由层调用——`route_step` 只产出 `RoutingDecision`（action/target/handoff），真正的 `send` 由适配层执行（`async_adapter.py:27-35`、`lianlian/runner.py:18-30`）。
- 真机传输实现（`lianlian/ssh_ollama.py`、`lianlian/llama_cpp.py`：SSH + curl 直连 ollama/llama.cpp）与路由核心**物理隔离**，路由核心不 import 它们，符合「路由层只查询、只决策，不实现协议」。
- 新增的 `CacheRegistry`（`cache_registry.py:17-24`）同样是 `Protocol` 抽象，路由层只 `cache_hit` 查表、不实现 KV/传输（docstring 明示）。

---

## 4. §9 过拟合审查

### 4.1 无 per-pair / per-device 固定阈值 —— ✅ 符合

- 端云阈值 `θ(slice) = base(slice)` 为**每切片**在线自适应，非 per-pair/per-device 硬编码：`cloud_gate.py:41-62`（`ACIThreshold` 每切片独立、ACI 在线收紧/放松）。
- 端端 Wilson 闸门 `bar=0.5` 与难度阈值 `0.5` 为**全局**规则常量（`orchestrator.py:44`、`device_router.py:26`），非 per-device 标定。
- `consensus` 阈值 0.67、`slicer` 桶数 32 等均为全局算法参数，不随设备/对子变化。

### 4.2 无集中训练 —— ✅ 符合

见 §1.1：全仓无训练逻辑、无训练依赖。

### 4.3 无固定设备集标定 —— ✅ 符合（附说明）

- 路由层的设备集来自 `DeviceAccess.query()`（运行时注入），决策代码无「固定设备名单/固定标定参数」。
- `demo.py:21-28` 硬编码的 `DeviceInfo("jiuwen"/"synco"/"admin")` 属**合成演示**输入，非标定，不进入决策饱和路径。
- 一处需说明：`eval/harness.py:405-429` 的 `calibrate_threshold` 是**离线初值标定**工具（θ 候选网格 0.6–0.95），docstring 显式约束「这是离线初值标定，不是 cloud_gate 在线 ACI 的替代；单数据集实测的 θ 不能固化为全局常量（方案 §9 明确『无固定设备集标定』）」。它不接入在线决策路径，符合 §9。同理 `estimate_c`/`estimate_c_ci`（`eval/harness.py:484-547`）属 K-aware c 的**离线估计**，`scripts/k_aware.py:154` 明确「不改 CloudGate 默认 c」，且方案 §8 与 `cloud_gate.py:7-17` 已注明 `c·logK` 不参与当前单机阈值。

### 4.4 域漂移缓解（§9 唯一残留风险）—— ✅ 符合

方案 §9 的唯一残留风险（免训练信号域漂移）靠「切片分桶 + 本地自校准」缓解：`slicer.py`（32 桶在线分桶）+ `cloud_gate.py`（每切片 ACI）+ `wilson.py`（每切片 Wilson）已落地；T-14 域漂移量化工具 `drift.py`（within-slice spread / across-slice separation）作为复核手段在 `scripts/logprobs_drift.py` 编排，量化「切片粒度是否合适」，与 §9 口径一致。

---

## 5. 汇总结论表

| # | 审计项 | 判决 | 关键证据 | 备注/建议 |
|---|---|---|---|---|
| §2.1 | 零训练 | ✅ 符合 | `requirements.txt:1-2`；全源检索无训练逻辑 | online K-means 属免训练 |
| §2.2 | 本地统计自校准 | ✅ 符合 | `wilson.py:22-35`、`cloud_gate.py:41-47` | 全实例内/每切片，无全局聚合 |
| §2.3 | 近零成本 p99≤10ms | ✅ 符合 | 微基准 p99≈2.0–2.3ms | ⚠️ 缺 p99 回归测试（见 §1.3） |
| §2.4 | 退化安全 | ✅ 符合 | `orchestrator.py:45,57-59`、`wilson.py:13-14` | 缺省落到历史等价/保守 |
| §3.1 | 不做 LoRA/微调 | ✅ 不违反 | 无依赖、无逻辑 | — |
| §3.2 | 不做技能提示/ICL | ✅ 不违反 | `ssh_ollama.py:53-58` | few-shot 仅注释说明 |
| §3.3 | 不做跨家族 KV 翻译 | ✅ 不违反 | `handoff.py:8,21-33` | 跨家族落文本重算 |
| §3.4 | 不做训练型路由器 | ✅ 不违反 | 决策链全免训练 | — |
| §3.5 | 不做去中心化共识/BFT | ✅ 不违反 | `consensus.py:22-35` | ABC 投票 ≠ BFT |
| §4.1 | 管理面接口 | ✅ 符合 | `management.py:14-26` | 字段与签名一致 |
| §4.2 | 数据面接口 | ✅ 符合 | `data.py:13-23` | 字段与签名一致 |
| §4.3 | 路由层只依赖两抽象 | ✅ 符合 | `orchestrator.py:15-19`；lianlian 与核心隔离 | 不实现协议 |
| §9.1 | 无 per-pair/per-device 阈值 | ✅ 符合 | `cloud_gate.py:41-62` | θ 每切片在线自适应 |
| §9.2 | 无集中训练 | ✅ 符合 | 同 §2.1 | — |
| §9.3 | 无固定设备集标定 | ✅ 符合 | `eval/harness.py:412-414`（离线标定，明示不固化） | demo 为合成输入 |
| §9.4 | 域漂移缓解 | ✅ 符合 | `slicer.py` + `cloud_gate.py` + `wilson.py` + `drift.py` | — |

**总结论：16/16 项 ✅ 符合（不违反）。** 代码实现与方案 §2/§3/§4/§9 一致，无越界实现、无训练残留、无集中式全局统计、无固定标定；两项「边界」实现（`consensus.py` 的 ABC 投票、`handoff.py` 的同家族 KV 直传）均落在方案允许范围内。

唯一非代码层面的缺口：**缺 p99 ≤10ms 的自动化回归测试**（当前靠人工一次性微基准验证）。建议后续工单补一条宽松门禁基准，属测试覆盖而非架构违反。

---

## 6. 自审与局限

- 审计结论基于真实代码逐文件阅读 + 依赖/关键词全量检索 + 218 测试全绿 + 本地微基准，不预设「一定符合」。
- 微基准为本地开发机合成数据（含对象构造的保守上界），非生产 p99；真实设备/云 latency 未纳入（仓库亦无此测试）。
- 真机交叉验证项 T-14（域漂移量化）、T-15（同家族 KV）仍为「真机验证清单」状态（`开发工单.md:98-99`），其线上行为不在本次边界审计范围（本次只审计接口/硬约束/边界/过拟合，非真机指标）。
- 本次仅新增本文档，未改任何业务代码；测试基线保持 218 passed。