"""T-13 完整评测（canonical 题集）：读 LLMRouterBench canonical_questions.json，
每题直连 llama.cpp 拿答案+logprobs，正则抽 "Answer: X" 判分，扫上云阈值。

这是 T-13「c 标定」的评测骨架；跑全 150 题可拟合最优 θ/c。
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lianlian.llama_cpp import extract_pairs, send_logprobs

CANONICAL = r"D:\dsh_space\LLMRouterBench\results\canonical_questions.json"
N = 30   # 先跑前 30 题验证；全量改成 None


def margin_mean(pairs):
    if not pairs:
        return 0.0
    return sum(p1 - p2 for p1, p2 in pairs) / len(pairs)


def extract_letter(content: str):
    m = re.findall(r"Answer:\s*([A-D])", content, flags=re.IGNORECASE)
    return m[-1].upper() if m else None


def main():
    qs = json.loads(open(CANONICAL, encoding="utf-8").read())
    if N:
        qs = qs[:N]

    rows = []
    for q in qs:
        content, probs, _ = send_logprobs("jiuwen", q["prompt"], n_probs=2, num_predict=512)
        letter = extract_letter(content)
        correct = (letter == q["ground_truth"]) if letter else False
        rows.append({"ds": q["dataset_id"], "gt": q["ground_truth"], "ans": letter,
                     "correct": correct, "margin": round(margin_mean(extract_pairs(probs)), 4)})

    n = len(rows)
    answered = sum(1 for r in rows if r["ans"] is not None)
    base_acc = sum(r["correct"] for r in rows) / n
    print(f"共{n}题，抽出答案{answered}题，baseline accuracy={base_acc:.3f}\n")

    print("阈值扫描（margin<θ → 上云，上云视为对、计成本）:")
    for theta in (0.6, 0.7, 0.8, 0.85, 0.9):
        kept = [r for r in rows if r["margin"] >= theta]
        esc = [r for r in rows if r["margin"] < theta]
        acc = (sum(r["correct"] for r in kept) + len(esc)) / n
        print(f"  θ={theta}: 本端{len(kept)} 上云{len(esc)} cost={len(esc)/n:.2f} accuracy={acc:.3f}")

    # 按数据集看 margin 分布（域漂移）
    from collections import defaultdict
    by_ds = defaultdict(list)
    for r in rows:
        by_ds[r["ds"]].append(r["margin"])
    print("\n各数据集 margin 均值:")
    for ds, ms in sorted(by_ds.items()):
        print(f"  {ds}: n={len(ms)} mean_margin={sum(ms)/len(ms):.3f}")


if __name__ == "__main__":
    main()