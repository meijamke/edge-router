# 逻辑视图（Logical View）— 4+1 视图 · 视图 3/5

> 依据：`src/` 代码（全部引用均标注 `文件:行`，行号以本文撰写时的 `main` 代码为准）。
> 本视图回答：系统在**功能上**由哪些模块/类组成、彼此如何依赖、核心数据结构长什么样。
> 不与物理部署/进程/目录布局挂钩（那属开发视图，见 `04-development-view.md`）。

## 1. 模块分解（按职责分组）

`src/` 下 28 个 Python 文件按职责分为 7 组。下图为分组总览，箭头表示「组合/依赖」的粗方向，具体 import 关系见 §3。

```mermaid
flowchart TB
    subgraph IFACE["接口层 src/plane/*"]
        MNG["plane/management.py<br/>DeviceInfo · DeviceAccess(Protocol)"]
        DAT["plane/data.py<br/>TaskResult · DeviceDataPlane(Protocol)"]
    end

    subgraph CORE["决策核心"]
        ORCH["orchestrator.py<br/>Router · RoutingDecision"]
        DR["device_router.py<br/>pick_device"]
        CG["cloud_gate.py<br/>CloudGate · ACIThreshold"]
        HO["handoff.py<br/>HandoffPlan · plan_handoff"]
        CON["consensus.py<br/>ConsensusResult · consensus"]
        RT["routeability.py<br/>RouteabilityReport · audit/should_deploy"]
    end

    subgraph SIG["信号与校准"]
        SN["signals.py<br/>confidence_margin · neg_entropy · difficulty"]
        SL["slicer.py<br/>TaskSlicer · hash_embed"]
        WL["wilson.py<br/>wilson_lb · SliceStats"]
    end

    subgraph COOP["协作与缓存"]
        VG["virtual_group.py<br/>VirtualGroup · membership_key · diff"]
        CR["cache_registry.py<br/>CacheRegistry(Protocol) · prefix_hash"]
        GO["gain_offset.py<br/>协作增益 offset（latency/accuracy）"]
        DF["drift.py<br/>域漂移量化（within/across）"]
    end

    subgraph EVAL["评估"]
        MET["metrics.py<br/>accuracy · avg_wall · device_ratio"]
        BL["bench_loader.py<br/>AsyncRBenchLoader"]
        CP["compare.py<br/>gap_to_oracle · mcnemar_significant"]
        AA["async_adapter.py<br/>Step · run_bench"]
        EH["eval/harness.py<br/>judge · grade_all · estimate_c"]
    end

    subgraph DEV["真机数据面 src/lianlian/*"]
        RN["lianlian/runner.py<br/>run_lianlian"]
        SO["lianlian/ssh_ollama.py<br/>send_timed · warming"]
        LC["lianlian/llama_cpp.py<br/>send_chat_logprobs · extract_pairs"]
    end

    subgraph DEMO["演示"]
        DM["demo.py<br/>run_demo"]
    end

    ORCH --> DR
    ORCH --> HO
    ORCH --> CR
    ORCH --> VG
    ORCH --> MNG
    AA --> ORCH
    DM --> AA
    DM --> ORCH
    DM --> CG
    DM --> SL
    DM --> MET
    DM --> CP
    RN --> ORCH
    LC --> SO
    MET --> BL
    DF --> SL
```

各组职责（依据）：

