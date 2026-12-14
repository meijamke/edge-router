"""T-08 routeability 门禁 + 部署承诺的单测。"""
from src.routeability import audit, should_deploy


def test_complementary_models_routeable():
    evals = [{"a": 1 if i < 4 else 0, "b": 0 if i < 4 else 1} for i in range(8)]
    r = audit(evals, headroom_threshold=0.2)
    assert r.verdict == "routeable"
    assert r.headroom == 0.5 and r.beta == 0.0


def test_dominant_model_not_routeable():
    evals = [{"m1": 1, "m2": 0} for _ in range(20)]
    r = audit(evals, headroom_threshold=0.05)
    assert r.verdict == "not-routeable" and r.headroom == 0.0


def test_deploy_not_at_boundary():
    # headroom 0.07 略高于 threshold 0.05，但不足 margin 0.05 → 不在边界部署
    assert should_deploy(0.07, threshold=0.05, margin=0.05) is False
    assert should_deploy(0.12, threshold=0.05, margin=0.05) is True
