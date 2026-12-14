"""直连 llama.cpp /completion 拿 logprobs（调整 1A，T-14 基础设施，待真机接线）。

已实测：ollama 内部的 llama.cpp 服务 `/completion` 带 `n_probs` 会返回
`completion_probabilities`（每生成 token 的 top-k 概率）。本模块只做
「llama.cpp 字段 → 每 token (top1, top2)」的解析；真机接线时的置信度聚合
复用 src/signals.py 的 confidence_margin 按 token 平均，本模块不重复实现口径。

extract_pairs 是纯函数，可单测。
"""
from __future__ import annotations

from typing import List, Tuple

Pair = Tuple[float, float]   # (top1_prob, top2_prob)


def extract_pairs(completion_probabilities: List[dict]) -> List[Pair]:
    """从 /completion 的 completion_probabilities 提取每 token 的 (top1, top2) 概率。"""
    pairs: List[Pair] = []
    for cp in completion_probabilities:
        probs = cp.get("probs", [])
        p1 = probs[0].get("prob", 0.0) if probs else 0.0
        p2 = probs[1].get("prob", 0.0) if len(probs) > 1 else 0.0
        pairs.append((p1, p2))
    return pairs