| 分组 | 模块 | 职责 | 依据 |
|---|---|---|---|
| 接口层 | `plane/management.py` | 管理面抽象：`DeviceInfo`（设备快照）、`DeviceAccess.query()` 拿「当前可见设备及能力」 | `src/plane/management.py:14-26` |
| 接口层 | `plane/data.py` | 数据面抽象：`TaskResult`、`DeviceDataPlane.send()` 把子任务派发到目标设备 | `src/plane/data.py:13-23` |
| 决策核心 | `orchestrator.py` | 端到端编排：`Router.route_step()` 把 本机/卸载/上云 串成一次 step 决策 | `src/orchestrator.py:42-133` |
| 决策核心 | `device_router.py` | 端端选设备：能力粗筛 → Wilson 精判 → 距离排序 | `src/device_router.py:24-75` |
| 决策核心 | `cloud_gate.py` | 端云升级门：θ(slice)=base(slice) + ACI 在线自校准 | `src/cloud_gate.py:23-62` |
| 决策核心 | `handoff.py` | 降本三档：前缀缓存 / 同家族 KV 直传 / 文本接力+重算 | `src/handoff.py:21-33` |
| 决策核心 | `consensus.py` | ABC 多设备答案投票，不一致则升级 | `src/consensus.py:22-35` |
| 决策核心 | `routeability.py` | routeability 门禁 + 部署承诺边际（MARC） | `src/routeability.py:25-47` |
| 信号与校准 | `signals.py` | 免训练信号：confidence_margin / neg_entropy / difficulty | `src/signals.py:16-48` |
| 信号与校准 | `slicer.py` | 免训练任务切片：字符 n-gram 哈希嵌入 + K-means 在线分桶 | `src/slicer.py:12-63` |
| 信号与校准 | `wilson.py` | Wilson 下界自校准（质量闸门） | `src/wilson.py:11-35` |
| 协作与缓存 | `virtual_group.py` | 虚拟组视图 + 成员指纹 + diff（上下线检测） | `src/virtual_group.py:17-47` |
| 协作与缓存 | `cache_registry.py` | 前缀缓存抽象 `CacheRegistry(Protocol)` + `prefix_hash` | `src/cache_registry.py:17-38` |
| 协作与缓存 | `gain_offset.py` | 协作增益 offset（评估指标，不进路由决策） | `src/gain_offset.py:24-74` |
| 协作与缓存 | `drift.py` | 域漂移量化（within/across + 切片粒度建议） | `src/drift.py:85-205` |
| 评估 | `metrics.py` | 正确率 / 平均 wall / 设备占比 | `src/metrics.py:13-38` |
| 评估 | `bench_loader.py` | Async-RBench 数据加载（h-*.json / p1p2-*.jsonl） | `src/bench_loader.py:43-71` |
| 评估 | `compare.py` | 对比表 + 显著性（配对 McNemar） | `src/compare.py:13-37` |
| 评估 | `async_adapter.py` | 路由器作为 PAIR drop-in 替换，产出 device_log | `src/async_adapter.py:27-35` |
| 评估 | `eval/harness.py` | 真值判分 / 聚合 / 阈值标定（`judge`/`grade_all`/`estimate_c`） | `src/eval/harness.py:227-547` |
| 真机数据面 | `lianlian/runner.py` | 真机联调运行器：route_step → 真实 send | `src/lianlian/runner.py:18-30` |
| 真机数据面 | `lianlian/ssh_ollama.py` | SSH + curl 直连 ollama（11435），产出真实时延 | `src/lianlian/ssh_ollama.py:45-93` |
| 真机数据面 | `lianlian/llama_cpp.py` | 直连内部 llama.cpp 拿 token 级 logprobs | `src/lianlian/llama_cpp.py:26-117` |
| 演示 | `demo.py` | 端到端合成 demo，串起全链可跑通 | `src/demo.py:21-44` |

## 2. 关键类 / 接口（classDiagram）

