"""真值评测 harness（调整 2）：判分 + 聚合，为 T-13 标定 / 评估铺路。

判分与聚合是纯函数（可单测、复用 LLMRouterBench 的 exact/lenient 口径）；
真正「读题→route_step→send」的编排由 scripts/eval.py 在真机到位后跑。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple


@dataclass
class Question:
    prompt: str
    ground_truth: str
    need: List[float]


def judge(answer: str, ground_truth: str, mode: str = "lenient") -> bool:
    """判分：exact=归一化全等；lenient=ground_truth 含于 answer（小写子串）。

    真值缺失（gt 空）返回 False，避免脏真值把 KPI 静默判成全对；非法 mode 抛错。
    """
    a = answer.strip().lower()
    g = ground_truth.strip().lower()
    if not g:
        return False
    if mode == "exact":
        return a == g
    if mode == "lenient":
        return g in a
    raise ValueError(f"未知判分模式: {mode}")


def aggregate(decisions: List[Tuple[str, bool, float]]) -> Dict:
    """聚合：正确率 / 设备占比 / 平均真实时延。
    decisions = [(node, correct, seconds)]，cloud 的 correct 记 False、seconds 记 0。"""
    n = len(decisions)
    if n == 0:
        return {"accuracy": 0.0, "device_ratio": {}, "avg_seconds": 0.0}

    acc = sum(1 for _, c, _ in decisions if c) / n

    nodes = Counter(node for node, _, _ in decisions)
    ratio = {k: v / n for k, v in nodes.items()}

    real = [s for node, _, s in decisions if node != "cloud" and s > 0]
    avg_seconds = sum(real) / len(real) if real else 0.0

    return {"accuracy": acc, "device_ratio": ratio, "avg_seconds": avg_seconds}
