"""T-13 K-aware c 标定：同一题跑 K=1(jiuwen) vs K=2(jiuwen+synco)，测 max 置信度膨胀估 c。

原理（ADAPT）：K 个候选设备取 max 置信度会产生膨胀（order statistic），
上云阈值需按 c·logK 抬高。本脚本对同一题测单设备 margin vs 两设备 max margin，
用「膨胀量 / log2」粗估 c。这是离线初值估计，非 cloud_gate 在线 ACI 替代。

用法：python scripts/k_aware.py [n_questions]
"""
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs
from src.lianlian.ssh_ollama import warm

CANONICAL = r"D:\dsh_space\LLMRouterBench\results\canonical_questions.json"


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    qs = [q for q in json.loads(open(CANONICAL, encoding="utf-8").read())
          if q["dataset_id"] == "arcc"][:n]

    warm("jiuwen")
    warm("synco")
    m1s, m2s, maxs = [], [], []
    for q in qs:
        _, p1, _ = send_chat_logprobs("jiuwen", q["prompt"], max_tokens=256)
        m1 = margin_mean(extract_pairs(p1))
        _, p2, _ = send_chat_logprobs("synco", q["prompt"], max_tokens=256)
        m2 = margin_mean(extract_pairs(p2))
        m1s.append(m1)
        m2s.append(m2)
        maxs.append(max(m1, m2))

    mean1 = statistics.mean(m1s)
    mean2 = statistics.mean(m2s)
    meanmax = statistics.mean(maxs)
    infl = meanmax - min(mean1, mean2)
    c = infl / 0.6931   # log(2)

    print(f"n={n}")
    print(f"K=1 jiuwen  mean margin = {mean1:.4f}")
    print(f"K=1 synco   mean margin = {mean2:.4f}")
    print(f"K=2 max     mean margin = {meanmax:.4f}")
    print(f"max 膨胀量(相对较小单机) = {infl:.4f}")
    print(f"粗略 c ≈ 膨胀/log2 = {c:.4f}")


if __name__ == "__main__":
    main()