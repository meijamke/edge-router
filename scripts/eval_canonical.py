"""T-13 完整评测（canonical 题集）：读 LLMRouterBench canonical_questions.json，
每题直连 llama.cpp 拿答案+logprobs，按题目 answer_type 分派判分（numeric/letter/expression），
未判分显式计数并打印，扫上云阈值 + 标定每切片 θ。

用法：python scripts/eval_canonical.py [canonical_json] [device] [datasets_csv]
  默认 canonical_json = <repo_root>/results/canonical_questions.json（相对仓库根，pathlib 解析）
       device = jiuwen   datasets = arcc
"""
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.eval.harness import calibrate_threshold, extract_number, infer_answer_type, judge_by_type
from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs
from src.lianlian.ssh_ollama import warm

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CANONICAL = REPO_ROOT / "results" / "canonical_questions.json"


def extract_letter(content: str):
    """抽答案字母：先严格 "Answer: X"，回退到最后一个独立 A-D（MC 题常见书写方式）。"""
    m = re.findall(r"Answer:\s*([A-D])", content, flags=re.IGNORECASE)
    if m:
        return m[-1].upper()
    m2 = re.findall(r"\b([A-D])\b", content)
    return m2[-1].upper() if m2 else None


def grade_one(content: str, q: dict, atype: str) -> Optional[bool]:
    """按题类型取「作答」并判分（A3 分派）：numeric 先抽数值，letter 抽 A-D，expression 用原文归一比较。

    抽不出作答（数值题无数 / 字母题无 A-D）或判不了（真值空 / 类型不明）返回 None → 计入「未判分」，
    不静默当错。
    """
    if atype == "numeric":
        value = extract_number(content)
        if value is None:
            return None
        return judge_by_type(str(value), q["ground_truth"], "numeric")
    if atype == "expression":
        return judge_by_type(content, q["ground_truth"], "expression")
    letter = extract_letter(content)
    if letter is None:
        return None
    return judge_by_type(letter, q["ground_truth"], "letter")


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
        atype = q.get("answer_type") or infer_answer_type(q["ground_truth"])
        verdict = grade_one(content, q, atype)
        rows.append({"ds": q["dataset_id"], "gt": q["ground_truth"], "answer_type": atype,
                     "correct": verdict, "margin": round(margin_mean(extract_pairs(probs)), 4)})

    n = len(rows)
    graded = [r for r in rows if r["correct"] is not None]
    ungraded = n - len(graded)
    base_acc = (sum(r["correct"] for r in graded) / len(graded)) if graded else 0.0
    print(f"共{n}题，已判分{len(graded)}题，baseline accuracy={base_acc:.3f}")
    if ungraded:
        print(f"未判分 {ungraded} 题，占 {ungraded/n:.1%}")
    print()

    print("阈值扫描（margin<θ → 上云，上云视为对、计成本；未判分不计入分母）:")
    for theta in (0.6, 0.7, 0.8, 0.85, 0.9):
        kept = [r for r in graded if r["margin"] >= theta]
        esc = [r for r in graded if r["margin"] < theta]
        acc = (sum(r["correct"] for r in kept) + len(esc)) / len(graded) if graded else 0.0
        cost = len(esc) / n if n else 0.0
        print(f"  θ={theta}: 本端{len(kept)} 上云{len(esc)} cost={cost:.2f} accuracy={acc:.3f}")

    by_ds2 = defaultdict(list)
    for r in rows:
        by_ds2[r["ds"]].append(r)
    print("\n各数据集 margin 均值 + 标定 θ:")
    for ds, rs in sorted(by_ds2.items()):
        gs = [r for r in rs if r["correct"] is not None]
        mean_m = sum(r["margin"] for r in rs) / len(rs)
        theta, _ = calibrate_threshold([(r["margin"], r["correct"]) for r in gs], cost_weight=0.3)
        acc = (sum(r["correct"] for r in gs) / len(gs)) if gs else 0.0
        un = len(rs) - len(gs)
        extra = f" 未判分{un}" if un else ""
        print(f"  {ds}: n={len(rs)} mean_margin={mean_m:.3f} baseline_acc={acc:.3f} 标定θ={theta}{extra}")


if __name__ == "__main__":
    main()