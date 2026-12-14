"""llama_cpp logprobs 解析的纯函数单测。"""
from src.lianlian.llama_cpp import extract_pairs, margin_mean, neg_entropy_mean


def test_extract_pairs():
    cp = [
        {"content": "Paris", "probs": [{"prob": 0.9}, {"prob": 0.05}]},
        {"content": ",", "probs": [{"prob": 0.6}]},          # 单 prob → top2=0
    ]
    assert extract_pairs(cp) == [(0.9, 0.05), (0.6, 0.0)]


def test_margin_mean_empty_and_normal():
    assert margin_mean([]) == 0.0
    assert abs(margin_mean([(0.9, 0.1), (0.8, 0.2)]) - 0.7) < 1e-9


def test_neg_entropy_mean_confident_close_to_zero():
    # top1≈1 → p·log p ≈ 0
    assert abs(neg_entropy_mean([(0.999, 0.001)]) - 0.0) < 0.01