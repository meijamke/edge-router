"""eval harness 判分/聚合的单测。"""
from src.eval.harness import aggregate, judge


def test_judge_exact_and_lenient():
    assert judge("  Paris ", "paris", "exact") is True
    assert judge("The capital is Paris, a city", "paris", "lenient") is True
    assert judge("London", "paris", "lenient") is False


def test_aggregate():
    dec = [("jiuwen", True, 2.0), ("synco", False, 3.0), ("cloud", False, 0.0)]
    r = aggregate(dec)
    assert abs(r["accuracy"] - 1 / 3) < 1e-9
    assert r["device_ratio"] == {"jiuwen": 1 / 3, "synco": 1 / 3, "cloud": 1 / 3}
    assert abs(r["avg_seconds"] - 2.5) < 1e-9   # 只统计非 cloud 且 >0