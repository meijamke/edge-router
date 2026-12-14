"""T-13 完整评测（canonical 题集）：读 LLMRouterBench canonical_questions.json，
每题直连 llama.cpp 拿答案+logprobs，正则抽 "Answer: X" 判分，扫上云阈值。

这是 T-13「c 标定」的评测骨架；跑全 150 题可拟合最优 θ/c。
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lianlian.llama_cpp import extract_pairs, send_chat_logprobs
from src.lianlian.ssh_ollama import warm

CANONICAL = r"D:\dsh_space\LLMRouterBench\results\canonical_questions.json"
PER_DATASET = 20   # 每个数据集均匀取 N 题，跨数据集采样


def margin_mean(pairs):
    if not pairs:
        return 0.0
    return sum(p1 - p2 for p1, p2 in pairs) / len(pairs)


def extract_letter(content: str):
    """抽答案字母：先严格 "Answer: X"，回退到最后一个独立 A-D（MC 题常见书写方式）。"""
    m = re.findall(r"Answer:\s*([A-D])", content, flags=re.IGNORECASE)
    if m:
        return m[-1].upper()
    m2 = re.findall(r"\b([A-D])\b", content)
    return m2[-1].upper() if m2 else None


def main():
    all_qs = json.loads(open(CANONICAL, encoding="utf-8").read())
    from collections import defaultdict, OrderedDict
    by_ds = defaultdict(list)
    for q in all_qs:
        by_ds[q["dataset_id"]].append(q)
    # 均匀采样，保持数据集顺序
    qs = []
    for ds in by_ds:
        qs.extend(by_ds[ds][:PER_DATASET])
    print(f"采样 {len(qs)} 题，覆盖数据集: {[(ds, len(by_ds[ds])) for ds in by_ds]}")

    rows = []
    warm("jiuwen")   # 先加载模型（keep_alive=30m），否则 ollama 内部 llama.cpp 端口会消失
    for q in qs:
        content, probs, _ = send_chat_logprobs("jiuwen", q["prompt"], n_probs=2, max_tokens=512)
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