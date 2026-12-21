"""T-14 漂移量化口径（src/drift.py）的纯函数单测：within/across 指标 + 粒度判据。"""
import math

import pytest

from src.drift import (
    across_slice_separation,
    assess_granularity,
    bucket_margins,
    pop_std,
    sample_std,
    slice_means,
    within_slice_spread,
)
from src.slicer import TaskSlicer


# --- 基础统计 ---

def test_sample_std_normal():
    assert sample_std([1.0, 2.0, 3.0]) == pytest.approx(1.0)
    assert sample_std([0.8, 0.9]) == pytest.approx(math.sqrt(0.005))


def test_sample_std_empty_or_single():
    assert sample_std([]) == 0.0
    assert sample_std([0.5]) == 0.0          # n<2 无离散度


def test_pop_std_normal_and_empty():
    assert pop_std([1.0, 2.0, 3.0]) == pytest.approx(math.sqrt(2.0 / 3.0))
    assert pop_std([]) == 0.0


# --- 分桶（与路由同一切片器） ---

def test_bucket_margins_groups_same_text():
    s = TaskSlicer(n_clusters=4)
    samples = [("write a function", 0.8), ("write a function", 0.7),
               ("translate to french", 0.5)]
    by = bucket_margins(s, samples)
    assert sum(len(v) for v in by.values()) == 3          # 样本不丢
    k08 = next(k for k, ms in by.items() if 0.8 in ms)    # 0.8 所在切片
    assert 0.7 in by[k08]                                 # 同文本的另一条也在同片


def test_bucket_margins_deterministic_and_empty():
    samples = [("write a function", 0.8), ("solve for x", 0.6), ("翻译这句话", 0.4)]
    a = bucket_margins(TaskSlicer(n_clusters=4), samples)
    b = bucket_margins(TaskSlicer(n_clusters=4), samples)
    assert a == b                                         # 干净切片器 + 固定顺序 → 确定性
    assert bucket_margins(TaskSlicer(n_clusters=4), []) == {}


# --- within-slice spread ---

def test_within_slice_spread_pooled_and_ranges():
    by = {0: [1.0, 3.0], 1: [2.0, 4.0]}
    r = within_slice_spread(by)
    # 每片样本标准差 = sqrt(2)；pooled = sqrt((1·2 + 1·2) / 2) = sqrt(2)
    assert r["pooled_std"] == pytest.approx(math.sqrt(2.0))
    assert r["n_nonempty_slices"] == 2
    assert r["total_n"] == 4
    assert r["max_range"] == pytest.approx(2.0)           # 每片极差都是 2
    assert r["median_range"] == pytest.approx(2.0)
    assert r["per_slice"][0]["mean"] == pytest.approx(2.0)
    assert r["per_slice"][0]["range"] == pytest.approx(2.0)


def test_within_slice_spread_ignores_singletons_in_pooled():
    # 单样本切片不贡献自由度；pooled 只由 n>=2 的切片决定
    by = {0: [0.8, 0.9], 1: [0.5]}
    r = within_slice_spread(by)
    assert r["pooled_std"] == pytest.approx(math.sqrt(0.005))   # 只来自切片 0
    assert r["total_n"] == 3
    assert r["n_nonempty_slices"] == 2


def test_within_slice_spread_empty():
    r = within_slice_spread({})
    assert r["pooled_std"] == 0.0
    assert r["total_n"] == 0
    assert r["n_nonempty_slices"] == 0
    assert r["median_range"] is None
    assert r["max_range"] is None


# --- across-slice separation ---

def test_across_slice_separation():
    by = {0: [1.0, 2.0], 1: [5.0, 6.0]}
    r = across_slice_separation(by)
    assert r["slice_means"] == {0: 1.5, 1: 5.5}
    assert r["across_std"] == pytest.approx(2.0)          # pop_std([1.5, 5.5])
    assert r["across_range"] == pytest.approx(4.0)
    assert r["n_nonempty_slices"] == 2


def test_slice_means():
    assert slice_means({0: [1.0, 3.0], 1: []}) == {0: 2.0}   # 空切片被过滤


# --- 粒度判据：保持 / 增 / 减 / 边际 / 数据不足 ---

def test_assess_keep_when_within_much_smaller_than_across():
    by = {0: [0.1, 0.1], 1: [0.9, 0.9]}
    g = assess_granularity(by, n_clusters=32)
    assert g["verdict"] == "keep"
    assert g["within_pooled_std"] == 0.0
    assert g["across_std"] == pytest.approx(0.4)
    assert g["within_across_ratio"] == pytest.approx(0.0)


def test_assess_increase_when_within_dominates():
    by = {0: [0.0, 1.0], 1: [0.1, 0.7]}
    g = assess_granularity(by, n_clusters=32)
    assert g["verdict"] == "increase"
    assert g["within_across_ratio"] > 1.0


def test_assess_marginal_between_thresholds():
    by = {0: [0.0, 0.4], 1: [0.6, 1.0]}
    g = assess_granularity(by, n_clusters=32)
    assert g["verdict"] == "marginal"
    assert 0.5 < g["within_across_ratio"] <= 1.0


def test_assess_decrease_when_no_separation():
    by = {0: [0.5, 0.5], 1: [0.5, 0.5], 2: [0.5]}
    g = assess_granularity(by, n_clusters=32)
    assert g["verdict"] == "decrease"
    assert g["across_std"] == 0.0
    assert g["within_across_ratio"] is None


def test_assess_insufficient_with_fewer_than_two_slices():
    g = assess_granularity({0: [0.8, 0.9]}, n_clusters=32)
    assert g["verdict"] == "insufficient"
    assert g["n_nonempty_slices"] == 1


def test_assess_granularity_reports_metadata():
    by = {0: [0.1, 0.1], 1: [0.9, 0.9]}
    g = assess_granularity(by, n_clusters=16)
    assert g["n_clusters"] == 16
    assert g["n_nonempty_slices"] == 2
    assert g["total_n"] == 4
    assert isinstance(g["recommendation"], str) and g["recommendation"]