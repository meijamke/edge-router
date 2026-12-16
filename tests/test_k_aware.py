"""A4b k_aware.py 参数化 + c 估计基线纯函数的单测（B2 配对同源 + B1 分位对齐阈值 θ）。"""
import math

import pytest

from scripts.k_aware import (
    DEFAULT_CANONICAL,
    DEFAULT_OUT,
    REPO_ROOT,
    build_parser,
    build_result,
    parse_datasets,
    resolve,
)
from src.eval.harness import (
    bootstrap_max,
    escalation_quantile,
    estimate_c,
    estimate_c_ci,
    quantile,
)


def test_estimate_c_empty_and_k1():
    assert estimate_c([], 2) == 0.0
    assert estimate_c([0.5], 1) == 0.0   # K=1 时 c·logK 修正应为 0
    assert estimate_c([0.5], 1, theta=0.8) == 0.0   # θ 路径下 K=1 同样为 0


def test_estimate_c_ci_empty_and_k1():
    # 无样本 / K=1 时 c 恒为 0，CI 也恒为 [0, 0]
    assert estimate_c_ci([], 2) == {
        "point": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 0, "n_boot": 1000, "ci": 0.95,
    }
    r = estimate_c_ci([0.5], 1)
    assert r["point"] == r["ci_low"] == r["ci_high"] == 0.0


def test_estimate_c_ci_point_matches_estimate_c():
    # CI 的点估计与 estimate_c 完全一致（同一口径、同一 seed）
    margins = [0.4 + 0.5 * i / 39 for i in range(40)]
    r = estimate_c_ci(margins, 2, q=0.9, n_boot=200, seed=0)
    assert r["point"] == estimate_c(margins, 2, q=0.9, n_boot=200, seed=0)


def test_estimate_c_ci_deterministic_and_contains_point():
    # 固定 seed 可复现；百分位 CI 下界 ≤ 点估计 ≤ 上界，且区间非退化（有宽度）
    margins = [0.4 + 0.5 * i / 39 for i in range(40)]
    a = estimate_c_ci(margins, 2, q=0.9, n_boot=200, seed=0)
    b = estimate_c_ci(margins, 2, q=0.9, n_boot=200, seed=0)
    assert a == b
    assert a["ci_low"] <= a["point"] <= a["ci_high"]
    assert a["ci_high"] > a["ci_low"]


def test_estimate_c_ci_theta_path_contains_point():
    # θ 路径同样给出含点估计的区间
    margins = [0.4 + 0.5 * i / 39 for i in range(40)]
    r = estimate_c_ci(margins, 2, theta=0.7, n_boot=200, seed=3)
    assert r["ci_low"] <= r["point"] <= r["ci_high"]
    assert r["ci_high"] > r["ci_low"]


def test_estimate_c_ci_constant_sample_zero_width():
    # 全同 margin：任何重抽样都得到同一分布 → c 恒 0、CI 宽度为 0
    r = estimate_c_ci([0.7] * 40, 2, q=0.9, n_boot=200, seed=0)
    assert r["point"] == r["ci_low"] == r["ci_high"] == 0.0


def test_estimate_c_ci_narrows_with_more_data():
    # n 越大 CI 越窄（样本不确定性下降）；用同一分布、更多样本时区间宽度应收紧
    small = [0.4 + 0.5 * i / 39 for i in range(40)]
    big = [0.4 + 0.5 * i / 299 for i in range(300)]
    w_small = estimate_c_ci(small, 2, q=0.9, n_boot=200, seed=0)["ci_high"] \
        - estimate_c_ci(small, 2, q=0.9, n_boot=200, seed=0)["ci_low"]
    w_big = estimate_c_ci(big, 2, q=0.9, n_boot=200, seed=0)["ci_high"] \
        - estimate_c_ci(big, 2, q=0.9, n_boot=200, seed=0)["ci_low"]
    assert w_big < w_small


def test_build_result_ci_and_coverage():
    # 多数据集：输出含 c 点估计 + CI + 数据集覆盖（n 与数据集清单），且不改默认 c
    rows = ([(0.7 + 0.01 * i, "arcc", "A") for i in range(20)]
            + [(0.6 + 0.01 * i, "gsm8k", "42") for i in range(30)])
    r = build_result(rows, "jiuwen", ["arcc", "gsm8k"], k=2, q=0.9, ci=0.95)

    # 池化 c 点估计 = estimate_c_ci 对全部 margin 的点估计
    margins = [m for m, _, _ in rows]
    pooled = estimate_c_ci(margins, 2, q=0.9, ci=0.95)
    assert r["c"] == round(pooled["point"], 6)
    assert r["ci_low"] == round(pooled["ci_low"], 6)
    assert r["ci_high"] == round(pooled["ci_high"], 6)

    # 数据集覆盖：每个数据集一个条目，含 n + c + CI
    assert r["coverage"]["datasets"] == ["arcc", "gsm8k"]
    assert r["coverage"]["n_per_dataset"] == {"arcc": 20, "gsm8k": 30}
    assert r["coverage"]["n_total"] == 50
    assert set(r["per_dataset"]) == {"arcc", "gsm8k"}
    for ds, n in (("arcc", 20), ("gsm8k", 30)):
        assert r["per_dataset"][ds]["n"] == n
        assert r["per_dataset"][ds]["ci_low"] <= r["per_dataset"][ds]["c"] <= r["per_dataset"][ds]["ci_high"]

    # B3 门禁：不改默认 c
    assert r["default_c_unchanged"] is True
    assert "default_c_unchanged" in r and "human_review_gate" in r


