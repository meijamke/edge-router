"""T-02 免训练信号的单测（含空/单 token 边界）。"""
import math

from src.signals import (confidence_margin, difficulty, neg_entropy,
                         normalized_entropy, route_signals)


def test_confidence_margin_two_probs():
    assert abs(confidence_margin([0.9, 0.05, 0.05]) - 0.85) < 1e-9


def test_confidence_margin_single_and_empty():
    assert confidence_margin([0.7]) == 0.7   # 单 token
    assert confidence_margin([]) == 0.0      # 空边界


def test_neg_entropy_uniform():
    assert abs(neg_entropy([0.5, 0.5]) - math.log(0.5)) < 1e-9


def test_neg_entropy_empty_safe():
    assert neg_entropy([]) == 0.0


def test_normalized_entropy_uniform_is_one():
    # 词表 10、均匀分布 → H = log(10) → 归一化 = 1
    assert abs(normalized_entropy([0.1] * 10, vocab_size=10) - 1.0) < 1e-9


def test_difficulty_bounds():
    # 短 prompt + 单 token → 接近 0
    assert difficulty([1.0], "hi", vocab_size=100) < 0.01
    # 长 prompt(≥200) + 均匀分布 → 0.6*1 + 0.4*1 = 1.0
    assert abs(difficulty([0.01] * 100, "x" * 200, vocab_size=100) - 1.0) < 1e-6


def _logprobs(*probs):
    """构造单 token llama.cpp logprobs content（末 token top_logprobs 决定信号）。"""
    return [{"token": "t", "logprob": None,
             "top_logprobs": [{"logprob": p} for p in probs]}]


def test_route_signals_equals_primitives_exactly():
    # 验收：route_signals 返回值与 confidence_margin / difficulty 逐值相等。
    probs = [0.6, 0.25, 0.1, 0.05]
    lp = _logprobs(*[math.log(p) for p in probs])
    recovered = [math.exp(math.log(p)) for p in probs]
    conf, diff = route_signals(lp, "summarize this", vocab_size=100)
    assert conf == confidence_margin(recovered)
    assert diff == difficulty(recovered, "summarize this", 100)


def test_route_signals_empty_and_missing_safe():
    # 空 / 缺失 logprobs → 退化为 confidence_margin([]) / difficulty([])（不抛异常）
    conf, diff = route_signals([], "hi", vocab_size=100)
    assert conf == confidence_margin([]) == 0.0
    assert diff == difficulty([], "hi", 100)
    conf2, diff2 = route_signals([{"token": "x", "top_logprobs": []}], "hi", 100)
    assert conf2 == confidence_margin([])
    assert diff2 == difficulty([], "hi", 100)
