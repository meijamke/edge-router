"""端到端合成 demo 的单测：验证全链跑通 + 输出合理。"""
from src.demo import run_demo


def test_demo_runs_end_to_end():
    r = run_demo()
    # 三步决策：local jiuwen + offload synco + cloud
    assert "jiuwen" in r["device_ratio"]
    assert "synco" in r["device_ratio"]
    assert "cloud" in r["device_ratio"]
    # scorecard 含三方 + 5 基线（8 键），不再有手写占位数字
    assert set(r["scorecard"]) == {"新算法", "oracle", "PAIR",
                                   "本地全量", "全升级", "全最强设备",
                                   "Random", "固定阈值"}
    assert all(0.0 <= v <= 1.0 for v in r["scorecard"].values())
    # oracle 是每步任一候选可答对的上界：demo 三步里 step0/step1 各有一台答对 → 2/3
    assert abs(r["scorecard"]["oracle"] - 2 / 3) < 1e-9
    assert r["gap_to_oracle"] == r["scorecard"]["oracle"] - r["scorecard"]["新算法"]
