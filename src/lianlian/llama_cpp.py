"""直连 llama.cpp /completion 拿 logprobs（调整 1A，为 T-14 置信度/域漂移铺路）。

已实测：ollama 内部的 llama.cpp 服务 `/completion` 带 `n_probs` 会返回
`completion_probabilities`（每生成 token 的 top-k 概率）。本模块把该字段解析成
置信度信号，替代 ssh_ollama.py 里「非空答案」的粗糙代理。

纯函数（extract_pairs / margin_mean）可单测；send_logprobs 需真机。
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


def margin_mean(pairs: List[Pair]) -> float:
    """跨 token 的平均 confidence margin（top1−top2）；越大越确定。空返回 0。"""
    if not pairs:
        return 0.0
    return sum(p1 - p2 for p1, p2 in pairs) / len(pairs)


def neg_entropy_mean(pairs: List[Pair]) -> float:
    """跨 token 的平均 −H ≈ 平均 Σ p·log p（用 top1 近似）；越接近 0 越确定。"""
    if not pairs:
        return 0.0
    import math
    vals = [p1 * math.log(p1) if p1 > 0 else 0.0 for p1, _ in pairs]
    return sum(vals) / len(vals)