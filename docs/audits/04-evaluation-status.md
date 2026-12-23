# 架构一致性审计 4/4 · 评估方法与实现状态（§10 / §12 / §1）

> 审计对象：《方案设计文档.md》§10（评估方法）、§12（实现状态）、§1（场景与目标）。
> 审计方式：逐条对照真实代码，给判定 + 证据（文件:行）+ 说明/建议。
> 本次审计**只新增本文件，不改任何业务代码**；结论基于仓库真实代码与实测测试结果。
> 判定符号：✅ 符合 · ⚠️ 部分符合 · ❌ 不符合（文档落后于代码）· 🚫 设计有、代码无（未实现）。
>
> 审计基准：`main` @ `5f9d190`（`git rev-parse HEAD == origin/main`），`pytest` 实测 **218 passed**。

---

## 一、§10 评估方法 —— 逐条对照

### §10-1 三方对比（新算法 vs 理想 oracle vs PAIR）

- **判定**：⚠️ 部分符合（对比表骨架有，oracle / PAIR 无可运行策略，真实三方数据未跑）
- **证据**：
  - 对比表骨架：`src/compare.py:34-37` `build_scorecard(new_acc, oracle_acc, paire_acc, baselines)`，产出键 `{"新算法", "oracle", "PAIR", **baselines}`。
  - gap 判据：`src/compare.py:13-15` `gap_to_oracle`。
  - oracle 唯一落点：`src/routeability.py:32-33` 的 `oracle_acc`（每 query 任一模型对）—— 但这是 **T-08 routeability 门禁的「模型级 any-correct」oracle**（算 headroom/β），**不是** §10 所指「设备路由的**理想 oracle 路由策略**」（每步选最优设备）。
- **说明/建议**：
  - `build_scorecard` 只把 oracle / PAIR / baselines 的**正确率数字当作入参**收下，仓库里**没有**实现「理想 oracle 策略」或「PAIR 策略」来算出这些数字；PAIR 的 `device_log` 预期来自外部 Async-RBench 的 `h-*.json`，而非运行 PAIR 代码（`src/bench_loader.py:1-8` 注释）。
  - 结论：三方对比的「列」在（scorecard 三键 + gap_to_oracle），但「行」的实际数值还停在 demo 占位（`src/demo.py:42` 写死 0.75/0.92/0.70）。
  - 建议：补一个「oracle 路由策略」（P1/P2 上取「任何一台候选设备能答对」作 oracle 上界），与 `compare.build_scorecard` 挂接，才能把「尽量接近 oracle」跑成可计算的评估。顺带修正 `compare.py:34` 参数名拼写 `paire_acc` → `pair_acc`。

### §10-2 drop-in 替换（async_adapter 产出同格式 device_log）

- **判定**：✅ 符合（格式同构；`seconds` 为显式占位，非缺陷）
- **证据**：
  - `src/async_adapter.py:27-35` `run_bench`：每个 step 走 `Router.route_step`，产出 `DeviceLogRow(role, turn, node, seconds)`。
  - 字段与 `src/bench_loader.py:20-25` `DeviceLogRow`（role/turn/node/seconds）逐字段同构，即与 PAIR `device_log` 一致；`node = d.target`（本机/卸载目标/"cloud"）。
- **说明**：`seconds` 由调用方传入、默认 `1.0` 占位（`async_adapter.py:34`，docstring 明确「真机时替换为实测端到端时延」）。同格式目标达成，时延是显式占位而非缺失。单测覆盖 local/offload/cloud 三态（`tests/test_async_adapter.py:24-47`）。

### §10-3 两步走 P1/P2（150 题）→ H（20 case 多轮）

