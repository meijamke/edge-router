# 统一分层模型路由（端端 + 端云）

面向数亿用户、每户 1~10 台个人设备的 LLM 模型路由。**零训练模型 + 本地统计自校准**。

多设备：优先在个人设备小集群内就近算（端端层），搞不定再上云（端云层兜底）；单设备：直接端云。
设备发现/连接 = 设备管理面（接口）；设备协商/交互 = 设备数据面（接口）；路由层只查询、只决策，不实现协议。

## 已实现（15 张工单 + 端到端 demo，251 测试）

| 模块 | 作用 |
|---|---|
| `src/plane/management.py` | 设备管理面接口（`DeviceInfo` + `DeviceAccess.query()`） |
| `src/plane/data.py` | 设备数据面接口（`TaskResult` + `DeviceDataPlane.send()`） |
| `src/signals.py` | 免训练信号（confidence_margin / neg_entropy / difficulty） |
| `src/slicer.py` | 免训练任务切片（查询 K-means 在线分桶） |
| `src/wilson.py` | Wilson 下界自校准（样本少自动保守） |
| `src/cloud_gate.py` | 端云决策（θ(slice)=base(slice) + ACI 在线校准；单机路径无 K 修正） |
| `src/device_router.py` | 端端决策（能力粗筛 + Wilson 精判 + 距离排序） |
| `src/virtual_group.py` | 虚拟组视图：候选集合快照 + 成员指纹 `membership_key` / `diff` 检测设备上下线（W1） |
| `src/cache_registry.py` | 请求级前缀缓存注册表：`cache_hit` 查询命中 + `prefix_hash` 确定性哈希（含租户盐）（W2） |
| `src/consensus.py` | ABC 一致性投票 |
| `src/routeability.py` | routeability 门禁 + 部署承诺边际 |
| `src/handoff.py` | 降本三档（前缀缓存 / 同家族 KV / 文本重算） |
| `src/orchestrator.py` | 端到端编排（`route_step` 主循环） |
| `src/bench_loader.py` | Async-RBench 数据加载 |
| `src/metrics.py` | 评估指标（正确率 / wall / 设备占比） |
| `src/async_adapter.py` | 路由器作为 PAIR drop-in 替换接入 |
| `src/compare.py` | 对比表 + 显著性（配对 McNemar） |
| `src/gain_offset.py` | 协作增益 offset（评估指标：相对基线归一化时延/准确率净收益） |
| `src/drift.py` | T-14 域漂移量化：32 切片 within/across 口径 + 粒度建议（纯函数，不参与路由决策） |
| `src/eval/harness.py` | 真值评测 harness：判分 / 聚合 / 阈值标定（为真机评估铺路） |
| `src/eval/strategies.py` | FO-3 评估策略：理想 oracle + 5 种强 baseline（合成步真值上现算） |
| `src/latency.py` | FO-2 时延 EMA 自校准（per 设备×切片，纯观测不进路由决策） |
| `src/demo.py` | 端到端合成 demo（无真机验证全链） |
| `src/lianlian/llama_cpp.py` | 直连 ollama 内部 llama.cpp 拿 token 级 logprobs（T-14 基础设施） |
| `src/lianlian/runner.py` | 真机联调运行器：route_step + 真实 send 产出 device_log（T-11） |
| `src/lianlian/ssh_ollama.py` | SSH + curl 真机数据面（凭据懒加载，不入库） |

## 运行

```bash
python -m pytest -q        # 单测（251 项，纯逻辑；干净 checkout 无需 nodes.json）
python -m src.demo         # 端到端合成 demo（合成数据，无需真机）
python -m pytest -q -m slow   # p99 时延回归基准（@pytest.mark.slow，默认跳过）
```

真机联调/标定脚本（`scripts/lianlian.py`、`scripts/k_aware.py`、`scripts/eval_canonical.py`、`scripts/w_verify.py`）需要本地提供 `src/lianlian/nodes.json`（设备凭据，不入库，见 `.gitignore`）；设备凭据在真正调用设备时才读取（懒加载），纯逻辑测试不依赖它。`scripts/w_verify.py` 另支持 `--mock` 假设备模式（无需凭据、可重跑），只跑 W1 粘性反事实 + W2 前缀命中决策接线，真机模式才测 wall 时延差（机制接线 PASS ≠ 端到端收益 PASS）。

## 文档

- [方案设计文档.md](方案设计文档.md)
- [开发工单.md](开发工单.md)
- [docs/views/README.md](docs/views/README.md) —— 视图文档索引：架构视图 + 设计视图（基于方案）+ 4+1 视图（基于代码，Mermaid 图）
- [docs/audits/README.md](docs/audits/README.md) —— 架构一致性审计：4 份报告（§1~§12 逐条对照代码）+ 缺口清单

## 状态

- ✅ 15/19 张工单完成，免训练路由全链可跑、可测、可演示；W1（虚拟组 + 决策粘性）/ W2（前缀缓存注册表）已合入；pytest **251 passed**。
- 🗄️ 归档 2 张：T-12 hidden-state 验证、T-13 K-aware c 标定（max-of-K 暂不上 roadmap，c·logK 无消费方）。
- 📋 降级真机验证 2 张：T-14 域漂移（32 切片 within/across 口径已重做，剩真机跑满）、T-15 同家族 KV（后端不暴露 KV，文本重算兜底可用）。
