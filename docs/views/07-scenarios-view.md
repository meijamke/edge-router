# 场景视图（Scenario View）— 4+1 视图 · 视图 5/5

> 依据：`src/` 与 `scripts/` 代码（全部引用均标注 `文件:行`，行号以本文撰写时的 `main` 代码为准）。
> 本视图回答：系统**端到端怎么跑**——6 个关键场景各自的触发、主流程、异常/退化与代码依据。
> 场景视图是 4+1 的「+1」：把前 4 个结构视图（架构 01 / 设计 02 / 逻辑 03 / 开发 04）串成可执行的端到端用例；它不新增任何机制，只复述代码里真实存在的调用链。

## 0. 约定

- 所有图用 **Mermaid**；每张图下方标注「**依据**」（代码 `文件:行`）。
- 「调用方」= 请求入口设备（当次协调者）：每步只调用 `Router.route_step` 拿决策，派发/传输由数据面承担。
- 默认参数均为代码现行默认值（`bar=0.5`、`difficulty_threshold=0.5`、`n_clusters=32`、`alpha=0.1`、`eta=0.05`）。
- S1 是主骨架；S2/S3/S4 是 S1 主流程里「端端/端云」两个分支内部的关键机制，逐一放大。

## 1. 场景总览图

```mermaid
flowchart LR
    subgraph SCEN["6 个关键场景"]
        S1["S1 一步路由三出口<br/>local / offload / cloud"]
        S2["S2 设备下线零停机重选（W1）"]
        S3["S3 前缀缓存命中优选（W2）"]
        S4["S4 上云兜底 + ACI 回写"]
        S5["S5 真机标定 / 漂移采样（T-14）"]
        S6["S6 离线评估 / 显著性"]
    end

    subgraph MOD["用到的模块（src/ · scripts/）"]
        M1["orchestrator.Router.route_step<br/>+ RoutingDecision"]
        M2["virtual_group.membership_key / diff<br/>+ device_router.pick_device"]
        M3["cache_registry.prefix_hash / cache_hit<br/>+ handoff.plan_handoff"]
        M4["cloud_gate.CloudGate.decide / update"]
        M5["scripts/logprobs_drift.py<br/>+ src/drift.py"]
        M6["scripts/eval_canonical.py · async_adapter<br/>metrics · compare · gain_offset"]
    end

    S1 --> M1
    S2 --> M2
    S3 --> M3
    S4 --> M4
    S5 --> M5
    S6 --> M6
```

| 场景 | 触发 | 出口 / 结论 | 主要模块（`文件:行`） |
|---|---|---|---|
| S1 一步路由三出口 | 每次 step 调 `route_step` | `local` / `offload` / `cloud` 三选一 | `orchestrator.py:71-133` |
| S2 下线零停机重选（W1） | `membership_key` 指纹变化检出 `last_target` 被移除 | 置 `None` → `pick_device` 重选存活者 → 粘性恢复 | `virtual_group.py:28,39` · `device_router.py:58-75` |
| S3 前缀命中优选（W2） | 数据面传共享 `prefix` | `prefix_hash`→`cache_hit`→命中者优先→`plan_handoff` 返回 `cache` | `cache_registry.py:27,17` · `handoff.py:21` |
| S4 上云兜底 + ACI | 无达标设备（`pick_device` 返回 `None`） | `decide(confidence, slice_id)`→`cloud`，否则 `local`；ACI `update` 回写 | `cloud_gate.py:56,60,31` |
| S5 真机标定 / 采样（T-14） | 真机 ollama 采 margin | `within/across` → `assess_granularity` 粒度结论 | `logprobs_drift.py:132-196` · `drift.py:85,126,144` |
| S6 离线评估 | `eval_canonical.py` / `run_bench` | `metrics`→`compare`→`gain_offset`（Δwall/Δacc） | `metrics.py` · `compare.py` · `gain_offset.py` |

## 2. S1 一步路由（三种出口）

**触发**：调用方（请求入口设备）把本步的 `need / self_device / context / candidates / confidence / difficulty / prefix` 交给 `Router.route_step`，期望得到一个 `RoutingDecision`。

