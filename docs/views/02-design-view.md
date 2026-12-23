# 02 · 设计视图（关键设计决策与机制）

> 基于《方案设计文档.md》的**设计视图**：不画整体架构（整体架构见 §5 两层/端端+端云），只画**关键设计决策与机制**——一次 `route_step` 的决策链、`pick_device` 的选设备次序、降本三档、自校准闭环、粘性状态不变量。
>
> 相关文档：[《方案设计文档.md》](../../方案设计文档.md) · [《开发工单.md》](../../开发工单.md)。

## 0. 约定

- 所有图用 **Mermaid**；每张图下方标注「**依据**」（代码 `文件:行` / 《方案设计文档.md》 §x）。
- 图中的默认参数均为代码现行默认值；是否可配见 §6 参数口径表。
- 「调用方」= 请求入口设备（当次协调者）：每次 step 只在路由层查询与决策，不实现设备发现/传输协议（守住「只决策」边界）。

## 1. 一次 `route_step` 的决策链

```mermaid
sequenceDiagram
    autonumber
    participant C as 调用方<br/>(请求入口设备)
    participant R as Router.route_step
    participant S as TaskSlicer.assign
    participant T as SliceStats.wilson_lb
    participant V as membership_key / diff
    participant P as pick_device
    participant H as plan_handoff
    participant G as CloudGate.decide

    C->>R: route_step(need, self_device, context, candidates, confidence, difficulty, prefix)
    R->>S: assign(context)
    S-->>R: slice_id (0..n_clusters-1)
    R->>T: wilson_lb(self_device.device_id, slice_id)
    T-->>R: lb
    alt lb >= bar 且 difficulty < difficulty_threshold
        Note over R: _reset_sticky() 清粘性
        R-->>C: RoutingDecision(local, self_device, "cache", slice_id)
    else 不满足本机判据
        R->>V: membership_key(candidates)
        V-->>R: curr_key
        opt _last_target 存在 且 diff(_last_key, curr_key) 显示其 removed
            Note over R: _last_target = None（目标下线 → 零停机重选）
        end
        Note over R: _last_key = curr_key
        R->>R: ph = prefix_hash(prefix or context)
        R->>P: pick_device(need, candidates, wilson_lb, slice_id,<br/>bar, last_target, cache_hit, ph)
        P-->>R: best device_id | None
        alt best 存在
            Note over R: _last_target = best（粘性写入）
            R->>H: plan_handoff(self.model_family, dst.model_family,<br/>cache_hit(best, ph))
            H-->>R: HandoffPlan(cache / kv_transfer / text_recompute)
            R-->>C: RoutingDecision(offload, best, plan.mode, slice_id)
        else best = None（无达标设备）
            Note over R: _reset_sticky() 清粘性
            R->>G: decide(confidence, slice_id)
            G-->>R: "cloud" | "local"
            alt "cloud"
                R-->>C: RoutingDecision(cloud, "cloud", "text_recompute", slice_id)
            else "local"
                R-->>C: RoutingDecision(local, self_device, "cache", slice_id)
            end
        end
    end
```

**依据**：`src/orchestrator.py:71-133`（`route_step` 全链）、`src/orchestrator.py:101-106`（`membership_key`/`diff` 下线检测）、`src/orchestrator.py:114-123`（`prefix_hash` → `pick_device` → `plan_handoff`）、`src/orchestrator.py:130-133`（端云/本机兜底）；《方案设计文档.md》§5（两层端端+端云）、§6（决策信号）。

**关键机制**：

- **本机判据**（§5 端端层首行）：`wilson_lb(self) >= bar` **且** `difficulty < difficulty_threshold` 才走 local；任一不满足即进入群内卸载评估。
- **下线检测先于选设备**：用 `membership_key(candidates)` 得到当前候选指纹，与上次 `_last_key` 做 `diff`，若上次目标在 `removed` 中则置 `_last_target = None` 触发重选——离线设备不会因粘性被「死粘住」。
- **端云层只做单机判断**：`decide(confidence, slice_id)` 不收 K（K 仅用于 `pick_device` 的候选池），无 c·logK 修正（见 §4）。

## 2. `pick_device` 决策（flowchart）

代码实际顺序：**粘性判据在最前**（其守卫复用 `fits` + Wilson 精判），通过则直接返回；不通过才进入「能力粗筛 → Wilson 精判 →（命中优先）→ 距离排序」主流程。

```mermaid
flowchart TD
    A(["pick_device(need, candidates, wilson_lb,<br/>slice_id, bar, last_target, cache_hit, prefix_hash)"]) --> L{"last_target 存在 且仍在 candidates<br/>且 fits(last_target)<br/>且 wilson_lb(last_target, slice_id) >= bar ?"}
    L -- 是 --> S(["返回 last_target<br/>粘性优先：免重选 / 免重 prefill"])
    L -- 否 --> F["能力粗筛：survivors = [d : 每维 capability >= need]"]
    F --> W["Wilson 精判：survivors = [d : wilson_lb(d, slice_id) >= bar]"]
    W --> E{"survivors 非空 ?"}
    E -- 否 --> N(["返回 None → 调用方升级云 / 本机兜底"])
    E -- 是 --> C{"cache_hit 已传入 且存在命中者<br/>cache_hit(d, prefix_hash) ?"}
    C -- 是 --> HI["命中者内按能力距离 _dist 取最近"]
    C -- 否 --> DI["全体幸存者按能力距离 _dist 取最近"]
    HI --> R(["返回 device_id"])
    DI --> R
```

