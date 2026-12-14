"""llama_cpp logprobs 解析的纯函数单测。"""
from src.lianlian.llama_cpp import extract_pairs


def test_extract_pairs():
    cp = [
        {"token": " Paris", "logprob": -0.61,
         "top_logprobs": [{"logprob": -0.61}, {"logprob": -2.28}]},
        {"token": ",", "logprob": -0.72,
         "top_logprobs": [{"logprob": -0.72}]},          # 单 top → top2=0
    ]
    p1, _ = extract_pairs(cp)[0]
    import math
    assert abs(p1 - math.exp(-0.61)) < 1e-9
    assert extract_pairs(cp)[1][1] == 0.0


def test_extract_pairs_empty():
    assert extract_pairs([]) == []