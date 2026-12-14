"""routeability 门禁 + 部署承诺边际（T-08）。

来源：
    - RouteabilityBench(2611.34825)：先证「路由值得做」——headroom 太小就别路由。
    - MARC(2611.20417)：审计通过 ≠ 部署兑现——最便宜的审计可行路由器在 32% 部署中违约，
      因此「部署承诺」要留保守边际，不在审计边界上部署。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class RouteabilityReport:
    n_queries: int
    models: List[str]
    single_best_acc: float   # 最好的单模型
    oracle_acc: float        # 每 query 任一模型对（=1−β）
    beta: float              # 共同失败率
    headroom: float          # oracle − single_best（可被路由拿到的最大增益）
    verdict: str             # routeable / not-routeable


def audit(evals: List[Dict[str, int]], headroom_threshold: float = 0.05) -> RouteabilityReport:
    """evals = [{model_id: 0/1}]。headroom = oracle − single_best，低于阈值判负。"""
    models = list(evals[0].keys())
    n = len(evals)
    best_model = max(models, key=lambda m: sum(e[m] for e in evals))
    single_best_acc = sum(e[best_model] for e in evals) / n

    oracle_correct = sum(1 for e in evals if any(e[m] for m in models))
    oracle_acc = oracle_correct / n

    beta = 1 - oracle_acc
    headroom = oracle_acc - single_best_acc
    verdict = "routeable" if headroom >= headroom_threshold else "not-routeable"

    return RouteabilityReport(n_queries=n, models=models,
                              single_best_acc=single_best_acc,
                              oracle_acc=oracle_acc, beta=beta,
                              headroom=headroom, verdict=verdict)


def should_deploy(headroom: float, threshold: float, margin: float) -> bool:
    """部署承诺（MARC）：只在 headroom ≥ threshold+margin 时部署，不在审计边界上。"""
    return headroom >= threshold + margin
