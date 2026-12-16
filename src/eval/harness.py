"""真值评测 harness（调整 2）：判分 + 聚合 + 阈值标定，为 T-13 标定 / 评估铺路。

判分/聚合/标定是纯函数（可单测、复用 LLMRouterBench 的 exact/lenient 口径）；
真正「读题→route_step→send」的编排由 scripts/eval_canonical.py 在真机到位后跑。
"""
from __future__ import annotations

import math
import random
import statistics
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple


@dataclass
class Question:
    prompt: str
    ground_truth: str
    need: List[float]


def normalize(text: str, answer_type: str) -> str:
    """判分前统一归一化入口（A4a）：所有分支共用一套口径，不散落在单个数据集里。

    gt 与模型答案进入 judge / judge_numeric 之前都先经过本函数：
    - 一律 strip 前后空白（消除「gsm8k 有 strip、其它没有」这类分支差异）；
    - letter：转大写，大小写无关；
    - numeric：去千分位逗号与货币符（$／￥），统一数值字符串口径；
    - 其它类型显式抛错（不静默落到错误口径）。

    新增数据集无需重复写归一逻辑，按题目的 answer_type 传入即可。
    """
    text = text.strip()
    if answer_type == "letter":
        return text.upper()
    if answer_type == "numeric":
        for ch in (",", "$", "￥"):
            text = text.replace(ch, "")
        return text
    raise ValueError(f"未知 answer_type: {answer_type}")


def judge(answer: str, ground_truth: str, mode: str = "lenient") -> bool:
    """判分：exact=归一化全等；lenient=ground_truth 含于 answer（大写子串）。

    真值缺失（gt 空）返回 False，避免脏真值把 KPI 静默判成全对；非法 mode 抛错。
    answer 与 ground_truth 统一经 normalize(letter) 归一（单一入口，见 A4a），
    不再在各判分路径里各自 strip/lower。
    """
    a = normalize(answer, "letter")
    g = normalize(ground_truth, "letter")
    if not g:
        return False
    if mode == "exact":
        return a == g
    if mode == "lenient":
        return g in a
    raise ValueError(f"未知判分模式: {mode}")


def aggregate(decisions: List[Tuple[str, bool, float]]) -> Dict:
    """聚合：正确率 / 设备占比 / 平均真实时延。
    decisions = [(node, correct, seconds)]，cloud 的 correct 记 False、seconds 记 0。"""
    n = len(decisions)
    if n == 0:
        return {"accuracy": 0.0, "device_ratio": {}, "avg_seconds": 0.0}

    acc = sum(1 for _, c, _ in decisions if c) / n

    nodes = Counter(node for node, _, _ in decisions)
    ratio = {k: v / n for k, v in nodes.items()}

    real = [s for node, _, s in decisions if node != "cloud" and s > 0]
    avg_seconds = sum(real) / len(real) if real else 0.0

    return {"accuracy": acc, "device_ratio": ratio, "avg_seconds": avg_seconds}


def calibrate_threshold(margin_correct: List[Tuple[float, bool]], cost_weight: float = 1.0) -> Tuple[float, float]:
    """扫 θ 选一个切片的最优上云阈值（T-13 c 标定）。

    rows = [(margin, correct)]；对每个候选 θ：margin<θ 上云（视为对、计成本）。
    目标 = 准确率 − cost_weight×上云率，返回 (best_theta, best_score)。
    对每个切片独立跑一遍，即为 base(slice)。

    注意：这是**离线初值标定**，不是 cloud_gate 在线 ACI 的替代；单数据集实测的 θ
    不能固化为全局常量（方案 §9 明确「无固定设备集标定」）。
    """
    thetas = [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]
    n = len(margin_correct)
    if n == 0:
        return 0.5, 0.0

    margins = sorted(m for m, _ in margin_correct)
    best_theta, best_score = 0.5, -1.0
    for theta in thetas:
        esc = bisect_left(margins, theta)           # margin < θ → 上云
        acc_local = sum(c for m, c in margin_correct if m >= theta)
        acc = (acc_local + esc) / n                 # 上云视为对
        score = acc - cost_weight * (esc / n)
        if score > best_score:
            best_theta, best_score = theta, score
    return best_theta, best_score


def bootstrap_max(margins: List[float], k: int, n_boot: int = 1000, seed: int = 0) -> List[float]:
    """单机 margin 自举出「K 台独立取 max」的 margin 分布（同源、不含设备异质）。

    每次自举：从 margins 有放回抽 k 个、取 max，模拟「K 台同分布设备各自独立采样、取最高置信度」
    的随机撑高效应（对应 cloud_gate 的 c·logK 修正）。固定 seed 保证可复现；空输入或 k≤1 返回 []。

    注意：这是 A4b 落地载体给的**基线口径**（均值膨胀）；B1/B2 将改为「阈值作用分位点对齐 + 配对同源」。
    """
    if not margins or k <= 1:
        return []
    rng = random.Random(seed)
    n = len(margins)
    return [max(margins[rng.randrange(n)] for _ in range(k)) for _ in range(n_boot)]


def estimate_c(margins_one: List[float], margins_k: List[float], k: int) -> float:
    """K-aware 基线估 c：c = (mean(margins_k) − mean(margins_one)) / log(k)。

    margins_one = K=1 单机 margin；margins_k = 「K 台取 max」的 margin（见 bootstrap_max）。
    k≤1 或任一样本为空返回 0（K=1 时 c·logK 修正应为 0）。

    基线用**均值差**量 c；B1 将改为分位点对齐、B2 改为配对同源，B3 把关后才会改 CloudGate 默认 c=0.1。
    """
    if k <= 1 or not margins_one or not margins_k:
        return 0.0
    return (statistics.fmean(margins_k) - statistics.fmean(margins_one)) / math.log(k)
