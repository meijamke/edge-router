"""评估指标（T-17）：从 Async-RBench 加载结果算 正确率 / wall / 设备占比。

来源：H 的 device_log → 设备占比、case wall → wall；P1/P2 的 correct → 正确率。
"""
from __future__ import annotations

from collections import Counter
from typing import Dict, List

from .bench_loader import HCase, P1P2Row


def accuracy(rows: List[P1P2Row]) -> float:
    """答案正确率 = 正确条数 / 总条数。空返回 0.0。"""
    if not rows:
        return 0.0
    return sum(1 for r in rows if r.correct) / len(rows)


def avg_wall(cases: List[HCase]) -> float:
    """平均 case 墙钟（只统计 wall>0 的有效 case）。空/全 0 返回 0.0。"""
    walls = [c.wall for c in cases if c.wall > 0]
    if not walls:
        return 0.0
    return sum(walls) / len(walls)


def device_ratio(cases: List[HCase]) -> Dict[str, float]:
    """设备占比：device_log 里各 node 的调用次数占比。空返回 {}。"""
    counts = Counter()
    for c in cases:
        for r in c.device_log:
            if r.node:
                counts[r.node] += 1
    total = sum(counts.values())
    if total == 0:
        return {}
    return {n: v / total for n, v in counts.items()}
