"""T-02 免训练信号的单测（含空/单 token 边界）。"""
import math

from src.signals import (confidence_margin, difficulty, neg_entropy,
                         normalized_entropy)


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