def test_escalation_quantile_matches_theta_operating_point():
    # P(margin<θ) 严格小于口径：与 cloud_gate「margin<θ → 上云」一致
    margins = [0.4, 0.5, 0.6, 0.7, 0.8]
    assert escalation_quantile(margins, 0.65) == pytest.approx(0.6)   # 3/5 严格小于
    assert escalation_quantile(margins, 0.4) == pytest.approx(0.0)    # 边界：等于不算小于
    assert escalation_quantile(margins, 0.81) == pytest.approx(1.0)   # 全小于
    assert escalation_quantile([], 0.5) == 0.0                        # 空样本


def test_estimate_c_theta_path_reverses_theta_k():
    # θ 路径 = 反推 θ(K)：q_θ=P(margin<θ)，θ(K)=Q_{q_θ}(margins_k)，c=(θ(K)−θ)/log k
    margins = [0.1, 0.3, 0.5, 0.7, 0.9]
    theta = 0.5
    q_theta = escalation_quantile(margins, theta)          # 2/5 = 0.4
    margins_k = bootstrap_max(margins, 2, n_boot=500, seed=3)
    expected = (quantile(margins_k, q_theta) - theta) / math.log(2)
    assert estimate_c(margins, 2, theta=theta, n_boot=500, seed=3) == pytest.approx(expected, abs=1e-12)
    assert estimate_c(margins, 2, theta=theta, n_boot=500, seed=3) > 0.0   # max-of-K 抬高阈值


def test_estimate_c_theta_path_ignores_location_shift():
    # θ 路径同样隔离设备异质：margin 与 θ 同平移，估出的 c 不变
    device_a = [0.5, 0.625, 0.75, 0.875, 1.0]
    device_b = [x + 0.5 for x in device_a]
    c_a = estimate_c(device_a, 3, theta=0.8, n_boot=500, seed=7)
    c_b = estimate_c(device_b, 3, theta=1.3, n_boot=500, seed=7)
    assert c_a == pytest.approx(c_b, abs=1e-12)


def test_estimate_c_paired_same_source_positive():
    # 同一设备 K=1 样本；K=K 自举取 max 撑高高分位 → 纯 K 效应给出正 c
    margins = [0.4, 0.5, 0.6, 0.7, 0.8]
    assert estimate_c(margins, 3) > 0.0


def test_estimate_c_ignores_device_location_shift():
    # 基线不含设备异质项：两台设备基线水平不同（仅位置平移）但形状相同 → 估出相同 c
    # （同一 seed 下自举抽到的样本索引一致，max 与分位都对平移等变）
    device_a = [0.5, 0.625, 0.75, 0.875, 1.0]
    device_b = [x + 0.5 for x in device_a]
    c_a = estimate_c(device_a, 3, q=0.8, n_boot=500, seed=7)
    c_b = estimate_c(device_b, 3, q=0.8, n_boot=500, seed=7)
    assert c_a == pytest.approx(c_b, abs=1e-12)


def test_quantile_linear_interpolation():
    # 线性插值分位数：中位数与端点
    assert quantile([0.0, 0.5, 1.0], 0.5) == pytest.approx(0.5)
    assert quantile([0.0, 0.5, 1.0], 0.0) == pytest.approx(0.0)
    assert quantile([0.0, 0.5, 1.0], 1.0) == pytest.approx(1.0)
    assert quantile([0.0, 0.5, 1.0], 0.25) == pytest.approx(0.25)


def test_bootstrap_max_empty_or_k1():
    assert bootstrap_max([], 2) == []
    assert bootstrap_max([0.5], 1) == []


def test_bootstrap_max_deterministic_and_bounded():
    margins = [0.2, 0.4, 0.6, 0.8]
    a = bootstrap_max(margins, 3, n_boot=200, seed=7)
    b = bootstrap_max(margins, 3, n_boot=200, seed=7)
    assert a == b                       # 固定 seed 可复现
    assert len(a) == 200
    assert all(min(margins) <= x <= max(margins) for x in a)   # 有界


def test_parser_defaults():
    args = build_parser().parse_args([])
    assert args.device == "jiuwen"
    assert args.datasets == "arcc"
    assert args.canonical == str(DEFAULT_CANONICAL)
    assert args.out == str(DEFAULT_OUT)
    assert args.theta is None       # 未给 θ → 走显式分位 q 路径
    assert args.q == 0.9            # 默认高分位尾部
    assert args.ci == 0.95          # 默认 95% bootstrap CI


def test_parser_overrides():
    args = build_parser().parse_args([
        "--canonical", "data/c.json", "--device", "synco",
        "--datasets", "arcc,gsm8k", "--out", "results/out.json",
        "--theta", "0.85", "--q", "0.8", "--ci", "0.9",
    ])
    assert args.canonical == "data/c.json"
    assert args.device == "synco"
    assert args.datasets == "arcc,gsm8k"
    assert args.out == "results/out.json"
    assert args.theta == 0.85
    assert args.q == 0.8
    assert args.ci == 0.9


def test_parse_datasets():
    assert parse_datasets("arcc") == ["arcc"]
    assert parse_datasets("arcc, gsm8k ,math500") == ["arcc", "gsm8k", "math500"]
    assert parse_datasets("") == []


def test_resolve_relative_and_absolute():
    # 相对路径按仓库根解析（无机器相关绝对路径）
    assert resolve("results/foo.json") == (REPO_ROOT / "results" / "foo.json").resolve()
    # 绝对路径原样返回
    abs_p = (REPO_ROOT / "abs" / "x.json").resolve()
    assert resolve(str(abs_p)) == abs_p
