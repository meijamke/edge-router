"""A4b k_aware.py 参数化 + c 估计基线纯函数的单测。"""
import math

from scripts.k_aware import (
    DEFAULT_CANONICAL,
    DEFAULT_OUT,
    REPO_ROOT,
    build_parser,
    parse_datasets,
    resolve,
)
from src.eval.harness import bootstrap_max, estimate_c


def test_estimate_c_empty_and_k1():
    assert estimate_c([], [], 2) == 0.0
    assert estimate_c([0.5], [0.6], 1) == 0.0   # K=1 时 c·logK 修正应为 0


def test_estimate_c_mean_diff_baseline():
    # c = (mean(margins_k) - mean(margins_one)) / log(k)
    margins_one = [0.5, 0.5]
    margins_k = [0.7, 0.7]
    expected = (0.7 - 0.5) / math.log(2)
    assert abs(estimate_c(margins_one, margins_k, 2) - expected) < 1e-9


def test_estimate_c_positive_when_k_inflates():
    margins_one = [0.4, 0.5, 0.6]
    margins_k = [0.6, 0.7, 0.8]
    assert estimate_c(margins_one, margins_k, 3) > 0.0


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


def test_parser_overrides():
    args = build_parser().parse_args([
        "--canonical", "data/c.json", "--device", "synco",
        "--datasets", "arcc,gsm8k", "--out", "results/out.json",
    ])
    assert args.canonical == "data/c.json"
    assert args.device == "synco"
    assert args.datasets == "arcc,gsm8k"
    assert args.out == "results/out.json"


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
