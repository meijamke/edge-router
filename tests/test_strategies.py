"""FO-3 评估策略（oracle + 5 baseline）单测：策略产出 device_log + 正确率口径。"""
import pytest

from src.async_adapter import Step
from src.compare import mcnemar_significant
from src.eval.strategies import (EvalStep, baseline_accuracies, escalate_all,
                                 fixed_confidence_theta, locals_all,
                                 new_algorithm, oracle_policy, random_policy,
                                 strongest_device)
from src.orchestrator import RoutingDecision
from src.plane.management import DeviceInfo

SELF = DeviceInfo("jiuwen", "jiuwen", [7] * 8, "qwen")
CAND = [
    DeviceInfo("synco", "synco", [5] * 8, "qwen"),
    DeviceInfo("admin", "admin", [3] * 8, "llama"),
]
# 三步真值：step0 只有本机对；step1 synco 对；step2 全池错、只有 cloud 对。
CORRECT = [
    {"jiuwen": True, "synco": False, "admin": False, "cloud": True},
    {"jiuwen": False, "synco": True, "admin": False, "cloud": True},
    {"jiuwen": False, "synco": False, "admin": False, "cloud": True},
]


def _steps():
    base = [
        Step("r", 1, [3] * 8, "a", 0.8, 0.1),
        Step("r", 2, [5] * 8, "b", 0.8, 0.9),
        Step("r", 3, [8] * 8, "c", 0.1, 0.9),
    ]
    return [EvalStep(step=s, correct=c) for s, c in zip(base, CORRECT)]


def test_locals_all_always_self():
    res = locals_all(SELF, CAND, _steps())
    assert [r.node for r in res.log] == ["jiuwen"] * 3
    # 只有 step0 本机对 → 正确率 1/3
    assert res.correct == [True, False, False]
    assert abs(res.accuracy() - 1 / 3) < 1e-9


def test_escalate_all_always_cloud():
    res = escalate_all(SELF, CAND, _steps())
    assert [r.node for r in res.log] == ["cloud"] * 3
    # 三步 cloud 真值都对 → 正确率 1.0
    assert res.correct == [True, True, True]
    assert res.accuracy() == 1.0


def test_escalate_all_missing_cloud_true_value_counts_false():
    steps = [EvalStep(step=Step("r", 1, [3] * 8, "a", 0.8, 0.1), correct={})]
    assert escalate_all(SELF, CAND, steps).correct == [False]


def test_strongest_device_always_max_capability():
    res = strongest_device(SELF, CAND, _steps())
    assert [r.node for r in res.log] == ["jiuwen"] * 3  # 本机 [7] 最强
    assert res.correct == [True, False, False]
    assert abs(res.accuracy() - 1 / 3) < 1e-9


def test_strongest_device_picks_candidate_when_stronger():
    strong = [DeviceInfo("big", "big", [9] * 8, "qwen")]
    res = strongest_device(SELF, strong, _steps())
    assert [r.node for r in res.log] == ["big"] * 3


def test_random_policy_node_in_pool_and_seeded_deterministic():
    steps = _steps()
    pool = {SELF.device_id, *(c.device_id for c in CAND)}
    res = random_policy(SELF, CAND, steps, seed=42)
    assert all(r.node in pool for r in res.log)
    # 同 seed 可复现
    again = random_policy(SELF, CAND, steps, seed=42)
    assert [r.node for r in res.log] == [r.node for r in again.log]


def test_fixed_confidence_theta_segments_by_threshold():
    # confidence 序列 [0.8, 0.8, 0.1]，θ=0.5 → [self, self, cloud]
    res = fixed_confidence_theta(SELF, CAND, _steps(), theta=0.5)
    assert [r.node for r in res.log] == ["jiuwen", "jiuwen", "cloud"]
    assert res.correct == [True, False, True]  # cloud 恒对（真值标注）
    assert abs(res.accuracy() - 2 / 3) < 1e-9


