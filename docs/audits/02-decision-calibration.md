# 架构一致性审计 2/4 · 决策信号、两层架构与自校准（§5 / §6 / §8）

> 范围：逐条对照《方案设计文档.md》§5（两层架构）、§6（决策信号）、§8（自校准），检查代码实现是否符合方案。
> 结论基于真实代码，逐条给判定：✅ 符合 / ⚠️ 部分符合 / ❌ 不符合 / 🚫 设计有代码无（未实现）。
> 约束：本文档为审计输出，不修改任何业务代码。审计时点基线 `5f9d190`，pytest **218 passed**。

---

## 1. §5 两层架构 —— `src/orchestrator.py::route_step` 逐条对照

方案 §5 的三步流程与 `route_step` 决策链完全对得上，层级顺序一致：

| 方案 §5 流程 | 代码落点 | 证据 | 判定 |
|---|---|---|---|
| 端端层：本机 Wilson 达标 且 难度低 → 本机 | `route_step` 第一步本机闸 | `orchestrator.py:93-96`：`wilson_lb(self_device.device_id, slice_id) >= bar and difficulty < diff_th → local` | ✅ |
| 端端层：群内有达标 → 卸载最优设备 | `route_step` 第二步卸载 + `pick_device` 三步（粗筛→Wilson 精判→距离排序） | `orchestrator.py:115-123`、`device_router.py:52-75` | ✅ |
| 端云层：置信度 < θ(slice) → 云；否则本机兜底 | `route_step` 第三步端云 + `CloudGate.decide` | `orchestrator.py:131-133`、`cloud_gate.py:56-58` | ✅ |
| 中心化临时协调者：请求入口设备当次协调，无持久 master、无 gossip | 模块 docstring 明示 | `orchestrator.py:3-8` | ✅ |

**「方案有而代码没实现」的 §5 缺口：无。** §5 的两层层级在代码里完整落地。唯一输入侧断层在 §6（`difficulty`/`confidence` 作为外部 float 传入，其提取算子 `signals.py` 未接线，见 §2 第 3 行），不属 §5 流程本身缺失。

**「代码有而方案没写」的增强（方案 §5 未写、代码已实现）：**

| 增强 | 落点 | 证据 |
|---|---|---|
| W1 决策粘性 `last_target`（连续 offload 步骤粘住上次目标，免重 prefill） | `Router._last_target` + `pick_device(last_target=...)` | `orchestrator.py:54`、`device_router.py:58-62` |
| W1 成员指纹 + 上下线 diff 检测（目标下线 → 零停机重选） | `_last_key` + `membership_key`/`diff` | `orchestrator.py:55,101-106`、`virtual_group.py:28-47` |
| 粘性重置 `_reset_sticky`（local/cloud 后清空，粘性只在连续 offload 内生效） | `orchestrator.py:61-69`，调用于 `95`、`130` |
| W2 前缀缓存 `cache_hit` / `prefix`（命中优先，省 prefill） | `_cache_hit` + `prefix_hash` + `pick_device(cache_hit=...)` | `orchestrator.py:57-59,108-114`、`cache_registry.py:17-38`、`device_router.py:71-74` |
| 降本三档交接 `plan_handoff`（cache / kv_transfer / text_recompute） | `orchestrator.py:122` | `handoff.py:21-33` |

> 说明：粘性 + 前缀命中 + 降本三档属方案 §7（降本三档）与 W1/W2 补丁，方案 §5 流程文字未展开，但代码已把二者接入 `route_step` 卸载路径，且缺省入参时向后兼容（`cache_registry=None → cache_hit=None` 退化，`last_target=None` 退化为单台 pick）。

---

## 2. §6 决策信号表 —— 逐行对照

| # | 信号（方案 §6） | 用途 | 代码是否实现 | 谁消费它 | 是否接进 route_step 链路 | 判定 |
|---|---|---|---|---|---|---|
| 1 | 能力自评 8 维档位 | 粗筛（装得下/算得动） | ✅ `DeviceInfo.capability`（8 维向量）+ `pick_device.fits` | `pick_device` 粗筛，由 `route_step` 卸载路径调用 | ✅ 接进链路 | ✅ 符合 |
| 2 | Wilson 下界 | 精判（做得对） | ⚠️ 函数实现有，但注入容器与协议签名对不上 | `route_step` 本机闸 + `pick_device` 精判，经 `_Stats` 协议调用 | ⚠️ 接口接进链路，生产数据容器缺失 | ⚠️ 部分符合 |
| 3 | 置信度 margin / neg-entropy / 难度 | 端云升级信号 | ⚠️ `signals.py` 函数实现有，但生产零调用 | 无生产消费者（仅 `tests/test_signals.py`） | ❌ 未接线（`confidence`/`difficulty` 作为外部 float 传入，提取算子未接线） | ❌ 不符合 |
| 4 | ABC 一致性投票 | 端端共识门 | ✅ `consensus.py` 实现有 | 无生产消费者（单步编排不含 fan-out） | ❌ 未接线（文档化取舍） | ❌ 未接线 |
| 5 | 相似度（语义嵌入） | 仅粗排序（OOD 不可靠） | 🚫 无语义嵌入；仅 `hash_embed`（字符 n-gram 哈希）用于切片 | 无（`pick_device` 排序用能力向量距离，非语义相似度） | 🚫 未实现 | 🚫 设计有代码无 |
| 6 | 隐藏态（本机 SLM 深层末 token） | 可选增强 | 🚫 未实现（T-12 归档） | 无 | 🚫 未实现 | 🚫 设计有代码无 |

