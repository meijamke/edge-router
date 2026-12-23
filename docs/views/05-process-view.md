# 进程视图（Process View）— 4+1 视图 · 视图 5/6

> 依据：`src/` 与 `scripts/` 代码（引用均标注 `文件:行`，行号以本文撰写时的 `main` 代码为准）。
> 本视图回答：系统**跑起来后**由哪些进程/活动构成、它们如何协作、并发与资源模型、以及失败与退化路径。
> 与「静态由哪些模块组成」的逻辑视图（`03-logical-view.md`）、「代码物理上如何组织」的开发视图（`04-development-view.md`）不同，本视图只看**运行时**。

## 1. 运行时进程模型（库，无守护进程）

edge-router 是**库**，不是服务：无守护进程、无常驻进程、不监听端口、不 fork 子进程。`src/__init__.py` 只有一行包注释（`src/__init__.py:1`）；只有 `demo.py`、`scripts/*.py` 这些「调用方」自带 `if __name__ == "__main__"`（`src/demo.py:47-49`）。

因此系统**没有独立的 router 进程**：`Router` 对象活在调用方进程里，由调用方在需要时同步调用 `Router.route_step(...)` 做一次决策（`src/orchestrator.py:71-133`）。「决策」与「执行」分离：`route_step` 只算出一个 `RoutingDecision`（`src/orchestrator.py:34-39`），不落地任何发送；是否调用数据面（`DeviceDataPlane.send` / 真机 `send_timed`）由调用方按 `decision.target` 自行决定。

```mermaid
flowchart TB
    subgraph CALLER["调用方进程（agent / bench / 真机脚本）"]
        direction TB
        R["Router（库对象，进程内）<br/>route_step() 同步决策"]
        EXEC["数据面调用<br/>DeviceDataPlane.send / send_timed"]
    end

    subgraph REMOTE["远程设备（Mac，仅真机时）"]
        OLL["ollama :11435 / 内部 llama.cpp"]
    end

    CLOUD["「云」= 决策标签 target=cloud<br/>（决策返回，无网络调用）"]

    R -->|"RoutingDecision(action/target/handoff/slice_id)"| EXEC
    R -.->|"target=cloud 仅标签"| CLOUD
    EXEC -.->|"真机才发 SSH+curl"| OLL
```

要点（依据）：

- 调用方「每 step 一次同步调用」是唯一的决策入口：`route_step` 形参为 `need / self_device / context / candidates / confidence / difficulty / prefix`，返回 `RoutingDecision`（`src/orchestrator.py:71-73`）。
- `route_step` 内部无任何 I/O：只做 `slicer.assign` → `wilson_lb` → `pick_device` → `cloud_gate.decide`（`src/orchestrator.py:88-133`），全程纯 CPU。
- 真机数据面（SSH/curl）在 `Router` **之外**、由调用方进程发起（`src/lianlian/ssh_ollama.py:45-80`），不进 `route_step`。

## 2. 主要运行时活动（四类）

| # | 活动 | 触发方 / 入口 | 是否 I/O | 依据 |
|---|---|---|---|---|
| ① | 在线路由决策 | 调用方每 step 同步调 `Router.route_step` | 否（纯 CPU，O(候选数) 级） | `src/orchestrator.py:71-133` |
| ② | bench / 评测（合成回放） | `async_adapter.run_bench` 逐 step 跑 `route_step` 产 `device_log`；`compare` 算 gap/显著性；`demo.run_demo` 串全链 | 否（纯 CPU） | `src/async_adapter.py:27-35`、`src/compare.py:13-37`、`src/demo.py:21-44` |
| ③ | 真机采样 | `src/lianlian/*`（`ssh_ollama.send_timed` / `llama_cpp.send_chat_logprobs`）＋ `scripts/*.py` 编排 | **是（SSH + HTTP 阻塞）** | `src/lianlian/ssh_ollama.py:45-80`、`src/lianlian/llama_cpp.py:79-117` |
| ④ | ACI 在线更新 | 调用方按步回写 `cloud_gate.update(slice_id, is_misroute)` | 否（纯 CPU） | `src/cloud_gate.py:60-62` |

