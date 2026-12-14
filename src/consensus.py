"""ABC 一致性共识（T-07）：多设备答案投票，不一致则升级。

来源：ABC（Agreement-Based Cascading，2–25× 降本）。免训练、纯计数、近零成本。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass
class ConsensusResult:
    accepted: bool
    answer: str
    agreement: float   # 最大簇占比 0..1


def _normalize(text: str) -> str:
    return text.strip().lower()


def consensus(answers: List[str], threshold: float = 0.67) -> ConsensusResult:
    """按归一化答案投票：最大簇占比 ≥ threshold → 采纳；否则不采纳（调用方升级）。"""
    if not answers:
        return ConsensusResult(accepted=False, answer="", agreement=0.0)
    counts = {}
    for a in answers:
        k = _normalize(a)
        counts[k] = counts.get(k, 0) + 1
    best = max(counts, key=counts.get)
    agreement = counts[best] / len(answers)
    accepted = agreement >= threshold
    return ConsensusResult(accepted=accepted,
                           answer=best if accepted else "",
                           agreement=agreement)