```mermaid
flowchart TD
    A(["route_step(need, self_device, context,<br/>candidates, confidence, difficulty, prefix)"]) --> SL["slice_id = TaskSlicer.assign(context)<br/>orchestrator.py:88"]
    SL --> Q1{"本机 wilson_lb ≥ bar<br/>且 difficulty &lt; difficulty_threshold ?"}
    Q1 -- "是 · 出口 ①" --> L["_reset_sticky() 清粘性<br/>RoutingDecision('local', self_device, 'cache', slice_id)"]
    Q1 -- "否" --> STK["W1/W2 状态机：membership_key→diff 检下线，<br/>prefix_hash 求缓存 key（S2/S3 放大）"]
    STK --> PK["pick_device(need, candidates, wilson_lb, slice_id,<br/>bar, last_target, cache_hit, prefix_hash)"]
    PK --> Q2{"best 存在（群内有达标设备）?"}
    Q2 -- "是 · 出口 ②" --> OF["_last_target = best（粘性写入）<br/>plan_handoff(src, dst, hit)<br/>RoutingDecision('offload', best, plan.mode, slice_id)"]
    Q2 -- "否（无达标设备）" --> RESET["_reset_sticky() 清粘性"]
    RESET --> Q3{"cloud_gate.decide(confidence, slice_id)<br/>== 'cloud' ?"}
    Q3 -- "是 · 出口 ③a" --> CL["RoutingDecision('cloud', 'cloud', 'text_recompute', slice_id)"]
    Q3 -- "否 · 出口 ③b" --> LB["RoutingDecision('local', self_device, 'cache', slice_id)"]
```

**依据**：`src/orchestrator.py:71-133`（`route_step` 全链）、`src/orchestrator.py:34-39`（`RoutingDecision` 四字段 action/target/handoff/slice_id）、`src/orchestrator.py:88`（切片分桶）、`src/orchestrator.py:93-96`（出口 ① 本机）、`src/orchestrator.py:98-123`（出口 ② 端端）、`src/orchestrator.py:125-133`（出口 ③ 端云/本机兜底）。

**异常与退化**：

- 三个出口是**互斥且单调**的：本机判据命中即返回，不再评估群内；群内无达标设备才落到端云层。
- 每个出口的 `handoff` 固定：`local`/`local 兜底` 为 `cache`，`offload` 为 `plan_handoff` 的档位，`cloud` 为 `text_recompute`。
- 出口 ①、③ 都会 `_reset_sticky()`（`orchestrator.py:95,130`）：粘性只在「连续 offload 步骤」内有效，跨本机/上云步骤后旧 offload 目标缓存已冷，不粘。

## 3. S2 设备下线零停机重选（W1）

**触发**：上次 offload 目标设备 A 在下一次 `route_step` 之前下线（`DeviceAccess.query()` 返回的候选集不再含 A），`membership_key` 指纹随之变化。

```mermaid
sequenceDiagram
    autonumber
    participant C as 调用方
    participant R as Router.route_step
    participant V as virtual_group
    participant D as pick_device

    Note over R: 上次 offload 已写 _last_target=A<br/>_last_key=membership_key(旧候选集)
    C->>R: route_step(..., candidates')（A 已下线）
    R->>V: membership_key(candidates')
    V-->>R: curr_key（排序去重 device_id 元组）
    R->>V: diff(_last_key, curr_key)
    V-->>R: (added, removed)
    alt _last_target(A) ∈ removed
        R->>R: _last_target = None（触发零停机重选）
    end
    R->>R: _last_key = curr_key（更新指纹）
    R->>D: pick_device(..., last_target=None, cache_hit, prefix_hash)
    alt 粘性守卫未命中（last_target=None）→ 走主流程
        D-->>R: 粗筛 → Wilson 精判 →（命中优先）→ 距离排序，best = B（存活者）
    end
    R->>R: _last_target = B（粘性恢复，后续步骤粘住 B）
    R-->>C: RoutingDecision('offload', B, plan.mode, slice_id)
```

**依据**：`src/virtual_group.py:28-36`（`membership_key`：排序去重后 device_id 元组）、`src/virtual_group.py:39-47`（`diff` 返回 `(added, removed)`）、`src/orchestrator.py:101-106`（下线检测 + 指纹更新）、`src/device_router.py:58-62`（粘性守卫：仍在候选 + `fits` + Wilson 达标才保持）、`src/device_router.py:65-75`（重选主流程）、`src/orchestrator.py:119`（`_last_target = best` 粘性恢复）。