- **① 在线路由决策**：`route_step` 是同步调用（无 `async`/`await`，`src/orchestrator.py:71`）。一次 step 的算力 = 切片分桶 + Wilson 查表 + 候选线扫取 `min` + 单机阈值比较，为「查表 + 线扫 + 统计」级，守住方案「近零成本决策」口径（《方案设计文档.md》§2.3）。
- **② bench/评测**：`run_bench` 对每个 `Step` 同步循环调 `route_step` 并组装 `DeviceLogRow`（`src/async_adapter.py:31-34`）；`seconds` 为占位常量，真机时替换为实测时延（`src/async_adapter.py:5`）。
- **③ 真机采样**：唯一产生网络 I/O 的活动，全程**阻塞等待**远端返回（详见 §4）。
- **④ ACI 在线更新**：`update` 只改 `ACIThreshold.threshold`（误升级升、未误升级降，夹在 `[0,1]`，`src/cloud_gate.py:31-38`）。它由调用方在决策落地后**按步触发**，不存在后台自旋线程。

## 3. 并发 / 资源模型

**单线程同步**（代码实证）：`src/` 与 `scripts/` 全目录检索 `threading / asyncio / multiprocessing / subprocess / concurrent.futures` **0 命中**——没有任何多线程、协程或子进程。所有活动在同一调用线程内顺序执行。

| 维度 | 口径 | 依据 |
|---|---|---|
| 并发 | 单线程、同步、无锁 | 全 `src/`+`scripts/` 无并发原语（检索 0 命中） |
| `route_step` 复杂度 | 纯计算，无 I/O；候选多次线扫 + `min` → O(候选数) 级（个人设备 1~10，近似 O(1)） | `src/device_router.py:65-75` |
| 真机采样 | IO 阻塞：SSH `exec_command` + `o.read()` 同步等待 | `src/lianlian/ssh_ollama.py:68-71` |
| 有状态对象 | 仅 `Router`（粘性 `_last_target/_last_key`）、`CloudGate`（阈值表）、`TaskSlicer`（质心）、`SliceStats`（计数）4 个；单线程下天然免并发问题 | `src/orchestrator.py:54-55`、`src/cloud_gate.py:47` |
| 网络超时 | curl `--max-time 300`、SSH `timeout=320` | `src/lianlian/ssh_ollama.py:62,68` |
| 模型驻留 | `keep_alive=30m` 让 ollama 保持加载，避免每步重载 | `src/lianlian/ssh_ollama.py:57` |

补充：`route_step` 的「纯计算」不含对候选池 K 的置信度 max 聚合——端云层是单机置信度判断，`decide` 不收 K（`src/cloud_gate.py:7-16`、`src/orchestrator.py:125-133`）。

## 4. 进程间交互（真机数据面）

真机采样时，本机调用方进程与远端设备 shell 之间的完整链路如下（决策在进程内、发送跨 SSH）：

```mermaid
sequenceDiagram
    autonumber
    participant CALLER as 调用方进程<br/>(router 库宿主)
    participant SSH as paramiko SSH 客户端<br/>(进程内)
    participant SHELL as 设备 shell<br/>(jiuwen/synco)
    participant OLL as ollama<br/>127.0.0.1:11435
    participant LCPP as 内部 llama.cpp<br/>(动态端口)

    Note over CALLER: route_step 纯 CPU 决策（无 I/O）
    CALLER->>CALLER: route_step(...) → RoutingDecision(target)

    rect rgb(230, 240, 250)
        Note over CALLER,LCPP: 路径 A：生成答案（/api/chat）
        CALLER->>SSH: send_timed(device, prompt)
        SSH->>SHELL: connect + exec_command(curl)
        SHELL->>OLL: curl 127.0.0.1:11435/api/chat
        OLL-->>SHELL: JSON {message.content}
        SHELL-->>SSH: JSON
        SSH-->>CALLER: (answer, seconds)
    end

    rect rgb(235, 245, 235)
        Note over CALLER,LCPP: 路径 B：采 token logprobs（/v1/chat/completions）
        CALLER->>SSH: send_chat_logprobs(device, prompt)
        SSH->>SHELL: find_port: ps 探测 llama-server --port
        SHELL-->>SSH: 动态端口
        SSH->>SHELL: curl 127.0.0.1:{port}/v1/chat/completions (logprobs:true)
        SHELL->>LCPP: /v1/chat/completions
        LCPP-->>SHELL: choices[0].logprobs.content
        SHELL-->>SSH: JSON
        SSH-->>CALLER: (content, logprobs, seconds)
    end
```