- **判定**：⚠️ 部分符合（数据加载纯函数有，真实数据与两步走编排 harness 缺）
- **证据**：
  - 数据加载器：`src/bench_loader.py:47-58` `load_h`（`ABCD/h-{A,B,C,D}-results.json`）、`:60-71` `load_p1p2`（`p1p2-{group}-v3.jsonl`），缺失/空字段容错（`:51,62` 返回 `[]`）。
  - 指标：`src/metrics.py:13-17` `accuracy`、`:20-25` `avg_wall`、`:28-38` `device_ratio`。
  - **数据缺失（🚫）**：`results/` 只有 `canonical_questions_seed.json`（30 题种子）、`device_run_2026-12-19.json`、`lianlian_result.json`；仓库内**没有任何 `h-*.json` 或 `p1p2-*.jsonl`**（已 `Get-ChildItem -Recurse -Include 'h-*.json','p1p2-*.jsonl'` 确认无结果）。
  - **两步走编排缺失（🚫）**：`scripts/eval_canonical.py` 是 **T-13 阈值标定**（直连设备扫 θ、按 answer_type 判分、`calibrate_threshold`），**不是** §10 的「P1/P2 三方 → H 两方」评估脚本；全仓库无脚本调用 `AsyncRBenchLoader.load_h / load_p1p2` 跑真实三方对比（grep 仅命中 `bench_loader.py` 与 `tests/test_bench_loader.py`）。
- **说明/建议**：`src/demo.py` 用合成数据把「loader→adapter→metrics→compare」串了一遍（`:40-44`），但正确率数字是占位。真实「两步走」评估需外部 Async-RBench 数据到位后，补一个调用 `load_p1p2 / load_h` 的编排脚本（现行 `scripts/eval_canonical.py` 只覆盖 T-13 标定，不覆盖 §10 的三方/两方对比）。

### §10-4 判据「新算法优于 PAIR、尽量接近 oracle」→ gap_to_oracle

- **判定**：✅ 符合
- **证据**：`src/compare.py:13-15` `gap_to_oracle(new_acc, oracle_acc) = oracle_acc − new_acc`（= 可改进空间），单测 `tests/test_compare.py:5-6`。「优于 PAIR」由 `mcnemar_significant(new, paire)` 的配对显著性 + scorecard 的 `PAIR` 键承载。

### §10-5 显著性：配对 McNemar（是否连续性校正）

- **判定**：✅ 符合（含 Yates 连续性校正）
- **证据**：`src/compare.py:18-31` `mcnemar_significant`：
  - 只统计 discordant 对（`b`=新对基线错、`c`=新错基线对，`:22-26`）；`b + c == 0` 返回 False（`:27-28`）。
  - **连续性校正**：`chi2 = (abs(b - c) - 1) ** 2 / (b + c)`（`:29`，即 Yates 校正）。
  - 临界值 `3.841 / 6.635`（χ²(1)，`:30`），且要求 `b > c` 才判「新显著更优」（`:31`）。
  - 单测：`tests/test_compare.py:9-23` 三个用例（新赢更多 / 平衡 / 无 discordant）。

### §10-6 强 baseline（本地全量 / 全升级 / 全最强设备 / Random / 固定置信度阈值）

- **判定**：❌ 不符合（无 baseline 策略实现，仅 2 个硬编码占位数字）
- **证据**：
  - 唯一出现处是**写死的占位数字**：`src/demo.py:42` 与 `tests/test_compare.py:27` 的 `{"本地全量": 0.5, "全升级": 0.9}`。
  - 全仓库（`*.py` grep 覆盖）**没有**「全最强设备」「Random」「固定置信度阈值」这三个 baseline 的任何实现；「本地全量」「全升级」也只有上述两处硬编码数字，**不是**作为路由策略/harness 计算出来的。
- **说明/建议**：`build_scorecard` 的 `baselines: Dict[str, float]` 参数已留好接收口，但 5 种强 baseline 尚无一个真实策略实现。建议在评估 harness 里补：`locals_all`（每步都本机）、`escalate_all`（每步都上云）、`strongest_device`（每步都最强设备）、`random`（随机选设备）、`fixed_confidence_theta`（固定置信度阈值策略）——各自输出 device_log 后经 `metrics.accuracy/device_ratio` 算成正确率，再喂进 scorecard 与 McNemar。

---

## 二、§12 实现状态 —— 逐项核对

文档口径（`方案设计文档.md:89`）：

> 15/19 工单完成（16 模块，176 测试全绿；T-01~T-10、T-16~T-19 已推 github，T-11 本地提交待合入）；4 张 blocked（T-12~T-15：…）。

### §12 文档口径 → 代码现状 → 差异 表