### 2.1 逐行证据

**第 1 行 · 能力自评 8 维档位 ✅**
- 实现：`DeviceInfo.capability: List[float]`（`plane/management.py:18`，注释明确「8 维能力向量：规模/量化/吞吐/内存/电量/负载/胜任度/RTT」）。
- 消费：`pick_device.fits`（`device_router.py:52-53`）：`all(c >= n for c, n in zip(d.capability, need))`，逐维「能力 ≥ 需求」才算装得下。
- 链路：`route_step` 卸载路径 → `pick_device`（`orchestrator.py:115`）→ 粗筛 `fits`（`device_router.py:65`）。✅ 真接进链路。

**第 2 行 · Wilson 下界 ⚠️ 部分符合（关键发现：协议签名对不上、无 glue/adapter、无「每设备×每切片」容器）**
- 实现：`wilson_lb(successes, trials, z=1.96)`（`wilson.py:11-19`）；`SliceStats.record`/`wilson_lb`（`wilson.py:22-35`）。
- 消费：`route_step` 本机闸 `self._stats.wilson_lb(self_device.device_id, slice_id)`（`orchestrator.py:93`）；`pick_device` 精判 `wilson_lb(device_id, slice_id)`（`device_router.py:61,66`）。二者都经 `Router._Stats` 协议（`orchestrator.py:26-27`）调用。
- **签名对不上**：`_Stats.wilson_lb(device_id: str, slice_id: int)`（`orchestrator.py:27`）vs `SliceStats.wilson_lb(slice_id: int, z: float = 1.96)`（`wilson.py:33`）。位置参数直接错位（把 `device_id` 当 `slice_id`、把 `slice_id` 当 `z`），二者互不兼容。
- **无 glue/adapter**：全仓没有任何模块 import `SliceStats` 去适配 `_Stats`；唯一「接线」是 `demo.py:30-32` 手写的合成 `_Stats`（`{device_id: 标量}` 查表、忽略 `slice_id`）。真机/评测路径 `run_bench`/`run_lianlian` 均只收外部传入的 `_Stats`，没有真实「每设备×每切片」的 Wilson 统计容器落地。
- **维度缺失**：方案 §2/§8 要求「每台设备只用自己的历史实测」，即需要「设备 × 切片」二维统计；`SliceStats` 只有「切片」一维（`_success/_trials` 按 `slice_id` 键，`wilson.py:26-27`），装不下「群内每台候选设备各自的下界」，无法直接充当 `_Stats`。
- 结论：函数与「闸门消费点」接进了 `route_step` 链路，但生产数据容器与协议签名不匹配、无适配层，属于「接口接了、实现没真正打通」。建议（不改代码）：补一个 `DeviceSliceStats`（`record(device_id, slice_id, correct)` + `wilson_lb(device_id, slice_id)`）或一个 `SliceStats`→`_Stats` 的 adapter。

**第 3 行 · 置信度 margin / neg-entropy / 难度 ❌（`signals.py` 未接线）**
- 实现：`confidence_margin`（`signals.py:16-24`）、`neg_entropy`（`signals.py:27-32`）、`normalized_entropy`（`signals.py:35-41`）、`difficulty`（`signals.py:44-48`），全是纯函数。
- 消费：**无生产消费者**。全仓 grep 仅 `tests/test_signals.py` import；`src/` 内没有任何模块调用 `signals.py`。
- `route_step` 的 `confidence`/`difficulty` 是外部传入的 `float`（`orchestrator.py:72-73`），来源是调用方硬编码（`demo.py:35-39`）或真机代理（`lianlian/runner.py:22` 从 `Step` 元组取数），不是 `signals.py` 算出来的。
- 真机 margin 另有一套实现：`llama_cpp.margin_mean`（`llama_cpp.py:43-51`，跨 token 平均 top1−top2），与 `signals.confidence_margin`（单分布 top1−top2）口径不同、互不引用。
- `neg_entropy` 尤其彻底闲置：路由接口里根本没有消费它的位置。
- 结论：信号提取算子实现有、但没接进 `route_step` 链路；`difficulty`/`confidence` 在链路里是「未定义来源的外部输入」。建议（不改代码）：由数据面在产出 `TaskResult.confidence` 时用 `signals.py` 计算，`difficulty` 由 `signals.difficulty` 计算后传入 `route_step`。

