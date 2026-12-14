"""对比表（T-19）：新算法 vs oracle vs PAIR vs baselines + 显著性。

P1/P2（有 oracle）：正确率 + Gap-to-oracle = oracle − 新算法。
H（无 oracle）：正确率/wall/设备占比 两方（新算法 vs PAIR），oracle 后补。
显著性：配对 McNemar（连续性校正）——吸收 LLMRouterBench「很多路由器不显著优于简单基线」
的教训：评估必须报显著性，不能只看绝对数。
"""
from __future__ import annotations

from typing import Dict, List


def gap_to_oracle(new_acc: float, oracle_acc: float) -> float:
    """oracle − 新算法 = 可改进空间（Gap-to-oracle）。"""
    return oracle_acc - new_acc


def mcnemar_significant(new: List[bool], baseline: List[bool],
                        alpha: float = 0.05) -> bool:
    """配对 McNemar（连续性校正）：只在两者结论不同的 query 上统计；新算法赢得多且显著 → True。"""
    b = c = 0
    for n_, bl in zip(new, baseline):
        if n_ and not bl:
            b += 1     # 新对、基线错
        elif bl and not n_:
            c += 1     # 新错、基线对
    if b + c == 0:
        return False  # 无 discordant 对，无法判显著
    chi2 = (abs(b - c) - 1) ** 2 / (b + c)
    crit = 3.841 if alpha >= 0.05 else 6.635   # χ²(1) 临界值
    return b > c and chi2 > crit


def build_scorecard(new_acc: float, oracle_acc: float, paire_acc: float,
                    baselines: Dict[str, float]) -> Dict[str, float]:
    """汇总成对比表（键=路由器名，值=正确率）。"""
    return {"新算法": new_acc, "oracle": oracle_acc, "PAIR": paire_acc, **baselines}
