# 统一分层模型路由（端端 + 端云）

面向数亿用户、每户 1~10 台个人设备的 LLM 模型路由。**零训练模型 + 本地统计自校准**。

多设备：优先在个人设备小集群内就近算（端端层），搞不定再上云（端云层兜底）；单设备：直接端云。
设备发现/连接 = 设备管理面（接口）；设备协商/交互 = 设备数据面（接口）；路由层只查询、只决策，不实现协议。

## 已实现（14 张工单 + 端到端 demo，57 测试）

| 模块 | 作用 |
|---|---|
| `src/plane/management.py` | 设备管理面接口（`DeviceInfo` + `DeviceAccess.query()`） |
| `src/plane/data.py` | 设备数据面接口（`TaskResult` + `DeviceDataPlane.send()`） |
| `src/signals.py` | 免训练信号（confidence_margin / neg_entropy / difficulty） |
| `src/slicer.py` | 免训练任务切片（查询 K-means 在线分桶） |
| `src/wilson.py` | Wilson 下界自校准（样本少自动保守） |
| `src/cloud_gate.py` | 端云决策（θ(slice,K)=base+c·logK + ACI 在线校准） |
| `src/device_router.py` | 端端决策（能力粗筛 + Wilson 精判 + 距离排序） |
| `src/consensus.py` | ABC 一致性投票 |
| `src/routeability.py` | routeability 门禁 + 部署承诺边际 |
| `src/handoff.py` | 降本三档（前缀缓存 / 同家族 KV / 文本重算） |
| `src/orchestrator.py` | 端到端编排（`route_step` 主循环） |
| `src/bench_loader.py` | Async-RBench 数据加载 |
| `src/metrics.py` | 评估指标（正确率 / wall / 设备占比） |
| `src/async_adapter.py` | 路由器作为 PAIR drop-in 替换接入 |
| `src/compare.py` | 对比表 + 显著性（配对 McNemar） |
| `src/demo.py` | 端到端合成 demo（无真机验证全链） |

## 运行

```bash
python -m pytest -q        # 单测（57 项）
python -m src.demo         # 端到端合成 demo
```

## 文档

- [方案设计文档.md](方案设计文档.md)
- [开发工单.md](开发工单.md)

## 状态

- ✅ 14/19 张工单完成，免训练路由全链可跑、可测、可演示。
- ⛔ 5 张 blocked（需真机/真数据）：T-11 3 台联调、T-12 hidden-state 验证、T-13 K-aware 标定、T-14 域漂移、T-15 同家族 KV 兼容性。
