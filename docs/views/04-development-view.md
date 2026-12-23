# 开发视图（Development View）— 4+1 视图 · 视图 4/5

> 依据：仓库实际文件与 `.gitignore`。本视图回答：代码在**物理上如何组织**（目录树）、每个目录职责、模块↔测试对应、脚本用途、依赖与运行方式、以及代码规模。行数/测试数均为本文撰写时实测。

## 1. 目录树

```
edge-router/
├── src/                      # 路由核心（分层模型路由），包入口
│   ├── __init__.py
│   ├── plane/                # 设备接口层（管理面 + 数据面抽象）
│   │   ├── __init__.py
│   │   ├── management.py     #   DeviceInfo + DeviceAccess.query()
│   │   └── data.py           #   TaskResult + DeviceDataPlane.send()
│   ├── orchestrator.py       # 决策核心：Router.route_step 端到端编排
│   ├── device_router.py      # 决策核心：pick_device 端端选设备
│   ├── cloud_gate.py         # 决策核心：CloudGate/ACIThreshold 端云升级门
│   ├── handoff.py            # 决策核心：plan_handoff 降本三档
│   ├── consensus.py          # 决策核心：ABC 一致性投票
│   ├── routeability.py       # 决策核心：routeability 门禁 + 部署承诺边际
│   ├── signals.py            # 信号与校准：confidence_margin/neg_entropy/difficulty
│   ├── slicer.py             # 信号与校准：TaskSlicer K-means 在线分桶
│   ├── wilson.py             # 信号与校准：Wilson 下界 + SliceStats
│   ├── virtual_group.py      # 协作与缓存：虚拟组 + membership_key/diff
│   ├── cache_registry.py     # 协作与缓存：CacheRegistry + prefix_hash
│   ├── gain_offset.py        # 协作与缓存：协作增益 offset（评估指标）
│   ├── drift.py              # 协作与缓存：域漂移量化（within/across）
│   ├── metrics.py            # 评估：accuracy/avg_wall/device_ratio
│   ├── bench_loader.py       # 评估：Async-RBench 数据加载
│   ├── compare.py            # 评估：对比表 + McNemar 显著性
│   ├── async_adapter.py      # 评估：PAIR drop-in 接入（run_bench）
│   ├── demo.py               # 演示：端到端合成 demo
│   ├── eval/
│   │   ├── __init__.py
│   │   └── harness.py        # 真值判分/聚合/阈值标定（纯函数）
│   └── lianlian/             # 真机数据面（SSH + curl 直连 ollama / llama.cpp）
│       ├── __init__.py
│       ├── runner.py         #   run_lianlian：route_step → 真实 send
│       ├── ssh_ollama.py     #   send_timed + warm + confidence_proxy（11435 端口）
│       └── llama_cpp.py      #   send_chat_logprobs + extract_pairs/margin_mean（token logprobs）
├── tests/                    # 单测（25 个 test_*.py，纯逻辑，干净 checkout 可跑）
├── scripts/                  # 真机联调 / 标定 / 验证脚本（6 个，见 §3）
├── results/                  # 真机执行产物（JSON，已入库，见 §5）
├── docs/                     # 文档（含本 views/ 系列）
├── README.md                 # 项目说明 + 运行方式
├── requirements.txt          # 依赖：pytest、paramiko
├── conftest.py               # 让 tests/ 能 import 到 src 包
└── .gitignore                # 忽略规则（见 §5）
```

目录职责：

| 目录 | 职责 |
|---|---|
| `src/plane/` | 设备**接口层**：管理面 `DeviceAccess.query()` 与数据面 `DeviceDataPlane.send()` 两个 `Protocol`，路由层只消费、不实现协议 |
| `src/`（平铺模块） | 路由核心，按「决策核心 / 信号与校准 / 协作与缓存 / 评估 / 演示」分组（分组依据见 `03-logical-view.md` §1） |
| `src/eval/` | 真值评测 harness：判分（judge/judge_numeric/judge_expression）、聚合、阈值标定、K-aware c 估计（纯函数） |
| `src/lianlian/` | 真机**数据面**：SSH + curl 直连 ollama（`ssh_ollama.py`）与内部 llama.cpp 的 logprobs（`llama_cpp.py`），真正调设备、产出真实时延/置信度 |
| `tests/` | 单测；仅覆盖纯逻辑，干净 checkout（无 `nodes.json`、无真机）即可跑通 |
| `scripts/` | 真机编排/标定入口；真机步骤只在 `scripts` 层调用，判分/估计等纯逻辑下沉到 `src/eval/harness.py` 等并被单测覆盖 |
| `results/` | 真机执行产出（题集 seed、`device_run_2026-12-19.json`、`lianlian_result.json`） |
| `docs/` | 方案/工单/审视结论 + 本 4+1 视图系列 |

