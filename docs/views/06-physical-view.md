# 物理视图（Physical View）— 4+1 视图 · 视图 6/6

> 依据：代码（`src/lianlian/*`、`scripts/*`、`src/orchestrator.py`）＋《真机执行日志.md》＋ `results/` 产物。引用均标注出处（代码为 `文件:行`）。
> 本视图回答：系统**落在哪些物理节点**上、每节点跑什么、用什么协议彼此连接、凭据/安全与部署约束长什么样。

## 1. 部署拓扑图

```mermaid
flowchart TB
    subgraph HOST["调用方宿主（个人信任域）"]
        APP["调用方进程<br/>agent / bench / scripts"]
        R["edge-router 库<br/>Router.route_step（进程内）"]
    end

    subgraph JIUWEN["设备 jiuwen · 192.168.3.5（Mac）"]
        OJ["ollama :11435<br/>qwen3.6:35b-a3b-q4_K_M"]
        LJ["ollama 内部 llama.cpp<br/>动态端口（find_port 探测）"]
    end

    subgraph SYNCO["设备 synco · 192.168.3.4（Mac）"]
        OS["ollama :11435<br/>qwen3.6:35b-a3b-q4_K_M"]
        LS["ollama 内部 llama.cpp<br/>动态端口（find_port 探测）"]
    end

    CLOUD["「云」= 决策标签<br/>RoutingDecision.target=cloud<br/>（无云端点 URL / 无 SDK / 无密钥）"]

    APP --> R
    R -.->|"决策返回 target=cloud，只是标签"| CLOUD
    APP -- "paramiko SSH + curl 127.0.0.1:11435/api/chat" --> OJ
    APP -- "paramiko SSH + curl 127.0.0.1:11435/api/chat" --> OS
    APP -- "SSH + curl /v1/chat/completions（find_port 端口）" --> LJ
    APP -- "SSH + curl /v1/chat/completions（find_port 端口）" --> LS
```

要点（依据）：

- 设备 IP：jiuwen=`192.168.3.5`、synco=`192.168.3.4`（`scripts/device_run_2026-12-19.py:66`；《真机执行日志.md》2026-12-19 18:00 探测）。
- 路由器（库）运行在**调用方宿主进程内**（见 `05-process-view.md` §1），不独占物理节点。
- 「云」在代码里**只是决策标签**：`route_step` 返回 `RoutingDecision(..., target="cloud", ...)`（`src/orchestrator.py:132`），全 `src/` 无任何云 HTTP 端点 URL、云 SDK 或 API 密钥（检索无命中），即「无云端点 URL 就如实写无」。
- NVIDIA PAIR 若 idle，其 ollama 服务的 11435 与 edge-router **共用**（《真机执行日志.md》18:50 第四轮：“NVIDIA PAIR 仍运行但 idle……其 ollama 服务的 11435 正好可供 edge-router 用 → 共存、不 kill”）。

## 2. 节点职责 / 连接协议

| 节点 | 角色 | 职责 | 依据 |
|---|---|---|---|
| 调用方宿主 | 路由器宿主 | 进程内跑 `Router`，每 step 决策；真机时经 SSH 发 curl 到设备 | `src/orchestrator.py:71`、`src/lianlian/ssh_ollama.py:45-80` |
| jiuwen / synco（Mac） | 计算设备 | 由 ollama 服务 `qwen3.6:35b-a3b-q4_K_M` 执行生成 / 提供 logprobs | `src/lianlian/ssh_ollama.py:20`、`scripts/lianlian.py:31-32` |
| 「云」 | 决策标签 | `target="cloud"`，无实际端点 | `src/orchestrator.py:37,132` |

连接协议（两平面分离）：

- **管理面**：`DeviceAccess.query()` 是抽象 `Protocol`（`src/plane/management.py:22-25`），路由层只查询、不实现发现协议。真机/脚本用**可控名单**在代码里直接构造 `DeviceInfo`（`src/demo.py:22-25`、`scripts/lianlian.py:31-32`），模拟「本机控制可见性」。
- **数据面**：`DeviceDataPlane.send()` 是抽象 `Protocol`（`src/plane/data.py:19-23`）；真机落点是 `ssh_ollama.send_timed` / `llama_cpp.send_chat_logprobs`。
- **传输协议**：`paramiko` SSH（`timeout=15, look_for_keys=False, allow_agent=False, AutoAddPolicy`）登录设备后，在**设备本机**用 `curl` 打 `127.0.0.1` 回环端口——生成走 `11435/api/chat`（`src/lianlian/ssh_ollama.py:62-68`），logprobs 走内部 llama.cpp 的动态端口 `/v1/chat/completions`（`src/lianlian/llama_cpp.py:54-67,98`）。
- **端口**：ollama 固定 `11435`（`src/lianlian/ssh_ollama.py:62`）；内部 llama.cpp 端口**动态**，运行时经 `ps ... grep --port` 探测（`src/lianlian/llama_cpp.py:61-62`）。