| §12 文档口径 | 代码/仓库现状 | 差异 |
|---|---|---|
| 176 测试全绿 | 实测 `pytest` **218 passed**（本次实跑 14.54s） | ❌ 落后：176 → 218（README `:8,33,47`、`开发工单.md:97` 均已 218，仅 §12 未同步） |
| 16 模块 | `src/` 顶层 18 个 `.py`（不含 `__init__.py`）+ 子包 6 个 = **24 个**；README 模块表 17 行 | ❌ 落后：16 → 24（详见下文模块清单） |
| 4 张 blocked（T-12~T-15） | T-12 **归档**、T-13 **归档**、T-14 **重做**（32 切片 within/across 已落地）、T-15 **降级**（真机验证清单）；W1/W2 已合入 | ❌ 落后：「4 blocked」→「2 归档 + 2 降级」（`开发工单.md:95-99`、README `:48-49`） |
| 15/19 工单完成 | 仍是 15 张完成（T-01~T-11、T-16~T-19），W1（`virtual_group.py`）/W2（`cache_registry.py`）已合入 | ✅ 完成数一致；但 blocker 口径已从「4 blocked」变为「归档/降级」 |
| T-01~T-10、T-16~T-19 已推 github | 已推（`git log` 可见对应 commit） | ✅ 一致 |
| T-11 本地提交待合入 | 已合入：`src/lianlian/{runner,llama_cpp,ssh_ollama}.py`、`scripts/lianlian.py`、`results/lianlian_result.json` 均 tracked + 在 main | ❌ 落后：T-11 已合入（双机联调产物 `results/lianlian_result.json` 记录 2026-12-14 实测 device_ratio/wall） |

### 实测测试数与模块清单

- **测试**：`python -m pytest -q` → `218 passed in 14.54s`（本次审计实跑复核，与 README/工单的 218 一致）。
- **顶层模块（18 个）**：`async_adapter.py`、`bench_loader.py`、`cache_registry.py`、`cloud_gate.py`、`compare.py`、`consensus.py`、`demo.py`、`device_router.py`、`drift.py`、`gain_offset.py`、`handoff.py`、`metrics.py`、`orchestrator.py`、`routeability.py`、`signals.py`、`slicer.py`、`virtual_group.py`、`wilson.py`。
- **子包模块（6 个）**：`eval/harness.py`、`lianlian/llama_cpp.py`、`lianlian/runner.py`、`lianlian/ssh_ollama.py`、`plane/data.py`、`plane/management.py`。
- **README 模块表（17 行，`README.md:12-28`）未列全**：缺 `cache_registry.py`、`drift.py`、`virtual_group.py` 三个顶层模块，以及 `eval/harness.py` 与 `lianlian/{llama_cpp,runner,ssh_ollama}.py`（README 仅以一句话提示 lianlian 脚本，未列为模块）。
- **结论**：§12「16 模块」无明确清单且已落后；README 的「17 行模块表」也缺 7 个已存在模块。建议 §12 与 README 同步为「18 顶层 + 6 子包模块」并列出完整清单（尤其补 `virtual_group.py`/`cache_registry.py`/`drift.py`）。

---

## 三、§1 场景与目标 —— 单设备 / 多设备路径落点

文档口径（`方案设计文档.md:8-9`）：多设备优先就近算（端端层）、搞不定上云（端云层兜底）；单设备直接端云。

- **判定**：✅ 符合（语义落点齐全；「单设备直接端云」＝跳过端端 offload、直接进端云层 local/cloud 二选一）
- **证据**：单步决策链 `src/orchestrator.py::route_step`（`:71-133`）：
  1. **本机**：本机 Wilson 达标 + 难度低 → `local`（`:93-96`）。
  2. **端端卸载（多设备路径落点）**：群内有达标 → `pick_device(need, candidates, …)`（`:101-123`，能力粗筛→Wilson 精判→距离排序，见 `src/device_router.py:52-75`）。
  3. **端云（单设备/兜底落点）**：`candidates` 为空（或群内无达标）时 `pick_device` 返回 `None`（`device_router.py:65-68`），直接进入 `cloud_gate.decide(confidence, slice_id)` → `cloud` 或本机兜底 `local`（`:130-133`）。