## 2. 模块 → 测试对应矩阵

`tests/` 下共 **25** 个测试文件（按实际文件列出；任务描述中的「26」与仓库实际差 1，以本表为准）。

| 测试文件 | 覆盖的 src 模块 / scripts 脚本 | 行数 |
|---|---|---|
| `test_answer_dispatch.py` | `src/eval/harness.py`（judge_by_type / infer_answer_type / grade_all 分派） | 178 |
| `test_async_adapter.py` | `src/async_adapter.py`（run_bench） | 47 |
| `test_bench_loader.py` | `src/bench_loader.py`（AsyncRBenchLoader） | 38 |
| `test_cache_registry.py` | `src/cache_registry.py`（prefix_hash / CacheRegistry mock） | 45 |
| `test_cloud_gate.py` | `src/cloud_gate.py`（CloudGate） | 39 |
| `test_compare.py` | `src/compare.py`（mcnemar_significant / build_scorecard） | 28 |
| `test_consensus.py` | `src/consensus.py`（consensus） | 23 |
| `test_demo.py` | `src/demo.py`（run_demo） | 13 |
| `test_device_router.py` | `src/device_router.py`（pick_device） | 139 |
| `test_drift.py` | `src/drift.py`（within/across/assess_granularity） | 148 |
| `test_eval_harness.py` | `src/eval/harness.py`（judge / judge_numeric / grade_all / aggregate） | 214 |
| `test_gain_offset.py` | `src/gain_offset.py`（latency/accuracy offset） | 62 |
| `test_handoff.py` | `src/handoff.py`（plan_handoff） | 21 |
| `test_k_aware.py` | `scripts/k_aware.py`（build_result 等纯函数）＋ `src/eval/harness.py` | 212 |
| `test_lianlian_runner.py` | `src/lianlian/runner.py`（run_lianlian） | 74 |
| `test_llama_cpp.py` | `src/lianlian/llama_cpp.py`（extract_pairs / margin_mean） | 32 |
| `test_metrics.py` | `src/metrics.py`（accuracy / avg_wall / device_ratio） | 30 |
| `test_orchestrator.py` | `src/orchestrator.py`（Router.route_step） | 234 |
| `test_plane.py` | `src/plane/data.py` + `src/plane/management.py` | 46 |
| `test_routeability.py` | `src/routeability.py`（audit / should_deploy） | 21 |
| `test_signals.py` | `src/signals.py`（confidence_margin / neg_entropy / difficulty） | 34 |
| `test_slicer.py` | `src/slicer.py`（TaskSlicer / hash_embed） | 34 |
| `test_virtual_group.py` | `src/virtual_group.py`（membership_key / diff） | 90 |
| `test_wilson.py` | `src/wilson.py`（wilson_lb / SliceStats） | 29 |
| `test_w_verify.py` | `scripts/w_verify.py`（W1/W2 纯函数：w1 counterfactual、w2 cache decision、wall_delta 等） | 128 |

未直接吃单测的脚本（其纯逻辑已下沉到 `src` 并被上表覆盖，脚本本体只留真机编排）：

- `scripts/eval_canonical.py` → 判分/标定在 `src/eval/harness.py`（`test_eval_harness.py`、`test_answer_dispatch.py` 覆盖）；脚本内的 `extract_letter`/`grade_one` 为真机编排胶水，无独立单测。
- `scripts/logprobs_drift.py` → 量化在 `src/drift.py`（`test_drift.py` 覆盖）；脚本内的 `gather_samples`/`build_report` 为真机采样的编排。
- `scripts/lianlian.py` → 双机联调编排，逻辑委托 `src/lianlian/runner.py::run_lianlian`（`test_lianlian_runner.py` 覆盖）。
- `scripts/device_run_2026-12-19.py` → 真机执行脚本（W1/W2 + c 估计 + 漂移），无独立单测。

## 3. `scripts/` 六个脚本的用途