**异常与退化**：

- **零停机**：不抛错、不中断，直接在下一次 `route_step` 里由 `diff` 检出并重选存活者。
- 粘性守卫在 `pick_device` 里还有第二道保护：即便 `diff` 未检出，`last_target` 若不在 `candidates` 或不再 `fits`/Wilson 达标，同样不返回它（`device_router.py:58-62`），因此不会「死粘」已冷/已弱化的目标。
- `last_target=None` 时与历史行为逐字等价（向后兼容，`device_router.py:34-35`）。

## 4. S3 前缀缓存命中优选（W2）

**触发**：数据面/引擎把「共享前缀」（system prompt + few-shot + 稳定会话前缀）截取后作为 `prefix` 显式传入，路由层据此查「哪台设备缓存了这段前缀」并优选。

```mermaid
sequenceDiagram
    autonumber
    participant C as 调用方（数据面）
    participant R as Router.route_step
    participant CR as CacheRegistry
    participant D as pick_device
    participant H as plan_handoff

    C->>R: route_step(..., prefix=P)
    Note over R: 路由层只对 prefix 求 key，不解析 context 结构
    R->>R: ph = prefix_hash(prefix if prefix is not None else context)
    R->>D: pick_device(..., cache_hit=CR.cache_hit, prefix_hash=ph)
    D->>CR: cache_hit(d, ph)（逐个幸存设备查命中）
    CR-->>D: True / False
    alt 存在命中者
        D-->>R: best = 命中者（命中者内按能力距离取最近）
    else 无命中 或 未传 cache_hit
        D-->>R: best = 全体幸存者按距离取最近（退化）
    end
    R->>CR: hit = cache_hit(best, ph)
    R->>H: plan_handoff(self_family, dst_family, hit)
    H-->>R: HandoffPlan('cache', '前缀命中缓存，免 prefill')
    R-->>C: RoutingDecision('offload', best, 'cache', slice_id)
```

**依据**：`src/orchestrator.py:71,73`（`prefix` 入参）、`src/cache_registry.py:27-38`（`prefix_hash`：md5 确定性哈希、租户盐参与）、`src/cache_registry.py:17-24`（`CacheRegistry.cache_hit` 协议）、`src/orchestrator.py:57-59`（`_cache_hit` 未注入时返回 `None`）、`src/orchestrator.py:114`（`ph` 计算）、`src/orchestrator.py:115-117`（传 `cache_hit`/`prefix_hash` 给 `pick_device`）、`src/device_router.py:71-74`（命中者内按距离优先）、`src/orchestrator.py:121-122`（`hit` 查询 + `plan_handoff`）、`src/handoff.py:29-30`（`prefix_in_cache` 为真 → `cache` 档）。

**异常与退化**：

- `prefix=None`（口径未落地）→ 退化为对整段 `context` 哈希（`orchestrator.py:114`），属占位接线：整段 context 每多一步 key 就变，跨步共享前缀永不命中（`orchestrator.py:78-79` 已声明此限制）。
- 未注入 `CacheRegistry` → `cache_hit=None` → `pick_device` 直接退化为距离排序，`hit=False` → `plan_handoff` 退到同家族/重算档（向后兼容）。
- **优先级**：粘性（`last_target`）先于前缀命中（`cache_hit`），量化理由见 `device_router.py:41-50`——粘性省「共享前缀 + 已累积步骤 token」≥ 命中省「共享前缀」。故命中优先只在粘性未命中时生效。

## 5. S4 上云兜底 + ACI 回写

**触发**：S1 出口 ② 的前置——`pick_device` 返回 `None`（无任何设备同时满足能力粗筛 + Wilson 精判），落端云层单机置信度判断。