- **单设备路径测试证据**：`tests/test_async_adapter.py:43-47` `test_run_bench_cloud_when_low_confidence` 以 `candidates=[]` 验证单设备 → `cloud`；`test_run_bench_all_local_when_self_ok` / `test_run_bench_offloads_when_self_bad` 分别覆盖本机 / 多设备卸载。
- **口径澄清（非缺陷）**：§1「单设备：直接端云」在代码里是「跳过端端 offload、直接进入端云层判断」，而端云层本身仍可能返回 `local` 本机兜底（`cloud_gate.decide` 置信度 ≥ θ 时 `local`），并非字面「必然上云」。建议 §1 措辞改为「单设备：直接端云层（local/cloud 二选一，无端端 offload）」以免误读。

---

## 四、汇总结论表

| # | 检查项 | 判定 | 证据（文件:行） |
|---|---|---|---|
| §10-1 | 三方对比（新 vs oracle vs PAIR） | ⚠️ 部分符合 | `src/compare.py:34-37`（骨架），oracle/PAIR 策略 + 真实数据缺 |
| §10-2 | drop-in 同格式 device_log | ✅ 符合 | `src/async_adapter.py:27-35`（`seconds` 占位） |
| §10-3 | P1/P2(150)→H(20) 两步走 harness/数据 | ⚠️ 部分符合 | `src/bench_loader.py:47-71`（loader 有）；数据 + 编排脚本缺（🚫） |
| §10-4 | gap_to_oracle 判据 | ✅ 符合 | `src/compare.py:13-15` |
| §10-5 | 配对 McNemar（连续性校正） | ✅ 符合 | `src/compare.py:18-31`（含 Yates 校正 `:29`） |
| §10-6 | 强 baseline（5 种） | ❌ 不符合 | 仅 `src/demo.py:42`/`tests/test_compare.py:27` 硬编码 2 个；缺 全最强/Random/固定阈值 |
| §12-1 | 测试数 176→218 | ❌ 文档落后 | 实测 218 passed |
| §12-2 | 4 blocked→2 归档+2 降级 | ❌ 文档落后 | `开发工单.md:95-99`、README `:48-49` |
| §12-3 | 模块数 16→24 | ❌ 文档落后 | `src/` 18 顶层 + 6 子包；README 表 17 行缺 7 个 |
| §12-4 | T-11「本地待合入」→已合入 | ❌ 文档落后 | `results/lianlian_result.json` tracked + pushed |
| §1-1 | 单设备/多设备路径落点 | ✅ 符合 | `src/orchestrator.py:71-133`（空候选→端云，`device_router.py:65-68`） |

### 总评

- **§10 评估方法的「纯函数骨架」基本落地**：`gap_to_oracle`、配对 McNemar（含 Yates 连续性校正）、drop-in 同格式 `device_log`、`AsyncRBenchLoader`（h/p1p2）均是真实现并有单测。
- **§10 评估的「可跑通端到端」尚未落地**：三方对比的真实 oracle / PAIR 策略、5 种强 baseline（现仅 2 个硬编码占位数字）、以及 P1/P2(150 题)/H(20 case) 数据集与两步走编排脚本均缺失——评估当前停留在「可测纯函数 + 合成 demo」，未在真实 Async-RBench 数据上跑过三方/两方对比与显著性。
- **§12 文档口径整体落后于代码**：176→218 测试、16→24 模块、4 blocked→2 归档 + 2 降级、T-11 已合入，四处均需同步；README 的模块表也漏列 7 个已存在模块（`virtual_group.py`/`cache_registry.py`/`drift.py` 等）。
- **§1 单/多设备路径在 `route_step` 有明确落点且被单测覆盖**，仅「单设备直接端云」措辞建议微调为「直接进端云层（local/cloud 二选一）」以避免「必然上云」的误读。

### 建议（仅记录，不改代码）

1. 补「理想 oracle 路由策略」与 5 种强 baseline 策略，接 `compare.build_scorecard`，使 §10 三方对比 + 强 baseline 可计算。
2. Async-RBench 真实数据到位后，补「P1/P2 三方 → H 两方」编排脚本（复用 `bench_loader/metrics/compare`），替代 `scripts/eval_canonical.py` 仅覆盖 T-13 的现状。
3. 同步《方案设计文档.md》§12 与 README 模块表：218 测试、18 顶层 + 6 子包模块、2 归档 + 2 降级、T-11 已合入；补列 `virtual_group.py`/`cache_registry.py`/`drift.py`/`eval/harness.py`/`lianlian/*`。
4. 微调 §1「单设备：直接端云」措辞，明确单设备仍走端云层 local/cloud 判断。