```mermaid
classDiagram
    direction LR

    class Router {
        -_slicer: _Slicer
        -_stats: _Stats
        -_cloud_gate: _CloudGate
        -_cache_registry: CacheRegistry?
        -_bar: float
        -_diff_th: float
        +route_step(need, self_device, context, candidates, confidence, difficulty, prefix) RoutingDecision
    }
    class RoutingDecision {
        <<dataclass>>
        +action: str
        +target: str
        +handoff: str
        +slice_id: int
    }
    class DeviceInfo {
        <<dataclass>>
        +device_id: str
        +endpoint: str
        +capability: List~float~
        +model_family: str
    }
    class TaskResult {
        <<dataclass>>
        +answer: str
        +confidence: float
    }
    class HandoffPlan {
        <<dataclass>>
        +mode: str
        +reason: str
    }
    class DeviceAccess {
        <<Protocol>>
        +query() List~DeviceInfo~
    }
    class DeviceDataPlane {
        <<Protocol>>
        +send(device_id, subtask, context) TaskResult
    }
    class CacheRegistry {
        <<Protocol>>
        +cache_hit(device_id, prefix_hash) bool
    }
    class _Slicer {
        <<Protocol>>
        +assign(text) int
    }
    class _Stats {
        <<Protocol>>
        +wilson_lb(device_id, slice_id) float
    }
    class _CloudGate {
        <<Protocol>>
        +decide(confidence, slice_id) str
    }
    class ACIThreshold {
        +threshold: float
        +update(is_misroute) float
    }
    class CloudGate {
        -_base: Dict~int, ACIThreshold~
        +threshold(slice_id) float
        +decide(confidence, slice_id) str
        +update(slice_id, is_misroute) float
    }
    class TaskSlicer {
        +n_clusters: int
        +dim: int
        +assign(text) int
        +update(text, lr) int
    }
    class SliceStats {
        +record(slice_id, correct)
        +wilson_lb(slice_id) float
    }
    class pick_device {
        <<function>>
        +pick_device(need, candidates, wilson_lb, slice_id, bar, last_target, cache_hit, prefix_hash) Optional~str~
    }
    class plan_handoff {
        <<function>>
        +plan_handoff(src_family, dst_family, prefix_in_cache) HandoffPlan
    }

    Router --> RoutingDecision : 返回
    Router --> _Slicer : 注入 Protocol
    Router --> _Stats : 注入 Protocol
    Router --> _CloudGate : 注入 Protocol
    Router --> CacheRegistry : 注入 Protocol（可选）
    Router --> pick_device : 调用
    Router --> plan_handoff : 调用
    Router --> DeviceInfo : 使用
    pick_device --> DeviceInfo : 使用
    DeviceAccess --> DeviceInfo : query() 返回
    DeviceDataPlane --> TaskResult : send() 返回
    CloudGate --> ACIThreshold : 组合
    plan_handoff --> HandoffPlan : 返回
```

要点（依据）：

- `Router` 是编排核心（`src/orchestrator.py:42`），构造时只收三套 **Protocol** 依赖：`_Slicer`/`_Stats`/`_CloudGate`（`src/orchestrator.py:22-31, 43-45`），不 import 任何具体实现。
- 六个 `<<Protocol>>`（`DeviceAccess`/`DeviceDataPlane`/`CacheRegistry`/`_Slicer`/`_Stats`/`_CloudGate`，后三者仅定义于 `orchestrator`）都以「鸭子类型 + 结构类型」解耦：路由层只消费接口，传输/发现/KV 协议归实现者。
- `SliceStats` 是一个独立容器（`src/wilson.py:22-35`）：`record()` 累计成功/尝试，`wilson_lb()` 委托模块级纯函数 `wilson_lb()`（`src/wilson.py:33-35`）。
- `RoutingDecision` 是决策返回值（4 字段，见 §4.2）；`HandoffPlan` 是交接方式（3 档，见 §4.3）。
- `pick_device`（`src/device_router.py:24`）、`plan_handoff`（`src/handoff.py:21`）是**纯函数模块**，没有类状态，故以 `<<function>>` 建模。

## 3. 依赖方向（谁 import 谁，按真实 import 对照）

**分层总览**：`plane`（接口层）是地基；决策核心各模块（除 `orchestrator`）互相独立、几乎不 import 业务模块；`orchestrator` 是组合根；`demo`/`lianlian.runner`/`async_adapter` 是组合/接入层。

```mermaid
flowchart LR
    interface["plane（接口层）"] 
    core["决策核心：orchestrator / device_router / cloud_gate / handoff / consensus / routeability"]
    calib["信号与校准：signals / slicer / wilson"]
    coop["协作与缓存：virtual_group / cache_registry / gain_offset / drift"]
    eval["评估：metrics / bench_loader / compare / async_adapter / eval/*"]
    dev["真机数据面：lianlian/*"]
    demo["演示：demo"]

    demo --> core
    demo --> calib
    demo --> eval
    dev --> core
    dev --> interface
    eval --> core
    eval --> interface
    core --> interface
    core --> coop
    coop --> interface
    coop --> calib
```

