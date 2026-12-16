"""eval harness 判分/聚合/阈值标定的单测。"""
import pytest

from src.eval.harness import aggregate, calibrate_threshold, judge, normalize


def test_judge_exact_and_lenient():
    assert judge("  Paris ", "paris", "exact") is True
    assert judge("The capital is Paris, a city", "paris", "lenient") is True
    assert judge("London", "paris", "lenient") is False


def test_judge_empty_gt_returns_false():
    assert judge("anything", "", "lenient") is False   # 真值缺失不判对


def test_judge_unknown_mode_raises():
    with pytest.raises(ValueError):
        judge("a", "a", "unknown")


def test_normalize_letter_strips_and_uppercases():
    assert normalize("  paris  ", "letter") == "PARIS"
    assert normalize("Paris", "letter") == "PARIS"


def test_normalize_numeric_strips_commas_and_currency():
    assert normalize("1,200", "numeric") == "1200"
    assert normalize("$18", "numeric") == "18"
    assert normalize("￥18", "numeric") == "18"


def test_normalize_unknown_type_raises():
    with pytest.raises(ValueError):
        normalize("a", "unknown")


def test_judge_consistent_across_gt_formats():
    # 同一真值不同格式（前后空白 / 大小写）在字母口径下判分一致
    assert judge("Paris", "  paris  ", "exact") is True
    assert judge("PARIS", "paris", "exact") is True
    assert judge("  Paris  ", "paris", "exact") is True


def test_normalize_numeric_same_gt_different_formats_consistent():
    # 同一数值真值不同格式（千分位逗号 / 货币符）归一后口径一致，供 judge_numeric 复用
    assert normalize("1,200", "numeric") == normalize("1200", "numeric") == "1200"
    assert normalize("$18", "numeric") == normalize("18", "numeric") == "18"
    assert normalize(" ￥1,200 ", "numeric") == "1200"


def test_aggregate():
    dec = [("jiuwen", True, 2.0), ("synco", False, 3.0), ("cloud", False, 0.0)]
    r = aggregate(dec)
    assert abs(r["accuracy"] - 1 / 3) < 1e-9
    assert r["device_ratio"] == {"jiuwen": 1 / 3, "synco": 1 / 3, "cloud": 1 / 3}
    assert abs(r["avg_seconds"] - 2.5) < 1e-9   # 只统计非 cloud 且 >0


def test_aggregate_empty():
    r = aggregate([])
    assert r == {"accuracy": 0.0, "device_ratio": {}, "avg_seconds": 0.0}


def test_calibrate_threshold_escalates_more_when_cheap():
    # 过自信：题都 high margin 但一半错，margin 信号弱；上云便宜时应倾向高 θ（多上云换准确率）
    rows = [(0.85, True), (0.88, False), (0.90, True), (0.92, False)]
    theta, score = calibrate_threshold(rows, cost_weight=0.2)
    assert theta >= 0.9


def test_calibrate_threshold_cheap_escalation_prefers_accuracy():
    rows = [(0.85, True), (0.88, False), (0.90, True), (0.92, False)]
    # 上云极便宜 → 全上云（θ 最高 0.95）拿到 accuracy=1.0
    theta, score = calibrate_threshold(rows, cost_weight=0.0)
    assert theta == 0.95 and abs(score - 1.0) < 1e-9


def test_calibrate_threshold_empty():
    theta, score = calibrate_threshold([], cost_weight=1.0)
    assert theta == 0.5 and score == 0.0


def test_calibrate_threshold_all_correct_keeps_lowest_theta():
    # 全对且 margin 都高 → 无需上云，θ 取最低 0.6（cost 0 即最优）
    rows = [(0.9, True), (0.95, True), (0.99, True)]
    theta, score = calibrate_threshold(rows, cost_weight=1.0)
    assert theta == 0.6 and abs(score - 1.0) < 1e-9
