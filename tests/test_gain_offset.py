"""协作增益 offset 指标的单测（纯评估指标，不进路由决策路径）。"""
from src.gain_offset import (
    accuracy_offset,
    gain_offset,
    latency_offset,
    pareto_improves,
)

import pytest


def test_latency_offset_relative_reduction():
    # 基线平均 wall=10，策略平均 wall=6 → (10-6)/10 = 0.4
    assert abs(latency_offset([6.0, 6.0], [10.0, 10.0]) - 0.4) < 1e-9


def test_latency_offset_slower_is_negative():
    assert abs(latency_offset([12.0], [10.0]) - (-0.2)) < 1e-9


def test_latency_offset_skips_zero_wall():
    # wall=0 视为无效 case，不计入均值：基线=10、策略=5 → (10-5)/10 = 0.5
    assert abs(latency_offset([5.0, 0.0], [10.0, 0.0]) - 0.5) < 1e-9


def test_latency_offset_requires_paired_length():
    with pytest.raises(ValueError):
        latency_offset([1.0, 2.0], [1.0])


def test_latency_offset_no_valid_baseline_is_zero():
    assert latency_offset([5.0], [0.0]) == 0.0


def test_accuracy_offset_points():
    # 策略 2/3 对、基线 1/3 对 → 2/3 - 1/3
    assert abs(accuracy_offset([True, True, False],
                               [True, False, False]) - 1 / 3) < 1e-9


def test_accuracy_offset_empty_is_zero():
    assert accuracy_offset([], [True]) == 0.0
    assert accuracy_offset([True], []) == 0.0


def test_pareto_improves():
    assert pareto_improves(0.1, 0.2) is True
    assert pareto_improves(0.0, 0.0) is True
    assert pareto_improves(-0.1, 0.2) is False
    assert pareto_improves(0.1, -0.2) is False


def test_gain_offset_dict_with_truth():
    g = gain_offset([5.0], [10.0], [True], [False])
    assert abs(g["Δwall"] - 0.5) < 1e-9
    assert abs(g["Δacc"] - 1.0) < 1e-9


def test_gain_offset_dict_without_truth_omits_acc():
    g = gain_offset([5.0], [10.0])
    assert "Δacc" not in g
    assert abs(g["Δwall"] - 0.5) < 1e-9