"""T-19 对比表 + 显著性的单测。"""
from src.compare import build_scorecard, gap_to_oracle, mcnemar_significant


def test_gap_to_oracle():
    assert abs(gap_to_oracle(0.7, 0.9) - 0.2) < 1e-9


def test_mcnemar_significant_when_new_wins_more():
    # 15 胜(new对base错) + 5 负(new错base对) + 10 一致
    new = [True] * 15 + [False] * 5 + [True] * 10
    base = [False] * 15 + [True] * 5 + [True] * 10
    assert mcnemar_significant(new, base) is True


def test_mcnemar_not_significant_when_balanced():
    new = [True] * 5 + [False] * 5
    base = [False] * 5 + [True] * 5
    assert mcnemar_significant(new, base) is False


def test_mcnemar_no_discordant_is_false():
    assert mcnemar_significant([True] * 10, [True] * 10) is False


def test_scorecard_includes_all():
    s = build_scorecard(0.75, 0.95, 0.70, {"本地全量": 0.5, "全升级": 0.9})
    assert (s["新算法"], s["oracle"], s["PAIR"], s["本地全量"]) == (0.75, 0.95, 0.70, 0.5)


def test_scorecard_pair_acc_keyword():
    # FO-3 拼写修正：参数名 paire_acc → pair_acc（关键词调用不改变语义接口）。
    s = build_scorecard(new_acc=0.8, oracle_acc=0.95, pair_acc=0.7, baselines={})
    assert s["PAIR"] == 0.7