| 脚本 | 用途 | 行数 |
|---|---|---|
| `device_run_2026-12-19.py` | 2026-12-19 真机执行：读 `results/canonical_questions_seed.json`，直连真机采 margin，验证 W1 粘性 + W2 缓存命中，估 T-13 c、量化 T-14 漂移，结果写 `results/device_run_2026-12-19.json` | 128 |
| `eval_canonical.py` | T-13 完整评测：读 canonical 题集，每题直连 llama.cpp 拿答案+logprobs，按题 answer_type 分派判分（numeric/letter/expression），未判分显式计数，扫上云阈值并标定每切片 θ | 108 |
| `k_aware.py` | K-aware c 标定：读题集 → 单机采 margin → 配对同源基线估 c + bootstrap CI + 多数据集覆盖，输出 `results/k_aware_c.json`（不改 CloudGate 默认 c=0.1） | 183 |
| `lianlian.py` | T-11 双机联调：真实 2 台 mac（jiuwen/synco）跑 edge-router 端到端，产出 device_ratio + wall | 60 |
| `logprobs_drift.py` | T-14 漂移量化：在路由真实 32 K-means 切片上采 margin，算 within-slice spread + across-slice separation，据此判切片粒度（保持/增/减） | 225 |
| `w_verify.py` | W1/W2 验证：粘性反事实对照 + 前缀命中端到端 wall 时延差；`--mock` 假设备跑机制接线，真机模式测 wall 时延差 | 326 |

## 4. 依赖与运行

**依赖**（`requirements.txt`）：

- `pytest>=8.0` —— 单测框架。
- `paramiko>=3.0` —— 真机数据面（`src/lianlian/ssh_ollama.py`、`llama_cpp.py`）的 SSH 客户端；仅真机脚本需要。

**运行**（实测通过）：

```bash
python -m pytest -q        # 218 passed in ~12s（纯逻辑，干净 checkout 无需 nodes.json）
python -m src.demo         # 端到端合成 demo（合成数据，无需真机）
python scripts/w_verify.py --mock   # W1/W2 机制接线验证（假设备，可重跑，无需 nodes.json）
```

真机脚本（`scripts/{lianlian,k_aware,eval_canonical,logprobs_drift,w_verify}.py` 的真机模式）需要本地提供 `src/lianlian/nodes.json`（设备凭据，不入库）。凭据是**懒加载**：仅真正调设备时才读，`import` 与纯逻辑测试不触发（`src/lianlian/ssh_ollama.py:33-42`）。

## 5. 本地不入库的文件

以 `.gitignore` 为准（本仓库实际内容，共 4 条）：

```gitignore
__pycache__/
*.pyc
.pytest_cache/
src/lianlian/nodes.json
```

| 路径 | 说明 |
|---|---|
| `__pycache__/`、`*.pyc` | Python 字节码缓存（运行时生成） |
| `.pytest_cache/` | pytest 缓存 |
| `src/lianlian/nodes.json` | 真机设备凭据 `{"name": [ip, user, pwd], ...}`，由 `get_nodes()` 懒加载读取（`src/lianlian/ssh_ollama.py:26-42`），不入库 |

> 说明：任务描述里提到的 `tests_local/` 在本仓库的 `.gitignore` 与工作区中均**不存在**，故上表只列真实忽略项。`results/*.json`（题集 seed 与真机产物）是**已入库**文件，不在忽略清单内。

## 6. 代码规模统计

行数按 UTF-8 文件实测（`src` 去 `__pycache__`）：

| 分组 | 文件数 | 行数 |
|---|---|---|
| `src/` 全部（含 `plane/`、`eval/`、`lianlian/`） | 28 | 1965 |
| `tests/`（25 个 test_*.py） | 25 | 1959 |
| `scripts/`（6 个脚本） | 6 | 1030 |

`src/` 内逐文件行数：

| 文件 | 行数 | 文件 | 行数 |
|---|---|---|---|
| `eval/harness.py` | 547 | `slicer.py` | 63 |
| `drift.py` | 205 | `cloud_gate.py` | 62 |
| `orchestrator.py` | 133 | `demo.py` | 49 |
| `lianlian/llama_cpp.py` | 117 | `signals.py` | 48 |
| `lianlian/ssh_ollama.py` | 93 | `routeability.py` | 47 |
| `device_router.py` | 75 | `virtual_group.py` | 47 |
| `gain_offset.py` | 74 | `metrics.py` | 38 |
| `bench_loader.py` | 71 | `cache_registry.py` | 38 |
| `compare.py` | 37 | `async_adapter.py` | 35 |
| `consensus.py` | 35 | `wilson.py` | 35 |
| `handoff.py` | 33 | `plane/management.py` | 26 |
| `lianlian/runner.py` | 30 | `plane/data.py` | 23 |
| `plane/__init__.py` | 1 | `__init__.py`（根、eval、lianlian） | 1×3 |