**第 4 行 · ABC 一致性投票 ❌（未接线，文档化取舍）**
- 实现：`consensus(answers, threshold=0.67)`（`consensus.py:22-35`），归一化答案投票、最大簇占比 ≥ 阈值才采纳。
- 消费：无生产消费者。`route_step` 是单步决策，不做 fan-out；`orchestrator.py:8` 明示「fan-out 共识（ABC）由调用方按需触发；本编排只做单步决策」。
- 结论：实现有、未接进 `route_step` 链路。这属方案 §5「单步决策」口径下的既定取舍，而非缺陷；但若按「是否真的接进 route_step」的审计标准，判定为 ❌ 未接线。

**第 5 行 · 相似度（语义嵌入）🚫（未实现）**
- 方案 §6 说「相似度（语义嵌入）| 仅粗排序 | 查询嵌入」。
- 代码里唯一的「嵌入」是 `slicer.hash_embed`（`slicer.py:12-25`，字符 3-gram 特征哈希，确定性伪语义向量），它只服务切片分桶（`TaskSlicer`），不参与设备粗排序。
- 设备粗排序用的是能力向量欧氏距离 `_dist(d.capability, need)`（`device_router.py:74-75`），与语义相似度无关。
- 结论：无语义嵌入、无相似度粗排序信号。判定 🚫 设计有代码无（未实现）。

**第 6 行 · 隐藏态 🚫（未实现，T-12 归档）**
- 方案 §12 记「T-12 后端不暴露 hidden-states」blocked/归档；代码无 hidden-state 相关实现。
- 结论：🚫 设计有代码无（未实现，T-12 已归档）。

---

## 3. §8 自校准 —— 逐条对照

### 3.1 Wilson 公式核对 ✅ 符合
方案 §8 公式：`(p̂+z²/2n − z√(p̂(1−p̂)/n + z²/4n²)) / (1+z²/n)`，z=1.96。

代码 `wilson.py:11-19`：
```python
p = successes / trials
denom = 1 + z*z/trials                          # 1 + z²/n
center = p + z*z/(2*trials)                     # p̂ + z²/2n
margin = z*sqrt(p*(1-p)/trials + z*z/(4*trials*trials))  # z√(p̂(1-p̂)/n + z²/4n²)
return max(0.0, (center - margin)/denom)
```
逐项一致；`z` 缺省 1.96；`trials=0 → 0.0`（样本少自动保守，冷启动不过度自信）。唯一超出方案公式的是 `max(0.0, …)` 下界保护（Wilson 下界本就非负，属无害守卫）。判定 ✅ 符合。

### 3.2 置信度阈值 ACI 在线更新（CloudGate / ACIThreshold）✅ 符合
- **误升级收紧 / 未误升级放松**：`ACIThreshold.update`（`cloud_gate.py:31-38`）：`is_misroute → threshold += η·(1−α)`（收紧，少升级）；`else → threshold -= η·α`（放松），并 clamp 到 [0,1]。与方案「误升级→收紧，未误升级→放松」一致。
- **θ(slice) = base(slice)**：`CloudGate.threshold`（`cloud_gate.py:52-54`）返回 `base(slice)`，`decide`（`cloud_gate.py:56-58`）只比较单机置信度与阈值。
- **无 c·logK**：`decide` 签名 `(confidence, slice_id)` 不收 K；模块注释（`cloud_gate.py:7-16`）明确「单机置信度判断，K 只用于 pick_device 粗筛/排序，不参与置信度 max；ADAPT 的 c·logK 仅适用未来的 max-of-K 路径，当前未实现」。与方案 §8「单机路径 θ(slice)=base(slice)；c·logK 当前未实现」一致。
- 判定 ✅ 符合。

### 3.3 时延 EMA ❌ 不符合（设计有代码无，未实现）
- 方案 §8 写「时延：EMA」，方案 §2「本地统计自校准：Wilson 下界、置信度阈值、时延」。
- 代码里**没有 EMA 时延估计器**：全仓 grep `ema`/`EMA`/`moving` 无 `src/` 实现；只有评估侧 `gain_offset.latency_offset`（`gain_offset.py:24-38`，相对基线均值归一化的时延差，属评估指标，不是自校准 EMA）。
- 真机时延只在 `lianlian` 采 wall 值（`lianlian/runner.py:28`、`llama_cpp.py:106` 的 `dt`），无 EMA 平滑、无按切片分桶的 EMA 时延估计；`async_adapter.py:5` 亦注明 `seconds` 为占位。
- 结论：时延 EMA 自校准未实现。判定 ❌ 不符合（设计有代码无）。