**真实 import 表**（只列 `src` 内部 import，`文件:行` 为 import 语句所在位置；未列出者说明该文件不 import 任何内部 `src` 模块）：

| 模块 | 它 import 的内部模块 | 依据 |
|---|---|---|
| `orchestrator` | `cache_registry`、`device_router`、`handoff`、`plane.management`、`virtual_group` | `src/orchestrator.py:15-19` |
| `device_router` | `plane.management` | `src/device_router.py:13` |
| `virtual_group` | `plane.management` | `src/virtual_group.py:14` |
| `drift` | `slicer` | `src/drift.py:33` |
| `metrics` | `bench_loader` | `src/metrics.py:10` |
| `async_adapter` | `bench_loader`、`orchestrator`、`plane.management` | `src/async_adapter.py:12-14` |
| `demo` | `async_adapter`、`bench_loader`、`cloud_gate`、`compare`、`metrics`、`orchestrator`、`plane.management`、`slicer` | `src/demo.py:11-18` |
| `lianlian/runner` | `bench_loader`、`orchestrator`、`plane.management` | `src/lianlian/runner.py:10-12` |
| `lianlian/llama_cpp` | `lianlian.ssh_ollama` | `src/lianlian/llama_cpp.py:21` |

叶子模块（不 import 任何内部 `src` 模块，即「纯依赖外部/标准库」）：`plane/{management,data}`、`signals`、`slicer`、`wilson`、`cloud_gate`、`handoff`、`consensus`、`routeability`、`cache_registry`、`gain_offset`、`compare`、`bench_loader`、`eval/harness`。

三个明确的设计结论：

1. **Router 依赖 Protocol 而非具体实现**。`Router.__init__` 的形参类型是 `_Slicer`/`_Stats`/`_CloudGate`（`src/orchestrator.py:43-44`），三者只是本地 `typing.Protocol` 结构声明（`src/orchestrator.py:22-31`）；具体 `TaskSlicer`/`SliceStats`（或任意 `wilson_lb` 回调）/`CloudGate` 都在调用点注入——例如 `demo.py` 注入 `TaskSlicer(n_clusters=8)` 与自定义 `_Stats`（`src/demo.py:34`）。`CacheRegistry` 同样是可选注入（`src/orchestrator.py:45,52`），未注入时整体退化为现状（`src/orchestrator.py:57-59`）。
2. **纯函数原则**。绝大多数「信号/校准/评估/判分」模块只暴露无副作用的纯函数：`signals`、`wilson`（`wilson_lb`）、`consensus`、`routeability`、`handoff`（`plan_handoff`）、`cache_registry`（`prefix_hash`）、`compare`、`metrics`、`gain_offset`、`drift`、`eval/harness` 全部可独立单测。唯一的带状态对象是 `Router`（粘性 `_last_target/_last_key`）、`CloudGate`/`ACIThreshold`、`TaskSlicer`（在线质心）、`SliceStats`（计数）。
3. **无环、向下单向**。业务模块之间只朝「接口层/纯函数」方向 import；`plane` 与各叶子模块不反向 import 组合根，没有循环依赖。

## 4. 关键数据结构

### 4.1 `need` — 8 维能力需求向量

- `DeviceInfo.capability` 是「8 维能力向量（规模/量化/吞吐/内存/电量/负载/胜任度/RTT）」（`src/plane/management.py:18`）。
- `route_step(need, ...)` 的 `need` 是**本次请求每维的需求下限**，与设备能力逐维比较：`fits = all(c >= n for c, n in zip(d.capability, need))`（`src/device_router.py:52-53`），即「每维 ≥ 需求」才算装得下（**粗筛**）。
- `Router` 两个标量阈值默认均 0.5：`bar`（Wilson 下界达标线）、`difficulty_threshold`（难度线）（`src/orchestrator.py:44-45`）。本机路径要求「Wilson 达标 **且** 难度 < 0.5」（`src/orchestrator.py:93-94`）。

### 4.2 `RoutingDecision` — 4 个字段

