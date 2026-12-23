# 01 · 架构视图（系统上下文与两层架构）

> 基于《方案设计文档.md》的**架构视图**：画系统的**静态结构**——谁调用路由器、路由层依赖谁、两层（端端/端云）怎么分层、哪些横切关注点贯穿全程、以及不可破的红线。动态决策链（一次 `route_step` 的调用顺序、`pick_device` 的选设备次序）见 [02 · 设计视图](02-design-view.md)。
>
> 相关文档：[《方案设计文档.md》](../../方案设计文档.md) · [《开发工单.md》](../../开发工单.md)。

## 0. 约定

- 所有图用 **Mermaid**；每张图下方标注「**依据**」（代码 `文件:行` / 《方案设计文档.md》 §x）。
- 口径约定：**以代码为准**。方案 §12「实现状态」仍是旧口径，差异如实记录在 §5 口径差异表，方案原文不改（避免与其他工单冲突）。
- 「调用方」= 请求入口设备（当次协调者）；路由层只查询、只决策，不实现设备发现/传输协议。
- 图中默认参数均为代码现行默认值（`bar=0.5`、`difficulty_threshold=0.5`、`n_clusters=32`、ACI `α=0.1`）。

EdgeRouter 把每个 task/step 决策为「在哪台设备/云算」，是**分层模型路由**，非 subagent 路由（方案 §1）。路由层本身只做两件事：**查询**（拿候选设备及其能力）+ **决策**（选目标、定交接方式），不实现设备发现/传输协议。

---

## 1. 系统上下文图

```mermaid
flowchart LR
    subgraph CALLER["调用方（个人信任域内）"]
        AGENT["调用方 Agent<br/>每 step 请求一次路由"]
        USER["用户"]
    end

    subgraph ROUTER["路由层 edge-router（系统边界内：只查询、只决策）"]
        RS["Router.route_step(need, self_device, context,<br/>candidates, confidence, difficulty, prefix)"]
        RD["RoutingDecision<br/>action ∈ local / offload / cloud<br/>· target · handoff · slice_id"]
        RS --> RD
    end

    MGMT["设备管理面<br/>DeviceAccess.query() → List&lt;DeviceInfo&gt;<br/>（发现/加入/退出/能力维护）"]
    DATA["设备数据面<br/>DeviceDataPlane.send(device_id, subtask, context)<br/>→ TaskResult(answer, confidence)（传输/交互协议）"]
    CLOUD["云侧兜底<br/>（仅一个决策标签 action = cloud，<br/>路由层不调任何云 API）"]

    AGENT --> RS
    USER --> RS
    RS -->|"候选设备集（query 的产物）"| MGMT
    RD -->|"offload / local 派发"| DATA
    RD -.->|"cloud：仅标签"| CLOUD

    subgraph OUT["系统边界之外（由实现者承担）"]
        DISC["设备发现 / 加入 / 退出协议"]
        TRANS["KV 缓存 / 传输协议"]
    end
    MGMT -.-> DISC
    DATA -.-> TRANS
```

**口径说明（不以图代文，写得对）：**

- 调用方（Agent / 用户）把当前 step 的 `need/candidates/context/confidence/difficulty` 交给 `Router.route_step`，拿回一个 `RoutingDecision`。
- `Router` **不直接持有** `DeviceAccess` / `DeviceDataPlane` 实例：`route_step` 的入参 `candidates: List[DeviceInfo]` 就是 `DeviceAccess.query()` 的产物，由调用方先 `query()` 再传入；产出的 `RoutingDecision`（`offload`/`local`）再由调用方用 `DeviceDataPlane.send()` 派发。路由层只消费两者的接口契约，不绑定具体实现。
- 云侧兜底在代码里只是 `RoutingDecision.action = "cloud"`，没有云 API 依赖，路由层不发起云调用。
- 系统边界：设备发现/接入/能力维护（管理面实现者）、KV 缓存与传输协议（数据面实现者）都在边界之外，路由层不实现协议。

**依据：** 方案 §1（只查询、只决策）§4（两个抽象）；代码 `src/orchestrator.py:71`（`route_step` 签名）、`src/plane/management.py:22`、`src/plane/data.py:19`。

---

## 2. 两层架构图（端端层 ↔ 端云层串联）

