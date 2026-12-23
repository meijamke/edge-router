# edge-router 视图文档（架构视图 / 设计视图 / 4+1 视图）

> 本目录把 edge-router 的**架构方案**与**代码现状**可视化。
> 全部图用 **Mermaid**（GitHub 原生渲染）；每张图下方标注「依据」= 代码 `文件:行` 或《方案设计文档.md》§x。

## 两套视图 · 7 篇文档

### 一、基于《方案设计文档.md》的「架构视图 + 设计视图」

| 文件 | 视图 | 回答的问题 | 主要图 |
|---|---|---|---|
| [01-architecture-view.md](./01-architecture-view.md) | **架构视图** | 系统边界/上下文、两层架构（端端层 ↔ 端云层）、横切关注点（降本三档 / 自校准 / 虚拟组）、硬约束与红线、方案 §12 旧口径 vs 代码现状差异 | 系统上下文图、两层架构图、`handoff` / 自校准 / `virtual_group` 图 |
| [02-design-view.md](./02-design-view.md) | **设计视图** | 关键设计决策与机制：`route_step` 决策链、`pick_device` 选设备次序（含「粘性 > 缓存命中」量化理由）、降本三档、自校准、状态不变量、参数口径表 | 决策链 `sequenceDiagram`、`pick_device` / `handoff` / 自校准 flowchart、粘性状态机 |

### 二、基于**代码**的 4+1 视图（Kruchten）

| 4+1 | 文件 | 视角 |
|---|---|---|
| 逻辑视图 Logical | [03-logical-view.md](./03-logical-view.md) | 模块分解（按职责分组）、关键类/接口 classDiagram、依赖方向（真实 import）、关键数据结构 |
| 开发视图 Development | [04-development-view.md](./04-development-view.md) | 目录树、模块 ↔ 测试对应矩阵、`scripts/` 六个脚本用途、依赖与运行、本地不入库文件、代码规模 |
| 进程视图 Process | [05-process-view.md](./05-process-view.md) | 运行时进程模型（库，无守护进程）、四类运行时活动、并发/资源、进程间交互（真机数据面）、失败/退化路径 |
| 物理视图 Physical | [06-physical-view.md](./06-physical-view.md) | 部署拓扑图（jiuwen / synco @ ollama 11435 + qwen3.6）、节点职责与连接协议、凭据安全、真机实测口径、部署约束 |
| **+1 场景视图 Scenarios** | [07-scenarios-view.md](./07-scenarios-view.md) | 6 个关键场景：S1 一步路由三出口 / S2 设备下线重选（W1）/ S3 前缀缓存命中（W2）/ S4 上云兜底 + ACI / S5 真机标定 · 漂移采样（T-14 重做口径）/ S6 离线评估 |

## 怎么读（推荐顺序）

1. **[01 架构视图](./01-architecture-view.md)** —— 先拿全局：系统上下文、两层架构、红线。
2. **[03 逻辑视图](./03-logical-view.md)** —— 代码模块地图（谁是谁、谁依赖谁）。
3. **[02 设计视图](./02-design-view.md)** —— 关键设计决策与机制（怎么决策的、状态与不变量）。
4. **[07 场景视图](./07-scenarios-view.md)** —— 用 6 个端到端场景把上面的模块/机制串起来。
5. 按需查：[04 开发视图](./04-development-view.md)（代码怎么组织）、[05 进程视图](./05-process-view.md)（运行时怎么跑）、[06 物理视图](./06-physical-view.md)（部署拓扑）。

快速路由：
- 只关心「路由怎么决策」→ 02 §1~§2 + 07 的 S1~S4；
- 只关心「怎么跑起来 / 怎么部署」→ 05 + 06；
- 只关心「代码怎么组织」→ 03 + 04。

## 口径说明（务必注意）

- **以代码为准**。《方案设计文档.md》§12「实现状态」还是旧口径（176 测试、T-12~T-15 blocked、15/19 工单），已在 [01 §5 口径差异表](./01-architecture-view.md) 逐项列出差异。现状：**pytest 218 passed**；T-12 / T-13 归档，T-14 已重做（32 切片 within/across），T-15 降级（后端阻塞）；W1 / W2 已合入。
- **依据行号**以各文档撰写时的 main 为准；代码改动后行号可能漂移，请以「文件 + 符号名」锚定。
- **凭据**：`src/lianlian/nodes.json` 不入库；[06 §3](./06-physical-view.md) 只写凭据位置与安全做法，不含任何密码。
- 图全部是 Mermaid（无 ASCII art）：GitHub 原生渲染；本地 VS Code 需装 Mermaid 扩展。

## 来源

- 5 张工单：#54（01）、#55（02）、#56（03+04）、#57（05+06）、#58（07）→ PR #63 / #60 / #59 / #62 / #61，全部验收合入（pytest 218 passed）。
- 本索引：lead 汇总。

## 维护约定

- 改 `src/` 的决策逻辑 / 接口 / 部署方式时，同步更新对应视图；「依据」行号尽量一并校正。
- 新增视图文件请按 `NN-<english-name>.md` 命名，并在这里登记。