| 字段 | 类型 | 语义 | 依据 |
|---|---|---|---|
| `action` | `str` | `local` / `offload` / `cloud` | `src/orchestrator.py:36` |
| `target` | `str` | 本机设备名 / 目标设备名 / `"cloud"` | `src/orchestrator.py:37` |
| `handoff` | `str` | `cache` / `kv_transfer` / `text_recompute`（仅 offload 有效） | `src/orchestrator.py:38` |
| `slice_id` | `int` | 本步 `context` 被 `TaskSlicer.assign` 归入的切片 | `src/orchestrator.py:39` |

三步决策循环产出的组合（`src/orchestrator.py:88-133`）：

1. 本机 Wilson 达标 且 难度低 → `("local", 本机, "cache", slice_id)`（`:93-96`）。
2. 群内有达标设备 → `pick_device` 选最优（粘性优先 → 前缀命中优先 → 距离排序，`:114-123`），交接档由 `plan_handoff` 决定（`:122`）。
3. 都没有 → 置信度 < θ(slice) 走 `("cloud", "cloud", "text_recompute", slice_id)`，否则本机兜底（`:130-133`）。

### 4.3 `prefix_hash` 语义（前缀缓存 key）

- `prefix_hash(text, tenant_salt="")` = 对 `salt+text` 做 md5 取整（`src/cache_registry.py:27-38`）。
- **必须对「共享前缀」（system prompt + few-shot + 稳定会话前缀）求哈希，而非整段 context**：整段 context 每多一步就多一段、key 随之变化，跨请求/跨步的共享前缀永不命中（`src/cache_registry.py:30-32`）。
- `tenant_salt` 参与哈希：不同租户同前缀得不同 key（RouteLeak 教训）；端端同信任域默认空串（`src/cache_registry.py:33-36`）。
- 在 `orchestrator` 中：`ph = prefix_hash(prefix if prefix is not None else context)`（`src/orchestrator.py:114`）。`prefix=None` 时退化为对整段 context 哈希（占位接线，需数据面显式传真前缀）。
- 拼接把盐放进被哈希字节、而非 `hash^salt`，是为保证「同前缀、不同租户」严格得到不同 key（`src/cache_registry.py:34-35`）。

### 4.4 其它关键结构速览

| 结构 | 字段 / 签名 | 依据 |
|---|---|---|
| `DeviceInfo` | `device_id`、`endpoint`、`capability`(8维)、`model_family` | `src/plane/management.py:14-19` |
| `TaskResult` | `answer`、`confidence`(默认 0.0) | `src/plane/data.py:13-16` |
| `HandoffPlan` | `mode`、`reason`；`plan_handoff` 优先级：缓存 > 同家族 KV > 文本重算 | `src/handoff.py:15-33` |
| `ConsensusResult` | `accepted`、`answer`、`agreement`(0..1)；`consensus` 阈值 0.67 | `src/consensus.py:11-35` |
| `RouteabilityReport` | `n_queries`、`models`、`single_best_acc`、`oracle_acc`、`beta`、`headroom`、`verdict` | `src/routeability.py:14-22` |
| `ACIThreshold`（`update`） | 误升级 → 阈值升（收紧）；未误升级 → 降（放松），夹在 [0,1] | `src/cloud_gate.py:31-38` |
| `TaskSlicer` | 默认 `n_clusters=32`、`dim=64`；`assign` 惰性初始化质心、`update` 在线移动 | `src/slicer.py:32-63` |
| `SliceStats` | `record(slice_id, correct)` 计 successful/trials；`wilson_lb(slice_id)` 按需算下界 | `src/wilson.py:22-35` |
| `VirtualGroup` + `membership_key`/`diff` | `membership_key` = 排序去重 device_id 元组；`diff` → `(added, removed)` | `src/virtual_group.py:17-47` |
| 协作增益 `gain_offset` | `{Δwall, Δacc}`；Δwall=(t̄_base−t̄_strategy)/t̄_base，Δacc=ā_strategy−ā_baseline | `src/gain_offset.py:24-74` |
| 漂移量化 | `within_slice_spread`(pooled 样本标准差) / `across_slice_separation`(均值标准差) / `assess_granularity` | `src/drift.py:85-205` |