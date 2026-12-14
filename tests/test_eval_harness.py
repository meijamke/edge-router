"""eval harness 判分/聚合的单测。"""
import pytest

from src.eval.harness import aggregate, judge


def test_judge_exact_and_lenient():
    assert judge("  Paris ", "paris", "exact") is True
    assert judge("The capital is Paris, a city", "paris", "lenient") is True
    assert judge("London", "paris", "lenient") is False


def test_judge_empty_gt_returns_false():
    assert judge("anything", "", "lenient") is False   # 真值缺失不判对


def test_judge_unknown_mode_raises():
    with pytest.raises(ValueError):
        judge("a", "a", "unknown")


def test_aggregate():
    dec = [("jiuwen", True, 2.0), ("synco", False, 3.0), ("cloud", False, 0.0)]
    r = aggregate(dec)
    assert abs(r["accuracy"] - 1 / 3) < 1e-9
    assert r["device_ratio"] == {"jiuwen": 1 / 3, "synco": 1 / 3, "cloud": 1 / 3}
    assert abs(r["avg_seconds"] - 2.5) < 1e-9   # 只统计非 cloud 且 >0


def test_aggregate_empty():
    r = aggregate([])
    assert r == {"accuracy": 0.0, "device_ratio": {}, "avg_seconds": 0.0}