## 3. 凭据 / 安全

- 设备凭据存 `src/lianlian/nodes.json`，格式 `{"name": [ip, user, pwd], ...}`（`src/lianlian/ssh_ollama.py:28-30`），被 `.gitignore` 忽略、**绝不入库**（`.gitignore:6`）。
- 本视图**不写任何节点内容或密码**；只写公开的设备名与 IP（jiuwen/synco 及其 `192.168.3.x` 地址，出处见 §1）。
- **懒加载**：`import` 不读文件，只有真机数据面调用（`send_timed` / `find_port` / `send_chat_logprobs`）才 `_load_nodes()`（`src/lianlian/ssh_ollama.py:33-42`）；无 `nodes.json` 的干净 checkout 也能正常跑纯逻辑测试。
- **防 shell 注入**：prompt 先 base64 编码，经管道 `base64 -d` 喂给 curl，绝不把 prompt 拼进 shell 引号串（`src/lianlian/ssh_ollama.py:60-62`、`src/lianlian/llama_cpp.py:97-98`）。

## 4. 真机实测口径（依据《真机执行日志.md》）

- 两台设备 11435 服务 **qwen3.6:35b-a3b-q4_K_M**；jiuwen 于 18:13 后台 `ollama pull` 成功、synco 已就绪（《真机执行日志.md》18:12、18:50）。
- Case 0 模型 serving 验通（margin 采样）：jiuwen `0.9746 / 0.9501`，synco `0.7156 / 0.9448`（日志 19:00 Case 0）。
- Case 1：W1 决策粘性 + W2 前缀缓存命中，真机 margin 数据 **PASS**（日志 Case 1）。
- Case 2/3：T-13 采 margin 定 c（初值 c≈0.014~0.016，CI 含 0，不改默认）、T-14 域漂移（jiuwen 0.0741 / synco 0.181），均**初步结果**（日志 Case 2/3）。
- 产物已入库 `results/`：`canonical_questions_seed.json`、`device_run_2026-12-19.json`（写入口 `scripts/device_run_2026-12-19.py:24-25,122`）、`lianlian_result.json`。

## 5. 部署约束（只写有依据的）

| 约束 | 口径 | 依据（出处） |
|---|---|---|
| 设备拓扑 | 2 台 Mac（jiuwen / synco）双机小集群，另有不可用 admin | `scripts/lianlian.py:31-32`（注释“admin 已规划不可用”）、`src/demo.py:24-25` |
| 模型 | `qwen3.6:35b-a3b-q4_K_M`（thinking 型） | `src/lianlian/ssh_ollama.py:20` |
| 模型体积 | 拉取约 **~24GB**（`ollama pull` 后 free 回升到 ~26GB） | 《真机执行日志.md》18:12 待办 |
| 设备内存 | jiuwen 64GB；NVIDIA PAIR 的 qwen4（~25GB）曾占满，free 低至 ~222MB | 《真机执行日志.md》18:12 关键发现 |
| K（候选池） | 真机 c 标定按双机 `k=2`（`estimate_c_ci(..., k=2, ...)`） | `scripts/device_run_2026-12-19.py:96` |
| 端口 | ollama 固定 `11435`；内部 llama.cpp 动态端口 | `src/lianlian/ssh_ollama.py:62`、`src/lianlian/llama_cpp.py:54-67` |
| 并发 | 单线程同步，SSH 为阻塞 I/O | 全 `src/` 无并发原语（见 `05-process-view.md` §3） |
| 云端点 | 无（`target="cloud"` 仅决策标签） | `src/orchestrator.py:132`；全 `src/` 无云 URL |
| NVIDIA PAIR 共存 | PAIR idle 时共用 11435，不 kill | 《真机执行日志.md》18:50 第四轮 |