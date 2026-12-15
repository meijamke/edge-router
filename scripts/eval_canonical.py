"""T-13 完整评测（canonical 题集）：读 LLMRouterBench canonical_questions.json，
每题直连 llama.cpp 拿答案+logprobs，正则抽 "Answer: X" 判分，扫上云阈值 + 标定每切片 θ。

用法：python scripts/eval_canonical.py [canonical_json] [device] [datasets_csv]
  默认 canonical_json = D:/dsh_space/LLMRouterBench/results/canonical_questions.json
       device = jiuwen   datasets = arcc
"""
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.eval.harness import calibrate_threshold
from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs
from src.lianlian.ssh_ollama import warm

DEFAULT_CANONICAL = r"D:\dsh_space\LLMRouterBench\results\canonical_questions.json"


def extract_letter(content: str):
    """抽答案字母：先严格 "Answer: X"，回退到最后一个独立 A-D（MC 题常见书写方式）。"""
    m = re.findall(r"Answer:\s*([A-D])", content, flags=re.IGNORECASE)
    if m:
        return m[-1].upper()
    m2 = re.findall(r"\b([A-D])\b", content)
    return m2[-1].upper() if m2 else None


def extract_number(content: str):
    """抽最后一个数值（整数/小数），适配 gsm8k 数值题。返回字符串或 None。"""
    nums = re.findall(r"-?\d+(?:\.\d+)?", content)
    return nums[-1] if nums else None


def main():
    canonical = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CANONICAL
    device = sys.argv[2] if len(sys.argv) > 2 else "jiuwen"
    datasets = sys.argv[3].split(",") if len(sys.argv) > 3 else ["arcc"]

    all_qs = json.loads(open(canonical, encoding="utf-8").read())
    by_ds = defaultdict(list)
    for q in all_qs:
        by_ds[q["dataset_id"]].append(q)
    qs = [q for ds in datasets for q in by_ds[ds]]
    print(f"采样 {len(qs)} 题，数据集: {[(ds, len(by_ds[ds])) for ds in datasets]}")

    rows = []
    warm(device)   # 先加载模型（keep_alive=30m），否则 ollama 内部 llama.cpp 端口会消失
    for q in qs:
        content, probs, _ = send_chat_logprobs(device, q["prompt"], n_probs=2, max_tokens=512)
        if q["dataset_id"] == "gsm8k":
            ans = extract_number(content)               # 数值题
            correct = (ans == q["ground_truth"].strip()) if ans else False
        else:
            ans = extract_letter(content)               # MC 题
            correct = (ans == q["ground_truth"]) if ans else False
        rows.append({"ds": q["dataset_id"], "gt": q["ground_truth"], "ans": ans,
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

    by_ds2 = defaultdict(list)
    for r in rows:
        by_ds2[r["ds"]].append(r)
    print("\n各数据集 margin 均值 + 标定 θ:")
    for ds, rs in sorted(by_ds2.items()):
        mean_m = sum(r["margin"] for r in rs) / len(rs)
        theta, _ = calibrate_threshold([(r["margin"], r["correct"]) for r in rs], cost_weight=0.3)
        acc = sum(r["correct"] for r in rs) / len(rs)
        print(f"  {ds}: n={len(rs)} mean_margin={mean_m:.3f} baseline_acc={acc:.3f} 标定θ={theta}")


if __name__ == "__main__":
    main()