```mermaid
flowchart TD
    A(["pick_device 返回 None<br/>（无达标设备）"]) --> RS["_reset_sticky() 清粘性<br/>orchestrator.py:130"]
    RS --> D{"CloudGate.decide(confidence, slice_id)<br/>confidence &lt; θ(slice) ?"}
    D -- "是（低于阈值）" --> CL["cloud<br/>RoutingDecision('cloud', 'cloud', 'text_recompute', slice_id)"]
    D -- "否（不低于阈值）" --> LB["local 兜底<br/>RoutingDecision('local', self_device, 'cache', slice_id)"]
    CL -.-> OBS["本步结果观测 → is_misroute<br/>（该本机却升了云 = 误升级）"]
    LB -.-> OBS
    OBS --> UP["CloudGate.update(slice_id, is_misroute)<br/>→ ACIThreshold.update(is_misroute)"]
    UP -->|"误升级: θ += η·(1−α)<br/>未误升级: θ −= η·α"| TH["回写该切片 base(slice)"]
```

**依据**：`src/device_router.py:67-68`（`pick_device` 无达标返回 `None`）、`src/orchestrator.py:130-133`（`_reset_sticky` 后 `decide` 分支）、`src/cloud_gate.py:56-58`（`decide`：`confidence < θ → 'cloud'` 否则 `'local'`）、`src/cloud_gate.py:52-54`（`θ(slice)=base(slice)`）、`src/cloud_gate.py:31-38`（`ACIThreshold.update` 收紧/放松）、`src/cloud_gate.py:60-62`（`CloudGate.update` 回写切片 base）。

**异常与退化**：

- 端云层是**单机置信度判断**：`decide` 不收 K，`θ(slice)=base(slice)` 不含 `c·logK` 修正（K 只用于 `pick_device` 的候选池），见 `cloud_gate.py:7-16`。
- **ACI 回写不在 `route_step` 内部**：`route_step` 只产出决策；`CloudGate.update(slice_id, is_misroute)` 由调用方在观测本步结果后回写（`is_misroute` 定义见 `cloud_gate.py:5`）。当前代码库中该回写接口已实现并有单测（`tests/test_cloud_gate.py`），但尚未接入 demo/真机主循环。
- 误升级 → 阈值升高（收紧、少升级）；未误升级 → 阈值降低（放松），阈值夹在 `[0, 1]`（`cloud_gate.py:33-37`）。

## 6. S5 真机标定 / 漂移采样（T-14 重做口径）

**触发**：需要在路由器**真实 32 K-means 切片**上分桶采 margin，量化切片粒度是否合适（保持 32 / 增 / 减）。

```mermaid
flowchart TD
    A(["scripts/logprobs_drift.py main"]) --> B["load_questions(题集)<br/>缺省读 canonical_questions.json，缺失退内置种子"]
    B --> C(["gather_samples(device, prompts)"])
    subgraph SAMP["真机采样（logprobs_drift.py:132-150）"]
        D["TaskSlicer(n_clusters=32) 与路由同一构造"]
        D --> E["warm(device) 加载模型<br/>（ollama keep_alive）"]
        E --> F["send_chat_logprobs(device, q, n_probs=2)<br/>直连 ollama 内部 llama.cpp /v1/chat/completions"]
        F --> G["extract_pairs(probs) → (top1, top2) 线性概率"]
        G --> H["margin_mean(pairs) → 逐 token 平均 margin"]
        H --> I["TaskSlicer.assign(q) → slice_id"]
    end
    C --> D
    I --> J["build_report(device, n_clusters, rows)<br/>按 slice_id 聚合 by_slice"]
    J --> K["within_slice_spread(by_slice)<br/>pooled 切片内样本标准差"]
    J --> L["across_slice_separation(by_slice)<br/>切片均值标准差"]
    K --> M["assess_granularity(by_slice, n_clusters=32)"]
    L --> M
    M --> N["verdict ∈ keep / increase / decrease / marginal / insufficient"]
    N --> O(["写 results/drift_report.json + 打印建议"])
```

**依据**：`scripts/logprobs_drift.py:199-221`（`main` 编排）、`scripts/logprobs_drift.py:132-150`（`gather_samples`：构造 slicer → warm → 采 margin → assign）、`scripts/logprobs_drift.py:153-196`（`build_report`）、`src/lianlian/ssh_ollama.py:83-88`（`warm` 走 ollama 加载）、`src/lianlian/llama_cpp.py:79-117`（`send_chat_logprobs`）、`src/lianlian/llama_cpp.py:26-40,43-51`（`extract_pairs` / `margin_mean`）、`src/drift.py:85-123`（`within_slice_spread`）、`src/drift.py:126-141`（`across_slice_separation`）、`src/drift.py:144-205`（`assess_granularity`）、粒度判据 `src/drift.py:16-23`。