### 3.4 任务切片 K-means 在线分桶（免训练）✅ 符合
- 方案 §8：查询嵌入 K-means 在线分桶（免训练）。
- 代码：`hash_embed`（`slicer.py:12-25`，字符 3-gram 特征哈希，确定性、免训练、无外部依赖）+ `TaskSlicer`（`slicer.py:32-63`）：`assign` 最近质心归簇（`49-55`）、`update` 在线移动质心（`57-63`）、`_init_centroids` 惰性初始化（`40-47`）。
- 免训练 ✓（零训练、零外部依赖、纯 Python）、在线分桶 ✓（质心随查询在线漂移）、确定性 ✓。
- 注：「K-means」是宽泛命名——实现是单遍在线质心漂移 + 惰性初始化（首个查询为基 + 确定性扰动），不是 batch Lloyd's 迭代 K-means。这符合「免训练、在线桶」语义，但与经典 K-means 有别。
- 判定 ✅ 符合（免训练在线分桶；实现为退化版在线 K-means）。

---

## 4. 汇总结论表

| § | 审计项 | 判定 | 一句话结论 |
|---|---|---|---|
| §5 | 本机 Wilson 达标且难度低 → 本机 | ✅ | `orchestrator.py:93-96` 完整落地 |
| §5 | 群内有达标 → 卸载最优设备 | ✅ | `pick_device` 三步 + 降本三档落地 |
| §5 | 置信度 < θ(slice) → 云，否则本机兜底 | ✅ | `orchestrator.py:131-133` + `CloudGate.decide` |
| §5 | 代码有而方案没写 | ⚠️ 增强 | W1 粘性、W2 前缀命中、成员 diff、降本三档 |
| §6-1 | 能力自评 8 维档位 | ✅ | `DeviceInfo.capability` + `pick_device.fits`，接进链路 |
| §6-2 | Wilson 下界 | ⚠️ | 函数/闸门有，但 `_Stats` 与 `SliceStats` 签名对不上、无 adapter、无「设备×切片」容器 |
| §6-3 | 置信度 margin / neg-entropy / 难度 | ❌ | `signals.py` 实现有但生产零调用，未接线 |
| §6-4 | ABC 一致性投票 | ❌ | 实现有，单步编排不含 fan-out，未接线（文档化取舍） |
| §6-5 | 相似度（语义嵌入） | 🚫 | 无语义嵌入，`hash_embed` 只用于切片，排序用能力距离 |
| §6-6 | 隐藏态 | 🚫 | 未实现（T-12 归档） |
| §8-1 | Wilson 公式 | ✅ | 公式逐项一致，z=1.96，样本少保守 |
| §8-2 | ACI 阈值在线更新 | ✅ | 误升级收紧/未误升级放松，θ=base(slice)，无 c·logK |
| §8-3 | 时延 EMA | ❌ | 未实现，真机只采 wall，无 EMA 平滑 |
| §8-4 | 任务切片 K-means 在线分桶 | ✅ | `hash_embed` + 在线质心，免训练 |

**总体**：§5 两层层级与 §8 的 Wilson/ACI/切片三项**完整符合方案**；主要缺口集中在 **§6 决策信号的接线**——`signals.py`（置信度/难度/neg-entropy）、`consensus.py`（ABC）、相似度、隐藏态四者要么实现后未接线、要么完全未实现，且 Wilson 的「每设备×每切片」统计容器与协议签名对不上、无 glue。§8 的「时延 EMA」未实现。

---

## 5. 自审（写入 PR）

- 只新增 `docs/audits/02-decision-calibration.md` 一个文件，未改任何业务代码；`pytest` 仍 **218 passed**（`5f9d190` 基线）。
- 所有「文件:行」引用均直接出自当前代码，未预设「一定符合」；`signals.py`/`consensus.py` 的「零生产消费者」结论经全仓 grep 交叉确认，Wilson 签名错位经 `orchestrator.py:26-27` 与 `wilson.py:33` 逐字比对确认。
- 发现不符合处只给建议（补 `DeviceSliceStats`/adapter、把 `signals.py` 接入数据面、明确时延 EMA 是否补做），不擅自动代码，留待后续工单决策。
- 边界说明：`hash_embed` 是字符 n-gram 特征哈希的「伪语义」向量，非训练语义嵌入；§6 第 5 行「相似度（语义嵌入）」按「语义嵌入」字面判定为未实现，`hash_embed` 仅计作切片特征，不计作该信号的实现。