```mermaid
flowchart TD
    START(("task / step 入口")) --> SLICE["TaskSlicer.assign(context) → slice_id"]

    SLICE --> Q1{"本机 Wilson ≥ bar 且<br/>difficulty &lt; difficulty_threshold？"}
    Q1 -- "是" --> LOCAL["local（本机）<br/>handoff = cache"]

    Q1 -- "否" --> E2E["端端层：pick_device()"]

    subgraph E2EBOX["端端层（设备选择，src/device_router.py）"]
        direction TB
        STICKY["① 粘性 last_target<br/>（仍在群 + 装得下 + Wilson 达标 → 直接保持）"]
        COARSE["② 能力粗筛<br/>8 维能力逐维 capability ≥ need"]
        WILSON["③ Wilson 精判<br/>wilson_lb ≥ bar"]
        HIT["④ 前缀命中 cache_hit<br/>命中者优先"]
        DIST["⑤ 距离排序<br/>能力向量离需求最近者最优"]
        STICKY --> COARSE --> WILSON --> HIT --> DIST
    end

    E2E --> E2EBOX
    E2EBOX --> Q2{"群内有达标设备？"}
    Q2 -- "是（best）" --> HANDOFF["plan_handoff(src_family, dst_family, hit)<br/>降本三档选交接方式"] --> OFFLOAD["offload（目标设备）<br/>handoff ∈ cache / kv_transfer / text_recompute"]

    Q2 -- "否（None）" --> CG["端云层：CloudGate.decide(confidence, slice_id)"]

    subgraph CGBOX["端云层（上云兜底，src/cloud_gate.py）"]
        THETA["θ(slice) = base(slice)<br/>ACI 在线更新（单机置信度判断，decide 不收 K）"]
    end
    CG --> THETA
    THETA --> Q3{"confidence &lt; θ(slice)？"}
    Q3 -- "是" --> CLOUD["cloud（云）<br/>handoff = text_recompute"]
    Q3 -- "否" --> LOCALFB["local（本机兜底）"]
```

**两层怎么串联（`route_step` 的单调决策循环）：**

1. `slice_id = TaskSlicer.assign(context)` —— 切片先分桶，后续所有统计量按切片取。
2. **第 1 层·本机**：本机 `wilson_lb ≥ bar` 且 `difficulty < difficulty_threshold` → `local`。
3. **第 2 层·端端**：否则调用 `pick_device` 在群内选最优设备。选中有达标设备 → `offload` + `plan_handoff` 定交接方式；选不中（返回 `None`）→ 落端云。
4. **第 3 层·端云**：`CloudGate.decide(confidence, slice_id)`，置信度低于切片阈值 → `cloud`；否则本机兜底 `local`。

**优先级口径（必须与代码一致）：** 端端层 `pick_device` 里**粘性（`last_target`）先于前缀命中（`cache_hit`）**——粘性省「共享前缀 + 已累积步骤 token」，前缀命中只省「共享前缀」，故粘性优先（代码注释已量化论证，两者皆为可选入参、缺省等价退化）。粘性只在「连续 offload 步骤」内生效，`local`/`cloud` 后即清空。

**端云层 K 语义：** `decide` 只比较本机**单机**置信度与 `θ(slice)`，是单机判断；K（候选池大小）只用于端端层 `pick_device` 的粗筛/精判/排序，不参与置信度 max。故 `θ(slice) = base(slice)` 不含 `c·logK` 修正项，`decide` 不收 K。

**依据：** 方案 §5（两层 + 中心化临时协调）§6（Wilson/置信度信号）§7（降本三档）§8（θ(slice)=base(slice)、ACI）；代码 `src/orchestrator.py:71`（串联）、`src/device_router.py:24`（pick_device 与优先级）、`src/cloud_gate.py:52`（threshold）、`src/cloud_gate.py:7`（K 语义）。

---

## 3. 横切关注点

### 3.1 降本三档（`handoff`）

```mermaid
flowchart LR
    GO["offload 交接"] --> Q1{"目标端共享前缀命中？"}
    Q1 -- "是" --> T1["① prefix cache<br/>复用缓存 KV（免 prefill）"]
    Q1 -- "否" --> Q2{"源/目标同模型家族？"}
    Q2 -- "是" --> T2["② 同家族 KV 直传<br/>（免 prefill）"]
    Q2 -- "否" --> T3["③ 文本前缀接力 + 重算<br/>（付 prefill）"]
```

优先级固定：前缀缓存 > 同家族 KV > 文本重算；跨家族 KV 翻译明确不做（`O(家族²)` mapper、需训练、过拟合）。

**依据：** 方案 §7（§3 明确不做跨家族 KV）；代码 `src/handoff.py:21`（`plan_handoff` 三档优先级）。

### 3.2 自校准（切片分桶 + Wilson + ACI）

```mermaid
flowchart TD
    subgraph SC["自校准（每台设备本地、按任务切片分桶）"]
        S["TaskSlicer<br/>字符 n-gram 哈希嵌入 + K-means 在线分桶（默认 32 桶）"]
        W["wilson_lb(successes, trials)<br/>Wilson 下界，样本少自动保守"]
        A["CloudGate ACI<br/>θ(slice) = base(slice)<br/>误升级→收紧 / 未误升级→放松"]
    end
    S -->|"slice_id"| W
    S -->|"slice_id"| A
    W -->|"精判达标 bar"| D["端端/端云决策"]
    A -->|"θ(slice) 升级阈值"| D
```