**依据**：`src/device_router.py:24-75`（`pick_device` 全函数；量化理由见 docstring `:41-50`）；《方案设计文档.md》§6（能力自评 8 维档位 + Wilson 下界）、§2 第 3 条（查表 + 排序 + 统计）。

**量化理由：粘性优先于 `cache_hit`**（两信号都省 prefill，但省的量不同）：

- 粘住上次目标 A：A 连续处理各步，其缓存已含「**共享前缀 + 已累积步骤 token**」，本步只补「当前步新增 token」→ 省下 ≈ 共享前缀 + 已累积步骤 token。
- 切到命中目标 B：B 只命中「**共享前缀**」，步骤专属/累积 token 仍需重新 prefill → 省下 ≈ 共享前缀。
- 「已累积步骤 token ≥ 0」恒成立 ⇒ 粘性省下 ≥ 命中省下，故默认粘性优先。若真机实测「共享前缀远长于步骤增量、切缓存更省」，把 `cache_hit` 判断上移到 `last_target` 之前即可（两者仍为可选入参，缺省退化不变）。

## 3. 降本三档 `handoff`（flowchart）

```mermaid
flowchart TD
    A(["plan_handoff(src_family, dst_family, prefix_in_cache)"]) --> B{"prefix_in_cache ?<br/>（目标设备本次命中共享前缀缓存）"}
    B -- 是 --> C(["cache：复用缓存 KV，免 prefill"])
    B -- 否 --> D{"src_family == dst_family ?"}
    D -- 是 --> E(["kv_transfer：同家族 KV 直传，免 prefill"])
    D -- 否 --> F(["text_recompute：文本前缀接力 + 目标端重算，付 prefill"])
```

**依据**：`src/handoff.py:21-33`（`plan_handoff` 三档优先级）；《方案设计文档.md》§7（降本三档）。

**口径**：`prefix_in_cache` 语义 = 「**目标设备本次查得的命中结果**」（由调用方用 `cache_hit(dst_device_id, prefix_hash)` 解析后传入的布尔），非「全局某台设备命中」；缺省 `False`（未命中）退到同家族/重算档。跨家族 KV 翻译明确不做（O(家族²) mapper、需训练、过拟合，见方案 §3）。

## 4. 自校准（切片 → Wilson 下界 → ACI 阈值）

```mermaid
flowchart TD
    Q(["查询 context"]) --> SL["TaskSlicer.assign<br/>字符 n-gram 特征哈希嵌入 + 在线 K-means 分桶<br/>n_clusters = 32"]
    SL --> SID(["slice_id（0..31）"])
    SID --> W["SliceStats.wilson_lb(slice_id)<br/>= wilson_lb(successes, trials, z=1.96)"]
    SID --> G["CloudGate<br/>θ(slice) = base(slice)"]
    W --> BAR["质量闸门：wilson_lb >= bar<br/>（本机判据 / pick_device 精判）"]
    G --> D{"decide：confidence < θ(slice) ?"}
    D -- 是 --> CL(["cloud"])
    D -- 否 --> LO(["local"])
    REC["本步实测 correct"] -. record(slice_id, correct) .-> W
    MIS["本步 is_misroute"] --> U["ACIThreshold.update(is_misroute)<br/>误升级: threshold += eta * (1 - alpha)<br/>未误升级: threshold -= eta * alpha"]
    U -. 回写该切片 base .-> G
```

**依据**：`src/slicer.py:32-63`（`TaskSlicer`，`n_clusters=32` 在 `:35`）、`src/wilson.py:11-35`（`wilson_lb` 纯函数 + `SliceStats` 每切片容器）、`src/cloud_gate.py:23-62`（`ACIThreshold.update` 在 `:31-38`，`CloudGate` 在 `:41-62`）；《方案设计文档.md》§8（自校准）、§2 第 2 条（本地统计自校准）。

**标注：单机路径无 c·logK**（T-13 已归档）。`c·logK`（ADAPT「K 台独立采样取 max 后最高置信度被随机撑高」的修正）只有对 K 台独立采样取 max 再比阈值时才有物理含义；当前代码库没有「多设备 max 置信度」路径，故 `θ(slice)=base(slice)` 不含 K 项、`decide` 不收 K。T-13 归档依据见 [`开发工单.md`](../../开发工单.md) T-13（max-of-K 暂不上 roadmap，c 估计算法保留待用）。

## 5. 状态与不变量

`Router._last_target` / `_last_key` 的生命周期：

