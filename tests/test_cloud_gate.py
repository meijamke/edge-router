"""T-05 端云层决策的单测。"""
from src.cloud_gate import CloudGate


def test_decide_local_vs_cloud():
    g = CloudGate()
    assert g.decide(0.8, slice_id=0) == "local"   # 0.8 > 0.5
    assert g.decide(0.2, slice_id=0) == "cloud"   # 0.2 < 0.5


def test_threshold_is_base_only_no_k_term():
    # 单机路径阈值 = 该切片 ACI base，不含任何 K 修正项（B4：c·logK 已移除）
    g = CloudGate()
    assert g.threshold(0) == 0.5          # ACI 初始值
    g.update(0, is_misroute=True)
    assert g.threshold(0) > 0.5           # ACI 收紧后升高
    assert g.threshold(1) == 0.5          # 不同切片的 base 互相独立


def test_aci_misroute_raises_threshold():
    g = CloudGate(alpha=0.1, eta=0.1)
    before = g.threshold(0)
    g.update(0, is_misroute=True)
    assert g.threshold(0) > before


def test_aci_no_misroute_lowers_threshold():
    g = CloudGate(alpha=0.1, eta=0.1)
    before = g.threshold(0)
    for _ in range(10):
        g.update(0, is_misroute=False)
    assert g.threshold(0) < before


def test_threshold_stays_in_bounds():
    g = CloudGate(alpha=0.1, eta=1.0)
    for _ in range(100):
        g.update(0, True)
    assert 0.0 <= g.threshold(0) <= 1.0
