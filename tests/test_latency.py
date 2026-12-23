"""FO-2 时延 EMA 自校准模块的单测（纯状态、不进路由决策路径）。"""
import pytest

from src.latency import LatencyEMA


def test_first_sample_equals_initial_value():
    # 验收：首样本 ema == 该样本值
    ema = LatencyEMA()
    ema.record("d1", 0, 1.5)
    assert ema.ema("d1", 0) == 1.5


def test_constant_sequence_smooths_to_same_value():
    # 验收：序列 [1,1,1] 平滑后 ≈1（α 无关，逐值不变）
    ema = LatencyEMA(alpha=0.3)
    for _ in range(3):
        ema.record("d1", 0, 1.0)
    assert abs(ema.ema("d1", 0) - 1.0) < 1e-12


def test_ema_follows_exponential_weighting_formula():
    # 首样本 1.0，再记 2.0 → 0.3·2 + 0.7·1 = 1.3
    ema = LatencyEMA(alpha=0.3)
    ema.record("d1", 0, 1.0)
    ema.record("d1", 0, 2.0)
    assert abs(ema.ema("d1", 0) - 1.3) < 1e-12


def test_ema_converges_toward_recent_value():
    # α=0.5：10 → 5 → 2.5
    ema = LatencyEMA(alpha=0.5)
    ema.record("d1", 0, 10.0)
    ema.record("d1", 0, 0.0)
    ema.record("d1", 0, 0.0)
    assert abs(ema.ema("d1", 0) - 2.5) < 1e-12


def test_unrecorded_returns_zero():
    # 验收：空 / 未记录 → 0.0
    ema = LatencyEMA()
    assert ema.ema("d1", 0) == 0.0
    assert ema.ema("d1", 1) == 0.0
    assert ema.ema("d2", 0) == 0.0


def test_device_slice_two_dimensional_isolation():
    # 验收：d1/s0 与 d1/s1 互不影响（含跨设备）
    ema = LatencyEMA()
    ema.record("d1", 0, 2.0)
    ema.record("d1", 1, 3.0)
    ema.record("d2", 0, 4.0)
    assert ema.ema("d1", 0) == 2.0
    assert ema.ema("d1", 1) == 3.0
    assert ema.ema("d2", 0) == 4.0


def test_invalid_alpha_rejected():
    # α 必须满足 0 < α <= 1（越界配置直接报错，而非静默错误估计）
    with pytest.raises(ValueError):
        LatencyEMA(alpha=0.0)
    with pytest.raises(ValueError):
        LatencyEMA(alpha=1.5)


def test_alpha_one_tracks_latest_sample():
    # α=1 时 EMA 恒等于最新样本（边界合法）
    ema = LatencyEMA(alpha=1.0)
    ema.record("d1", 0, 1.0)
    ema.record("d1", 0, 5.0)
    assert ema.ema("d1", 0) == 5.0
