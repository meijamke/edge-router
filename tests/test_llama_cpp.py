"""llama_cpp logprobs 解析的纯函数单测。"""
from src.lianlian.llama_cpp import extract_pairs


def test_extract_pairs():
    cp = [
        {"content": "Paris", "probs": [{"prob": 0.9}, {"prob": 0.05}]},
        {"content": ",", "probs": [{"prob": 0.6}]},          # 单 prob → top2=0
    ]
    assert extract_pairs(cp) == [(0.9, 0.05), (0.6, 0.0)]


def test_extract_pairs_empty():
    assert extract_pairs([]) == []