```mermaid
flowchart LR
    F(["初始：_last_target=None<br/>_last_key=None"]) -->|"首次 offload：pick_device 返回 best<br/>_last_target=best, _last_key=membership_key(candidates)"| O(["offload 态：粘性生效"])
    O -->|"连续 offload 步骤"| O
    O -->|"local / cloud / 本机兜底 → _reset_sticky()"| F
    O -->|"diff(_last_key, curr_key) 显示 _last_target removed"| R(["置 _last_target=None，触发重选"])
    R --> F
```

**依据**：`src/orchestrator.py:54-55`（状态字段）、`:61-69`（`_reset_sticky`）、`:95`（local 后清空）、`:101-106`（`_last_key` 写入与下线检测）、`:119`（offload 后 `_last_target = best`）、`:130`（cloud/本机兜底后清空）；`src/virtual_group.py:28-47`（`membership_key`/`diff`）；《方案设计文档.md》§5、§2 第 4 条（退化安全）。

不变量清单：

| # | 不变量 | 说明 | 代码 |
|---|---|---|---|
| S1 | 粘性只在「连续 offload 步骤」内有效 | local / cloud / 本机兜底后 `_reset_sticky()` 清空 `_last_target`/`_last_key`；旧 offload 目标未处理本步 context，其缓存未必热 | `src/orchestrator.py:61-69` |
| S2 | `_last_target` 只在 offload 路径**写入** | 其余路径只清空不写入 | `src/orchestrator.py:119` |
| S3 | 候选离线 → 置 None 触发重选 | `diff` 发现 `_last_target` 在 `removed` 中则置 None；能力/Wilson 跨阈值由 `pick_device` 的 `last_target` 判断，不 flush 全局状态 | `src/orchestrator.py:102-105` |
| S4 | `prefix` 是「共享前缀」而非整段 context | 共享前缀（system prompt + few-shot + 稳定会话前缀）由数据面/引擎显式截取传入；`prefix=None` → 退化为整段 context 哈希 = 占位接线 | `src/orchestrator.py:76-79,113-114` |
| S5 | 缺省退化与历史行为逐字等价 | 不注入 `CacheRegistry` → `cache_hit=None`，`pick_device` 退化为距离排序；`last_target=None` → 与历史行为一致 | `src/orchestrator.py:57-59`、`src/device_router.py:34-35` |

## 6. 参数口径表

| 参数 | 默认值 | 定义位置 | 语义 | 是否可配 |
|---|---|---|---|---|
| `bar` | `0.5` | `src/orchestrator.py:44`（`Router.__init__` 形参） | Wilson 下界质量闸门（本机判据 + 精判） | 可配（构造参数） |
| `difficulty_threshold` | `0.5` | `src/orchestrator.py:44`（`Router.__init__` 形参） | 本机判据难度上限（`difficulty < diff_th`） | 可配（构造参数） |
| ACI `alpha` | `0.1` | `src/cloud_gate.py:44`（`CloudGate.__init__`）；承接 `ACIThreshold.__init__` `:26` | 目标误升级率（`is_misroute` 收紧、未误升级放松的控制目标） | 可配（构造参数） |
| ACI `eta` / `learning_rate` | `0.05` | `src/cloud_gate.py:44`（`CloudGate.__init__`: `eta=0.05`）；`ACIThreshold.__init__` `:26`（`learning_rate=0.05`） | 阈值在线更新步长 | 可配（构造参数） |
| ACI `init` | `0.5` | `src/cloud_gate.py:26`（`ACIThreshold.__init__`） | 每切片 base 阈值初值 | 可配（构造参数） |
| `n_clusters` | `32` | `src/slicer.py:35`（`TaskSlicer.__init__`） | K-means 分桶数（任务切片数） | 可配（构造参数） |
| `prefix_hash` `tenant_salt` | `""` | `src/cache_registry.py:27`（`prefix_hash` 形参） | 租户盐，拼进被哈希字节保证不同租户同前缀得不同 key；端端同信任域空串，多租户云副本才需分盐 | 可配（函数参数） |
| `prefix_hash` 输入 | — | `src/cache_registry.py:27-38` | 只对「共享前缀」哈希（非整段 context） | 数据面/引擎传入 |
| Wilson `z` | `1.96` | `src/wilson.py:11`（`wilson_lb` 形参） | 95% 置信下界 | 可配（函数参数） |
| `dim` / `ngram` | `64` / `3` | `src/slicer.py:12`（`hash_embed` 形参）、`:35` | 特征哈希嵌入维度 / 字符 n-gram 长度 | 可配（函数/构造参数） |
| `consensus threshold` | `0.67` | `src/consensus.py:22` | ABC 一致性投票门槛 | 可配（函数参数） |
| `headroom_threshold` | `0.05` | `src/routeability.py:25` | 路由可行性门禁（headroom 下限） | 可配（函数参数） |

**是否可配的统一口径**：以上参数全部是 Python **默认实参**（构造参数或纯函数形参），不存在外部配置文件（仓库无 `config.py`/`.env`/TOML 配置）；「可配」= 构造/调用时传入覆盖默认值。真机调参时通过 `Router(bar=…, difficulty_threshold=…)`、`CloudGate(alpha=…, eta=…)`、`TaskSlicer(n_clusters=…)`、`prefix_hash(text, tenant_salt=…)` 覆盖即可。