"""免训练信号提取（T-02）：从采样分布/logprobs 算出升级与难度信号。

所有信号都是纯函数、免训练、近零成本：
    - confidence_margin = top1 − top2（multilingual-llm-routing，答案多确定）
    - neg_entropy      = −H(p) = Σ p·log p（Pro-Router 消融，采样 token 的对数似然）
    - difficulty(难度) = 0.6·h_norm + 0.4·len_term（swarm_llm 的 U(Q)）

边界约定：空分布/单非零 token 不崩，返回 0.0（无信号）或该 token 自身概率。
"""
from __future__ import annotations

import math
from typing import List, Tuple


def confidence_margin(probs: List[float]) -> float:
    """top1 与 top2 的概率差；越大答案越确定。"""
    probs = [p for p in probs if p > 0.0]
    if not probs:
        return 0.0                       # 空分布：无信号
    if len(probs) == 1:
        return probs[0]                  # 只一个非零 token → margin 就是它
    top1, top2 = sorted(probs, reverse=True)[:2]
    return top1 - top2


def neg_entropy(probs: List[float]) -> float:
    """−H(p) = Σ p·log p，即采样 token 的对数似然期望；越大（接近 0）越确定。"""
    probs = [p for p in probs if p > 0.0]
    if not probs:
        return 0.0
    return sum(p * math.log(p) for p in probs)


def normalized_entropy(probs: List[float], vocab_size: int) -> float:
    """熵按词表大小归一化（swarm_llm 的 h_norm），落在 [0,1]。"""
    probs = [p for p in probs if p > 0.0]
    if not probs or vocab_size <= 1:
        return 0.0
    h = -sum(p * math.log(p) for p in probs)
    return min(h / math.log(vocab_size), 1.0)


def difficulty(last_token_probs: List[float], prompt: str, vocab_size: int) -> float:
    """任务难度 U(Q) = 0.6·h_norm + 0.4·len_term（len_term = min(len/200, 1)）。"""
    h_norm = normalized_entropy(last_token_probs, vocab_size)
    len_term = min(len(prompt) / 200.0, 1.0)
    return 0.6 * h_norm + 0.4 * len_term


def _last_token_probs(logprobs) -> List[float]:
    """从 llama.cpp 的 logprobs content 取「末 token」的 top 线性概率分布。

    logprobs 形如 ``choices[0].logprobs.content``（每 token ``{token, logprob,
    top_logprobs:[{token, logprob}, ...]}``，值为**对数概率**）；缺失/空安全 → []。
    """
    if not logprobs:
        return []
    last = logprobs[-1]
    if not isinstance(last, dict):
        return []
    probs: List[float] = []
    for item in last.get("top_logprobs") or []:
        lp = item.get("logprob") if isinstance(item, dict) else None
        probs.append(math.exp(lp) if lp is not None else 0.0)
    return probs


def route_signals(logprobs, prompt: str, vocab_size: int) -> Tuple[float, float]:
    """信号接线 helper：一次算出 (confidence, difficulty)，统一入口。

    从 llama.cpp 的 logprobs content 取「末 token」分布，分别喂
    :func:`confidence_margin`（top1−top2）与 :func:`difficulty`（0.6·h_norm +
    0.4·len_term）。空/缺失 logprobs 退化为 ``(0.0, difficulty([], ...))``，不抛异常。

    ``route_signals`` 与 ``confidence_margin``/``difficulty`` 逐值相等（内部仅委托）。
    """
    probs = _last_token_probs(logprobs)
    return confidence_margin(probs), difficulty(probs, prompt, vocab_size)