**异常与退化**：

- **数据不足**：非空切片 `< 2` → `insufficient`，无法判断，需覆盖更多切片后重测（`drift.py:159-165`）。
- **过细**：`across_std ≤ eps`（切片均值几乎无差）→ `decrease`（`drift.py:166-173`）。
- **保持/边际/过粗**：按 `within/across` 比值 `≤0.5` / `(0.5, 1.0]` / `>1.0` 判定（`drift.py:175-194`）。
- 采样须用**尚未分过桶的干净 slicer** 并按 samples 顺序分桶，才与路由在线归簇同状态演化（`drift.py:69-72`）。
- 本模块只做量化与建议，**不参与也不改变路由决策语义**（`drift.py:25-26`）。

## 7. S6 离线评估（T-13/16/17/18/19）

**触发**：离线评估路由器的准确率/时延/设备占比，并对 oracle / PAIR / baselines 做显著性对比与协作增益量化。两条入口并行：真机判分（`eval_canonical.py`）与决策回放（`run_bench`）。

```mermaid
flowchart TB
    subgraph P["① 跑分 / 决策回放"]
        E1["scripts/eval_canonical.py<br/>send_chat_logprobs → grade_one → (margin, correct)<br/>calibrate_threshold 标定每切片 θ"]
        E2["async_adapter.run_bench(router, steps)<br/>每 step route_step → device_log(node)"]
    end
    subgraph M["② 指标 metrics"]
        M1["accuracy(rows)"]
        M2["avg_wall(cases) / device_ratio(cases)"]
    end
    subgraph C["③ 对比 compare"]
        C1["gap_to_oracle(new_acc, oracle_acc)"]
        C2["mcnemar_significant(new, baseline)"]
        C3["build_scorecard(新算法/oracle/PAIR/baselines)"]
    end
    subgraph G["④ 协作增益 gain_offset"]
        G1["latency_offset(wall_s, wall_b) → Δwall"]
        G2["accuracy_offset(correct_s, correct_b) → Δacc"]
        G3["gain_offset → {Δwall, Δacc}"]
    end
    E1 --> M1
    E2 --> M2
    M1 --> C1
    M1 --> C2
    C1 --> C3
    C2 --> C3
    M2 --> C3
    C3 --> G1
    C3 --> G2
    G1 --> G3
    G2 --> G3
```

**依据**：`scripts/eval_canonical.py:55-104`（判分 + 阈值扫描 + 标定）、`scripts/eval_canonical.py:36-52`（`grade_one` 按 `answer_type` 分派）、`src/eval/harness.py:405-429`（`calibrate_threshold` 离线初值标定）、`src/async_adapter.py:27-35`（`run_bench`：每 step `route_step` → `DeviceLogRow`）、`src/bench_loader.py:20-25`（`DeviceLogRow`）、`src/metrics.py:13-17,20-25,28-38`（`accuracy` / `avg_wall` / `device_ratio`）、`src/compare.py:13-15`（`gap_to_oracle`）、`src/compare.py:18-31`（配对 McNemar 显著性）、`src/compare.py:34-37`（`build_scorecard`）、`src/gain_offset.py:24-38,41-54,62-74`（`latency_offset` / `accuracy_offset` / `gain_offset`）。

**异常与退化**：

- **未判分显式计数**：`grade_one` 抽不出作答/判不了返回 `None`，计入「未判分」而非静默当错（`eval_canonical.py:44-52,81-82`）。
- **显著性不只看绝对数**：配对 McNemar 只在 discordant 对上统计；无 discordant 对返回 `False`（`compare.py:27-28`），吸收「很多路由器不显著优于简单基线」的教训（`compare.py:5-6`）。
- **offset 退化**：任一序列无有效 wall（`wall>0`）→ `Δwall=0.0`；无真值序列 → 省略 `Δacc` 键（`gain_offset.py:32-38,48-49,67-74`）。
- `run_bench` 的 `seconds` 为占位（真机替换实测时延，标 blocked），决策本身是真实免训练逻辑（`async_adapter.py:5`）。