链路要点（依据）：

- 本机 router 进程 ⇄ SSH → 设备 shell → curl → 设备上的 ollama(11435) / 内部 llama.cpp 端口 → JSON 返回。
- SSH 用 `paramiko`，连接参数 `timeout=15, look_for_keys=False, allow_agent=False, AutoAddPolicy`（`src/lianlian/ssh_ollama.py:64-66`）。
- 路径 A 生成：`curl http://127.0.0.1:11435/api/chat`，`num_predict` 默认 2048（`src/lianlian/ssh_ollama.py:45,62`）。
- 路径 B logprobs：ollama 的 `/api/chat` 不暴露 token 级 logprobs，需直连 ollama **内部 llama.cpp** 的 `/v1/chat/completions`（带 `logprobs:true`），端口由 `find_port` 经 `ps` 动态探测（`src/lianlian/llama_cpp.py:3-6,54-67,98`）。
- 模型为 thinking 型（qwen3.6），`num_predict` 过小会只剩 thinking、content 为空，故生成用 2048（`src/lianlian/ssh_ollama.py:49-50`）。

## 5. 失败 / 退化路径

| # | 触发条件 | 退化行为 | 依据 |
|---|---|---|---|
| 1 | `pick_device` 无达标者（能力粗筛 + Wilson 精判后为空）→ 返回 `None` | 进入端云层，不做端端卸载 | `src/device_router.py:67-68`、`src/orchestrator.py:118` |
| 2 | 端云层 `confidence < θ(slice)` | 上云兜底 `RoutingDecision("cloud", "cloud", "text_recompute", slice_id)` | `src/orchestrator.py:131-132` |
| 3 | 端云层 `confidence ≥ θ(slice)` | 本机兜底 `RoutingDecision("local", self_device, "cache", slice_id)` | `src/orchestrator.py:133` |
| 4 | 未注入 `CacheRegistry` | `cache_hit=None`：`pick_device` 退化为距离排序、`plan_handoff` 退到同家族/文本重算档 | `src/orchestrator.py:57-59`、`src/device_router.py:71-75`、`src/handoff.py:29-33` |
| 5 | 粘性目标下线（成员指纹 diff 检测到移除） | 重置 `_last_target`，零停机重选 | `src/orchestrator.py:101-106` |
| 6 | 真机空答案（content 为空） | `answer=""` + stderr 告警；`confidence_proxy` 返回 0.0 | `src/lianlian/ssh_ollama.py:78-79,91-93` |
| 7 | logprobs 端口消失（keep_alive 卸载） | `_find_port_or_warm`：`warm` 重载模型后重试一次 | `src/lianlian/llama_cpp.py:70-76` |
| 8 | `send_chat_logprobs` 响应非法/失败 | 返回 `("", [], dt)` + stderr，不静默吞错 | `src/lianlian/llama_cpp.py:115-117` |
| 9 | 决策 target 为 `cloud`（真机运行器） | 不调真机，`seconds=0.0` 占位记录 | `src/lianlian/runner.py:25-26` |

退化原则：每一层失败都**安全落到上一层**（端端选不出 → 端云判断 → 上云/本机兜底），且真机异常都显式告警而非静默（`src/lianlian/ssh_ollama.py:79`、`src/lianlian/llama_cpp.py:116`）。