def test_oracle_accuracy_equals_any_pool_correct_ratio():
    res = oracle_policy(SELF, CAND, _steps())
    # step0 jiuwen 对、step1 synco 对、step2 池内全错 → 2/3
    assert res.correct == [True, True, False]
    assert abs(res.accuracy() - 2 / 3) < 1e-9
    # device_log 示意：能答对时路由到答对设备，否则回本机
    assert [r.node for r in res.log] == ["jiuwen", "synco", "jiuwen"]


def test_oracle_is_model_level_any_correct_independent():
    # 与 routeability 的「模型级 any-correct」不同：这里按步、按设备池重定义。
    # 全池答对即对；池内一台对即对；池内全错即便 cloud 对也算错。
    steps = [
        EvalStep(step=Step("r", 1, [1] * 8, "x", 0.5, 0.5),
                 correct={"jiuwen": True, "cloud": False}),
        EvalStep(step=Step("r", 2, [1] * 8, "y", 0.5, 0.5),
                 correct={"synco": True, "cloud": True}),
        EvalStep(step=Step("r", 3, [1] * 8, "z", 0.5, 0.5),
                 correct={"cloud": True}),
    ]
    res = oracle_policy(SELF, CAND, steps)
    assert res.correct == [True, True, False]


def test_baseline_accuracies_has_five_keys():
    accs = baseline_accuracies(SELF, CAND, _steps(), theta=0.5, random_seed=0)
    assert set(accs) == {"本地全量", "全升级", "全最强设备", "Random", "固定阈值"}
    # 数值都在 [0,1]
    assert all(0.0 <= v <= 1.0 for v in accs.values())
    assert accs["本地全量"] == pytest.approx(1 / 3)
    assert accs["全升级"] == pytest.approx(1.0)


def test_empty_steps_accuracy_zero():
    assert oracle_policy(SELF, CAND, []).accuracy() == 0.0
    assert locals_all(SELF, CAND, []).accuracy() == 0.0
    assert baseline_accuracies(SELF, CAND, [], theta=0.5)["本地全量"] == 0.0


class _MockRouter:
    """按预录的 (role, turn) 序列逐索引返回 node，验证 new_algorithm 的装配口径。"""

    def __init__(self, nodes):
        self._nodes = nodes

    def route_step(self, need, self_device, context, candidates, confidence, difficulty):
        return RoutingDecision("local", self._nodes.pop(0), "cache", 0)


def test_new_algorithm_wires_run_bench_and_mcnemar_significance():
    # 真值：cloud 恒对；本机 jiuwen 在 i<20 错、i>=20 对。
    # 新算法：i<15 上云(对)、15<=i<20 本机(错)、i>=20 本机(对) → 15 胜 + 5 负 + 10 一致。
    n = 30
    nodes, jiuwen_correct = [], []
    for i in range(n):
        if i < 15:
            nodes.append("cloud")           # 新上云、云对；本机错 → 新胜
            jiuwen_correct.append(False)
        elif i < 20:
            nodes.append("jiuwen")          # 新本机、本机错 → 新负
            jiuwen_correct.append(False)
        else:
            nodes.append("jiuwen")          # 一致对
            jiuwen_correct.append(True)
    steps = [EvalStep(step=Step("r", i, [3] * 8, f"p{i}", 0.8, 0.1),
                      correct={"cloud": True, "jiuwen": jiuwen_correct[i]})
             for i in range(n)]
    res = new_algorithm(_MockRouter(list(nodes)), SELF, CAND, steps)
    # 新算法正确率 = 15(上云对)+10(本机对)=25/30
    assert sum(res.correct) == 25
    assert abs(res.accuracy() - 25 / 30) < 1e-9
    # 本地全量基线：恒本机 → 10/30；新算法 15 胜 5 负 → McNemar 显著更优
    base = locals_all(SELF, CAND, steps).correct
    assert sum(base) == 10
    assert mcnemar_significant(res.correct, base) is True
