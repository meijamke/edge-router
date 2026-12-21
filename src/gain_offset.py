"""协作增益 offset（评估指标）：多设备路由策略相对反事实基线的归一化净收益。

定义与归一化口径见 docs/协作增益offset定义.md。这是**评估/复盘指标**，不是路由决策
信号——不进入 `pick_device` / `route_step` / `cloud_gate` 的决策路径，因此对路由
决策语义零影响（纯函数、无副作用、可单测）。

输入都是「同一 workload（同一批 case/step）、逐 case 配对」的两组序列：
    wall_strategy / wall_baseline     : 每个 case 的 wall 秒数（>0 视为有效）
    correct_strategy / correct_baseline : 每个 case 的判对/判错（无真值时省略）
"""
from __future__ import annotations

from typing import Dict, List, Optional


def _valid_mean(walls: List[float]) -> Optional[float]:
    """有效 case（wall>0）的均值；无有效 case 返回 None。口径与 `metrics.avg_wall` 一致。"""
    valid = [w for w in walls if w > 0]
    if not valid:
        return None
    return sum(valid) / len(valid)


def latency_offset(wall_strategy: List[float], wall_baseline: List[float]) -> float:
    """归一化时延 offset：``Δwall = ( t̄_base − t̄_strategy ) / t̄_base``。

    ``t̄`` 为有效 case（wall>0）的均值，逐 case 配对（两序列须等长，同一 workload）。
    取值范围 ``(−∞, 1]``：>0 策略更快、=0 持平、<0 更慢。
    归一化口径：除以基线平均 wall（相对改进，无量纲、跨 workload 可比）。
    退化：任一序列无有效 wall → 0.0（无法归一化/无测量）。
    """
    if len(wall_strategy) != len(wall_baseline):
        raise ValueError("协作增益 offset 要求 wall 序列逐 case 配对、等长")
    base = _valid_mean(wall_baseline)
    strat = _valid_mean(wall_strategy)
    if base is None or strat is None:
        return 0.0
    return (base - strat) / base


def accuracy_offset(correct_strategy: List[bool],
                    correct_baseline: List[bool]) -> float:
    """准确率 offset：``Δacc = ā_strategy − ā_baseline``（accuracy points，∈[−1, 1]）。

    归一化口径：正确率本身已归一化到 [0,1]，直接取绝对差值。
    退化：任一序列为空 → 0.0。
    """
    if not correct_strategy or not correct_baseline:
        return 0.0
    if len(correct_strategy) != len(correct_baseline):
        raise ValueError("协作增益 offset 要求 correct 序列逐 case 配对、等长")
    a_s = sum(correct_strategy) / len(correct_strategy)
    a_b = sum(correct_baseline) / len(correct_baseline)
    return a_s - a_b


def pareto_improves(delta_acc: float, delta_wall: float) -> bool:
    """策略是否在 (准确率, 时延) 上弱支配基线：``Δacc ≥ 0 且 Δwall ≥ 0``。"""
    return delta_acc >= 0 and delta_wall >= 0


def gain_offset(wall_strategy: List[float], wall_baseline: List[float],
                correct_strategy: Optional[List[bool]] = None,
                correct_baseline: Optional[List[bool]] = None) -> Dict[str, float]:
    """协作增益 offset 二元组：``{"Δwall": ..., "Δacc": ...}``。

    ``Δacc`` 仅在双方真值序列都提供时计算，否则省略该键。
    逐基线调用一次；单一标量取「最强基线」的 ``Δwall`` 并强制并列报 ``Δacc``
    （口径见 docs/协作增益offset定义.md）。
    """
    out: Dict[str, float] = {"Δwall": latency_offset(wall_strategy, wall_baseline)}
    if correct_strategy is not None and correct_baseline is not None:
        out["Δacc"] = accuracy_offset(correct_strategy, correct_baseline)
    return out
