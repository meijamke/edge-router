"""T-04 Wilson 下界自校准模块的单测。"""
from src.wilson import SliceStats, wilson_lb


def test_wilson_lb_zero_trials_conservative():
    assert wilson_lb(0, 0) == 0.0


def test_wilson_lb_below_mean_when_small():
    # 4/5 = 0.8 均值，但 n 小 → 下界 < 0.8（保守）
    assert wilson_lb(4, 5) < 0.8


def test_wilson_lb_converges_to_rate():
    # 160/200 = 0.8，n 大 → 下界接近真实率
    assert 0.7 < wilson_lb(160, 200) < 0.8


def test_wilson_lb_monotonic_in_trials():
    # 同成功率 0.8，样本越多下界越高（收敛方向）
    assert wilson_lb(4, 5) < wilson_lb(40, 50) < wilson_lb(160, 200)


def test_slice_stats_record_and_query():
    s = SliceStats()
    s.record(3, True)
    s.record(3, False)
    assert s.wilson_lb(3) == wilson_lb(1, 2)
    assert s.wilson_lb(999) == 0.0   # 未记录切片 = 0 trials → 0
