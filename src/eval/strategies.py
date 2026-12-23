"""评估策略（FO-3 / §10）：理想 oracle + 5 种强 baseline。

补齐 §10「三方对比 + 强 baseline」缺失的「可运行策略」：每种策略对同一批 P1/P2 合成步骤
产出 PAIR 同格式 device_log，并把「每步判对/判错」与「路由到的 node」绑定，经
``metrics.accuracy`` / ``compare.build_scorecard`` / ``compare.mcnemar_significant``
算成可对比的正确率与显著性。

与 ``routeability.audit`` 的「模型级 any-correct」口径独立：那里的 oracle 是「每个 query
任一模型对」（算 headroom/β），这里的 ``oracle_policy`` 是「每步任一候选设备可答对」的
**设备路由** oracle 上界（按步重定义），二者互不替代。

零训练、本地统计、纯函数：只消费传入的合成步骤与 correctness 标注，不引入任何新依赖。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from ..async_adapter import Step, run_bench
from ..bench_loader import DeviceLogRow, P1P2Row
from ..metrics import accuracy as _accuracy
from ..orchestrator import Router
from ..plane.management import DeviceInfo


@dataclass
class EvalStep:
    """带真值标注的单步路由输入：``step`` 之上再挂一份「目标 node → 是不是对」的真值。

    ``correct`` 的键是「策略可能路由到的 target」的名字：本机 device_id、候选设备
    device_id，以及 ``"cloud"``（上云兜底）。缺 key 表示「该目标在这步不能答对」（≈ False），
    因此 ``escalate_all`` 之类恒上云基线只有在真值标注了 ``"cloud"`` 时才计对。这与
    ``bench_loader.P1P2Row.correct`` 的「该步最终答案是否对」是同一件事，只是按设备拆开，
    供 oracle/baseline 各自查表。
    """
    step: Step
    correct: Dict[str, bool] = field(default_factory=dict)


def _as_step(s: "EvalStep") -> Step:
    return s.step


def to_base_steps(steps: Sequence["EvalStep"]) -> List[Step]:
    """把带真值的 EvalStep 退回纯决策 Step，供 async_adapter.run_bench 复用。"""
    return [_as_step(s) for s in steps]


@dataclass
class PolicyResult:
    """一个策略在一批 steps 上的运行结果：device_log + 每步判对序列（逐索引对齐）。"""
    log: List[DeviceLogRow]
    correct: List[bool]

    def rows(self) -> List[P1P2Row]:
        """转成 metrics.accuracy 消费的 P1P2Row（seconds/correct 由策略结果填充）。"""
        return [P1P2Row(seconds=r.seconds, correct=c, ground_truth="", answer="")
                for r, c in zip(self.log, self.correct)]

    def accuracy(self) -> float:
        """正确率 = 判对步数 / 总步数（经 metrics.accuracy 统一口径，空→0.0）。"""
        return _accuracy(self.rows())


def _cap_sum(d: DeviceInfo) -> float:
    return sum(d.capability)


def _pool(self_device: DeviceInfo, candidates: Sequence[DeviceInfo]) -> List[DeviceInfo]:
    """oracle 的候选集 = 本机 + 候选设备（与「random 的 node ∈ 候选∪本机」同口径）。"""
    return [self_device] + list(candidates)


def _node_correct(step: EvalStep, node: str) -> bool:
    return bool(step.correct.get(node, False))


def _any_pool_correct(step: EvalStep, pool: Sequence[DeviceInfo]) -> bool:
    pool_ids = [d.device_id for d in pool]
    return any(step.correct.get(d, False) for d in pool_ids)


def _mk_row(step: EvalStep, node: str, seconds: float) -> DeviceLogRow:
    return DeviceLogRow(role=step.step.role, turn=step.step.turn, node=node, seconds=seconds)


# ---- 6 个策略 ---------------------------------------------------------------

def oracle_policy(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                  steps: Sequence[EvalStep], seconds: float = 1.0) -> PolicyResult:
    """理想设备路由 oracle：每步任一候选设备（本机∪候选）可答对 → 该步判对。

    这是「路由能做到的最好」的上界，不是「选单个最强模型」：每步独立看「池里是否至少
    一台能答对」。无候选答对时该步判错（oracle 也拿它没办法），这与
    ``routeability.audit`` 的「模型级 any-correct」独立、按步重定义。
    产出 device_log：能答对时路由到第一台答对设备，否则回本机（node 仅作示意，
    正确率由 ``correct`` 序列决定，不受该回退 node 影响）。
    """
    pool = _pool(self_device, candidates)
    log: List[DeviceLogRow] = []
    correct: List[bool] = []
    for s in steps:
        good = next((d for d in pool if s.correct.get(d.device_id, False)), None)
        log.append(_mk_row(s, good.device_id if good else self_device.device_id, seconds))
        correct.append(_any_pool_correct(s, pool))
    return PolicyResult(log, correct)


def locals_all(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
               steps: Sequence[EvalStep], seconds: float = 1.0) -> PolicyResult:
    """恒本机：每步都 dispatch 到请求入口设备（不卸载、不上云）。"""
    log = [_mk_row(s, self_device.device_id, seconds) for s in steps]
    return PolicyResult(log, [_node_correct(s, self_device.device_id) for s in steps])


def escalate_all(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                 steps: Sequence[EvalStep], seconds: float = 1.0) -> PolicyResult:
    """恒上云：每步都升级到 cloud（云真值由 ``correct["cloud"]`` 标注决定，缺省≈False）。"""
    log = [_mk_row(s, "cloud", seconds) for s in steps]
    return PolicyResult(log, [_node_correct(s, "cloud") for s in steps])


def _strongest(pool: Sequence[DeviceInfo]) -> DeviceInfo:
    """定义「最强设备」= 8 维能力向量分量和最大（免训练、单调、可解释）。"""
    return max(pool, key=_cap_sum)


def strongest_device(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                     steps: Sequence[EvalStep], seconds: float = 1.0) -> PolicyResult:
    """恒最强设备：每步都 dispatch 到池内能力最强的设备（不含云）。"""
    target = _strongest(_pool(self_device, candidates)).device_id
    log = [_mk_row(s, target, seconds) for s in steps]
    return PolicyResult(log, [_node_correct(s, target) for s in steps])


def random_policy(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                  steps: Sequence[EvalStep], seconds: float = 1.0,
                  seed: Optional[int] = None) -> PolicyResult:
    """随机候选：每步从「本机 ∪ 候选」均匀随机选一台（seed 固定可复现）。"""
    pool = _pool(self_device, candidates)
    rng = random.Random(seed)
    log: List[DeviceLogRow] = []
    correct: List[bool] = []
    for s in steps:
        node = rng.choice(pool).device_id
        log.append(_mk_row(s, node, seconds))
        correct.append(_node_correct(s, node))
    return PolicyResult(log, correct)


def fixed_confidence_theta(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                           steps: Sequence[EvalStep], theta: float = 0.5,
                           seconds: float = 1.0) -> PolicyResult:
    """固定置信度阈值基线：confidence < θ → 上云，否则本机（端云层单机阈值，无端端卸载）。

    与 ``cloud_gate.decide`` 同「单机置信度 < θ 即升级」口径，但 θ 固定不随切片自校准，
    故是「冻结阈值」的强 baseline，而非把候选/统计接进决策。
    """
    log: List[DeviceLogRow] = []
    correct: List[bool] = []
    for s in steps:
        node = "cloud" if s.step.confidence < theta else self_device.device_id
        log.append(_mk_row(s, node, seconds))
        correct.append(_node_correct(s, node))
    return PolicyResult(log, correct)


# ---- 挂接既有 run_bench / scorecard 的装配函数 --------------------------------

def new_algorithm(router: Router, self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                  steps: Sequence[EvalStep], seconds: float = 1.0) -> PolicyResult:
    """把真正 route_step 产出的 device_log 包成 PolicyResult，配同一套真值算正确率。

    复用 async_adapter.run_bench（每 step route_step → node）产出 device_log，再按路由到的
    node 查真值标注得到每步判对序列——与 5 基线共享同一条 accuracy 口径，天然可进 scorecard。
    """
    log = run_bench(router, self_device, candidates, to_base_steps(steps), seconds=seconds)
    correct = [bool(s.correct.get(r.node, False)) for r, s in zip(log, steps)]
    return PolicyResult(log, correct)


def baseline_accuracies(self_device: DeviceInfo, candidates: Sequence[DeviceInfo],
                        steps: Sequence[EvalStep], seconds: float = 1.0,
                        random_seed: int = 0, theta: float = 0.5) -> Dict[str, float]:
    """5 基线一次跑通，返回 {基线中文名: 正确率}，供 build_scorecard 的 baselines 参数。"""
    return {
        "本地全量": locals_all(self_device, candidates, steps, seconds).accuracy(),
        "全升级": escalate_all(self_device, candidates, steps, seconds).accuracy(),
        "全最强设备": strongest_device(self_device, candidates, steps, seconds).accuracy(),
        "Random": random_policy(self_device, candidates, steps, seconds, seed=random_seed).accuracy(),
        "固定阈值": fixed_confidence_theta(self_device, candidates, steps, theta, seconds).accuracy(),
    }