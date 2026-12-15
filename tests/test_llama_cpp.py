"""llama_cpp logprobs 解析的纯函数单测。"""
import math

from src.lianlian.llama_cpp import extract_pairs, margin_mean


def test_extract_pairs():
    cp = [
        {"token": " Paris", "logprob": -0.61,
         "top_logprobs": [{"logprob": -0.61}, {"logprob": -2.28}]},
        {"token": ",", "logprob": -0.72,
         "top_logprobs": [{"logprob": -0.72}]},          # 单 top → top2=0
    ]
    p1, _ = extract_pairs(cp)[0]
    assert abs(p1 - math.exp(-0.61)) < 1e-9
    assert extract_pairs(cp)[1][1] == 0.0


def test_extract_pairs_empty_top_logprobs():
    # top_logprobs 为空 → (0,0)；logprob 为 None → 0
    cp = [{"token": "x", "top_logprobs": []},
          {"token": "y", "top_logprobs": [{"logprob": None}]}]
    assert extract_pairs(cp) == [(0.0, 0.0), (0.0, 0.0)]


def test_extract_pairs_empty():
    assert extract_pairs([]) == []


def test_margin_mean_empty_and_normal():
    assert margin_mean([]) == 0.0
    assert abs(margin_mean([(0.9, 0.1), (0.8, 0.2)]) - 0.7) < 1e-9