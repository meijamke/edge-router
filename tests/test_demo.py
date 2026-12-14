"""端到端合成 demo 的单测：验证全链跑通 + 输出合理。"""
from src.demo import run_demo


def test_demo_runs_end_to_end():
    r = run_demo()
    # 三步决策：local jiuwen + offload synco + cloud
    assert "jiuwen" in r["device_ratio"]
    assert "synco" in r["device_ratio"]
    assert "cloud" in r["device_ratio"]
    # scorecard 含三方 + 基线
    assert r["scorecard"]["新算法"] == 0.75 and r["scorecard"]["oracle"] == 0.92
    assert r["gap_to_oracle"] > 0