三个组件共享同一个 `slice_id` 分桶，使「质量闸门（Wilson）」与「升级阈值（ACI）」对同类任务用同一套本地统计，降低跨任务域漂移影响（免训练：字符 n-gram 特征哈希 + 纯 Python K-means，零外部依赖）。

**依据：** 方案 §8（Wilson 下界公式、ACI 在线更新、任务切片）§9（免训练、域漂移以分桶缓解）；代码 `src/slicer.py:32`（TaskSlicer）、`src/wilson.py:11`（wilson_lb）、`src/cloud_gate.py:31`（ACIThreshold.update）。

### 3.3 虚拟组（`virtual_group`）

```mermaid
flowchart LR
    Q["DeviceAccess.query()<br/>一次候选快照"] --> VG["VirtualGroup<br/>{ group_id, members }"]
    VG --> MK["membership_key(members)<br/>排序 + 去重 device_id 元组"]
    MK --> DF["diff(prev_key, curr_key)<br/>→ (added, removed)"]
    DF -->|"removed 含 last_target"| RST["重置粘性 → 零停机重选"]
    DF -->|"added（新成员）"| OBS["纳入下步候选"]
```

组视图只做「视图 + diff」，不实现设备发现协议；设备上下线由两次 `query()` 的指纹差体现，为粘性重选、零停机切换挂靠。

**依据：** 方案 §5（中心化临时协调、无持久 master）；代码 `src/virtual_group.py:17`（VirtualGroup）、`src/virtual_group.py:28`（membership_key）、`src/virtual_group.py:39`（diff）。

---

## 4. 硬约束与红线

| 红线 | 内容 | 依据 |
|---|---|---|
| 零训练 | 决策不含任何训练出的神经网络 | 方案 §2.1 |
| 本地统计自校准 | 每台设备只用自己历史实测（Wilson 下界、置信度阈值、时延 EMA） | 方案 §2.2 |
| 近零成本 | 决策 = 查表 + 排序 + 统计，p99 ≤ 10ms | 方案 §2.3 |
| 退化安全（缺省等价） | 单调规则，每层失败安全落到上一层；可选入参缺省时逐字等价历史行为 | 方案 §2.4 |

**明确不做（引用方案 §3）：** LoRA/微调；技能提示 / ICL / 质量类提示（RSI 类）；跨家族 KV 翻译；训练型路由器（RouteLLM BERT/MF、SkillEval NCDM）；去中心化共识 / 拜占庭容错。各条已在方案 §3 附依据，此处不重复论证，仅作红线引用。

---

## 5. 口径差异表（方案 §12 ↔ 代码现状）

> 方案 §12 仍写「176 测试、T-12~T-15 blocked、15/19 工单」。以下以**代码现状**为准，逐项列出差异；方案原文不改（避免与其他工单冲突）。

| 项目 | 方案 §12（旧口径） | 代码现状（以代码为准） |
|---|---|---|
| 测试数 | 176 测试全绿 | pytest **218 passed**（本视图自审实测） |
| 工单统计 | 15/19 完成，4 张 blocked（T-12~T-15） | 15 完成 + 2 归档（T-12/T-13）+ 2 降级真机验证清单（T-14/T-15） |
| T-12 hidden-state 验证 | blocked（后端不暴露 hidden-states） | 🗄️ 归档：免训练信号已定案，hidden-state 仅可选增强，不再是要件 |
| T-13 K-aware c 标定 | blocked（余数据集） | 🗄️ 归档：max-of-K 多设备路径暂不上、`c·logK` 无消费方（用户拍板） |
| T-14 域漂移量化 | blocked（域漂移余量） | 已重做：32 切片 within/across 口径落地 `src/drift.py` + `scripts/logprobs_drift.py` |
| T-15 同家族 KV 验证 | blocked（后端不暴露 KV） | 📋 降级真机验证清单：三档决策已落地，剩后端 KV 接口 |
| W1 / W2 | 未提及 | 已合入：W1 虚拟组 + 决策粘性（`last_target`）、W2 前缀缓存命中（`cache_hit` + `prefix_hash`） |

**依据：** 测试数 = 本视图 `python -m pytest -q` 实测 218 passed；工单状态 = `开发工单.md` 汇总表 + git 历史（T-12/T-13 归档、T-14 重做、W1/W2 合入）；代码模块 = `src/virtual_group.py`、`src/device_router.py`（`last_target`）、`src/cache_registry.py`、`src/handoff.py`、`src/drift.py`。

---

*本文档只新增本文件，不改业务代码、不改方案设计文档。*