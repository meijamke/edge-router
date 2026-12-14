"""T-05 端云层决策的单测。"""
from src.cloud_gate import CloudGate


def test_decide_local_vs_cloud():
    g = CloudGate(c=0.0)   # 先关 K 修正，专注阈值 0.5
    assert g.decide(0.8, slice_id=0, k=1) == "local"   # 0.8 > 0.5
    assert g.decide(0.2, slice_id=0, k=1) == "cloud"   # 0.2 < 0.5


def test_threshold_increases_with_k():
    g = CloudGate(c=0.1)
    assert g.threshold(0, k=3) > g.threshold(0, k=1)


def test_aci_misroute_raises_threshold():
    g = CloudGate(alpha=0.1, eta=0.1, c=0.0)
    before = g.threshold(0, 1)
    g.update(0, is_misroute=True)
    assert g.threshold(0, 1) > before


def test_aci_no_misroute_lowers_threshold():
    g = CloudGate(alpha=0.1, eta=0.1, c=0.0)
    before = g.threshold(0, 1)
    for _ in range(10):
        g.update(0, is_misroute=False)
    assert g.threshold(0, 1) < before


def test_threshold_stays_in_bounds():
    g = CloudGate(alpha=0.1, eta=1.0, c=0.0)
    for _ in range(100):
        g.update(0, True)
    assert 0.0 <= g.threshold(0, 1) <= 1.0
