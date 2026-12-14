"""真值评测（T-13 最小演示）：题目集 + logprobs 置信度 + 判分 + 上云阈值扫描。

完整 c 标定需 LLMRouterBench 150 题 + 真机跑题；本脚本先用小题目集演示
「置信度阈值 θ ↔ 上云率(成本) ↔ 正确率」的取舍，验证 escalation 机制。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.eval.harness import judge
from src.lianlian.llama_cpp import extract_pairs, send_logprobs

# (prompt, ground_truth)：gt 是续写里应出现的子串
QUESTIONS = [
    ("The capital of France is", "Paris"),
    ("1+1=", "2"),
    ("2+2=", "4"),
    ("The largest planet in the solar system is", "Jupiter"),
    ("The chemical symbol for water is", "H2O"),
    ("The tallest mountain on Earth is", "Everest"),
    ("The author of the theory of relativity was", "Einstein"),
    ("The speed of light is approximately", "299"),
]


def margin_mean(pairs):
    if not pairs:
        return 0.0
    return sum(p1 - p2 for p1, p2 in pairs) / len(pairs)


def main():
    device = "jiuwen"
    rows = []
    for prompt, gt in QUESTIONS:
        content, probs, _ = send_logprobs(device, prompt, n_probs=2, num_predict=24)
        m = margin_mean(extract_pairs(probs))
        rows.append({"prompt": prompt, "margin": round(m, 4),
                     "correct": judge(content, gt, "lenient"), "content": content.strip()[:40]})

    n = len(rows)
    baseline_acc = sum(r["correct"] for r in rows) / n
    print(f"全部本端(baseline): accuracy={baseline_acc:.2f}")
    print("\n阈值扫描（confidence < θ → 上云，上云视为对、计成本）:")
    for theta in (0.5, 0.6, 0.7, 0.8):
        kept = [r for r in rows if r["margin"] >= theta]
        esc = [r for r in rows if r["margin"] < theta]
        acc = (sum(r["correct"] for r in kept) + len(esc)) / n
        print(f"  θ={theta}: 本端{len(kept)} 上云{len(esc)} "
              f"cost={len(esc)/n:.2f} accuracy={acc:.2f}")

    print("\n明细:")
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()