"""T-14 置信度域漂移量化（重做口径）：在路由器真实 32 K-means 切片上采 margin，
计算 within-slice spread + across-slice separation，据此判断切片粒度（保持 32 / 增 / 减）。

指标口径（权威定义见 `src/drift.py` 模块 docstring，本脚本只做真机采样 + 编排）：
- within-slice spread：切片内 margin 同质性 = pooled 切片内样本标准差（另有中位/最大切片内极差）。
- across-slice separation：跨切片分离度 = 切片 margin 均值的标准差（另有均值极差）。
- 粒度判据：within/across ≤ 0.5 → 保持；> 1.0 → 过粗（增大 n_clusters）；across≈0 → 过细（减小）；
  非空切片 < 2 → 数据不足。详见 src/drift.assess_granularity。

与旧版差异：不再硬编码 4 条确定性小题、不再按手标 4 域（en/zh/code/math）打印逐 tag margin，
而是把每条题的 margin 按其 prompt 文本 `assign` 进路由真实切片，再算 within/across。

用法：
  python scripts/logprobs_drift.py [--device NAME] [--n-clusters K] [--questions PATH] [--out PATH]
默认 device=jiuwen、n_clusters=32、out=<repo_root>/results/drift_report.json。
questions 默认读 <repo_root>/results/canonical_questions.json；缺失时退回内置多样种子题集
（_SEED_QUESTIONS，非 benchmark，仅 seed 演示，可 --questions 覆盖）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.drift import across_slice_separation, assess_granularity, within_slice_spread
from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs
from src.lianlian.ssh_ollama import warm
from src.slicer import TaskSlicer

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_DEVICE = "jiuwen"
DEFAULT_N_CLUSTERS = 32
DEFAULT_QUESTIONS = REPO_ROOT / "results" / "canonical_questions.json"
DEFAULT_OUT = REPO_ROOT / "results" / "drift_report.json"

# 内置多样种子题集：跨语言/任务/代码/数学/推理/翻译/摘要等，尽量覆盖 32 切片以测粒度。
# 非 benchmark、仅 seed 演示；真机复测请用 --questions 传入入库题集。
_SEED_QUESTIONS: List[str] = [
    # en 事实 / 常识
    "The capital of France is",
    "Who wrote Romeo and Juliet?",
    "What is the chemical symbol for gold?",
    "How many continents are there on Earth?",
    "Explain the water cycle in one paragraph.",
    "Summarize the plot of Hamlet in three sentences.",
    # zh 事实 / 常识
    "中国的首都是哪座城市？",
    "请用一个自然段解释什么是光合作用。",
    "文言文「学而时习之」出自哪部典籍？",
    "用三句话概括《西游记》的主要情节。",
    "解释一下「熵增定律」的生活化含义。",
    # 代码
    "def fib(n):",
    "Write a Python function to reverse a linked list.",
    "Write a SQL query to find duplicate emails in a users table.",
    "Write a JavaScript function that debounces an event handler.",
    "Explain the difference between deep copy and shallow copy in Python.",
    "Write a regex to match a valid email address.",
    # 数学
    "1+1=?",
    "Solve for x: 2x + 5 = 13.",
    "What is the derivative of x^2 * ln(x)?",
    "Compute the integral of sin(x) from 0 to pi.",
    "Prove that sqrt(2) is irrational.",
    "The sum of two numbers is 17 and their product is 72. What are the numbers?",
    # 翻译
    "Translate to Chinese: The early bird catches the worm.",
    "把「实践是检验真理的唯一标准」翻译成英文。",
    "Translate to English: 千里之行，始于足下。",
    # 推理 / 逻辑
    "All roses are flowers. Some flowers fade quickly. Therefore",
    "A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. How much is the ball?",
    "If it rains, the match is cancelled. It rained. What follows?",
    # 写作 / 创意
    "Write a haiku about autumn.",
    "Draft a polite email declining a meeting invitation.",
    "Write a short product description for a smartwatch for runners.",
    # 其他语言 / 任务
    "¿Cuál es la capital de España?",
    "Nenne drei Vorteile von erneuerbaren Energien.",
    "Write a JSON object describing a book with title, author and year.",
    "Convert the decimal 0.625 to a fraction.",
    "List three pros and cons of remote work.",
]


def build_parser() -> argparse.ArgumentParser:
    """argparse 暴露 --device/--n-clusters/--questions/--out，默认值安全、可覆盖、无机器绝对路径。"""
    p = argparse.ArgumentParser(
        description="T-14 漂移量化：按路由真实切片分桶采 margin，算 within/across 判切片粒度",
    )
    p.add_argument("--device", type=str, default=DEFAULT_DEVICE,
                   help=f"采样设备名（默认 {DEFAULT_DEVICE}）")
    p.add_argument("--n-clusters", type=int, default=DEFAULT_N_CLUSTERS,
                   help=f"切片桶数（默认 {DEFAULT_N_CLUSTERS}，与路由 TaskSlicer 默认一致）")
    p.add_argument("--questions", type=str, default=str(DEFAULT_QUESTIONS),
                   help="题集 JSON 路径（字符串列表或含 prompt 字段的对象列表；默认 canonical，缺失退内置种子）")
    p.add_argument("--out", type=str, default=str(DEFAULT_OUT),
                   help="输出 JSON 路径（默认 <repo_root>/results/drift_report.json）")
    p.add_argument("--max-tokens", type=int, default=32,
                   help="每题最大生成 token 数（默认 32，采 logprobs 的 margin）")
    return p


def load_questions(path: Path) -> List[str]:
    """读题集；缺失或非法退回内置种子题集（并 stderr 提示），非 benchmark 种子仅演示。"""
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            prompts: List[str] = []
            for item in data:
                if isinstance(item, str):
                    prompts.append(item)
                elif isinstance(item, dict) and item.get("prompt"):
                    prompts.append(item["prompt"])
            if prompts:
                print(f"读入题集 {path}：{len(prompts)} 题")
                return prompts
        except Exception as e:  # 题集非法时退回种子，不中断真机跑测
            print(f"[!] 题集 {path} 读取失败（{e}），退回内置种子题集", file=sys.stderr)
    else:
        print(f"[!] 题集 {path} 不存在，退回内置种子题集（非 benchmark，仅演示）", file=sys.stderr)
    return list(_SEED_QUESTIONS)


def gather_samples(device: str, prompts: Sequence[str], n_clusters: int,
                   max_tokens: int) -> List[Tuple[str, float, int, float]]:
    """逐题在 device 采 margin 并经路由真实切片分桶。返回样本行。

    样本行 = [(prompt, margin, slice_id, ntokens)]；slicer 与路由同一构造
    （TaskSlicer(n_clusters=32)）、同一在线 assign 状态演化顺序，故分桶与路由一致。
    """
    slicer = TaskSlicer(n_clusters=n_clusters)
    warm(device)  # 先加载模型（keep_alive），否则 ollama 内部 llama.cpp 端口会消失
    rows: List[Tuple[str, float, int, float]] = []
    for q in prompts:
        content, probs, _ = send_chat_logprobs(device, q, n_probs=2, max_tokens=max_tokens)
        pairs = extract_pairs(probs)
        margin = margin_mean(pairs)
        k = slicer.assign(q)
        rows.append((q, margin, k, len(pairs)))
        print(json.dumps({"slice": k, "margin": round(margin, 4), "ntokens": len(pairs),
                          "content": content.strip()[:40]}, ensure_ascii=False), flush=True)
    return rows


def build_report(device: str, n_clusters: int,
                 rows: Sequence[Tuple[str, float, int, float]]) -> dict:
    """由采样行汇总 within/across + 粒度建议（纯函数、不碰真机，可单测）。

    按 rows 里已记录的 slice_id 直接聚合 by_slice（切片 id 在采样时已由路由真实
    slicer.assign 产生），再算 within/across 与粒度建议。
    """
    by_slice = {}
    for prompt, margin, k, ntokens in rows:
        by_slice.setdefault(k, []).append(margin)

    within = within_slice_spread(by_slice)
    across = across_slice_separation(by_slice)
    gran = assess_granularity(by_slice, n_clusters=n_clusters)

    # 数值取 6 位小数以便 JSON 稳定；samples 全量入库保证可回溯。
    return {
        "metric": "T-14 within-slice spread vs across-slice separation（切片粒度）",
        "spec": ("within=pooled 切片内样本标准差（ddof=1），另有中位/最大切片内极差；"
                 "across=切片均值的标准差（ddof=0）+ 均值极差；判据见 src/drift.py"),
        "device": device,
        "n_clusters": n_clusters,
        "n_questions": len(rows),
        "n_nonempty_slices": within["n_nonempty_slices"],
        "within": {
            "pooled_std": round(within["pooled_std"], 6),
            "median_range": round(within["median_range"], 6) if within["median_range"] is not None else None,
            "max_range": round(within["max_range"], 6) if within["max_range"] is not None else None,
        },
        "across": {
            "across_std": round(across["across_std"], 6),
            "across_range": round(across["across_range"], 6),
        },
        "granularity": {
            "verdict": gran["verdict"],
            "within_across_ratio": round(gran["within_across_ratio"], 6)
            if gran["within_across_ratio"] is not None else None,
            "recommendation": gran["recommendation"],
        },
        "samples": [
            {"prompt": prompt, "slice": k, "margin": round(margin, 6), "ntokens": ntokens}
            for prompt, margin, k, ntokens in rows
        ],
    }


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    questions_path = Path(args.questions)
    out = Path(args.out)
    if not out.is_absolute():
        out = (REPO_ROOT / out).resolve()
    if not questions_path.is_absolute():
        questions_path = (REPO_ROOT / questions_path).resolve()

    prompts = load_questions(questions_path)
    rows = gather_samples(args.device, prompts, args.n_clusters, args.max_tokens)
    report = build_report(args.device, args.n_clusters, rows)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\nSUMMARY")
    print(f"  题数={report['n_questions']}  非空切片={report['n_nonempty_slices']}/{args.n_clusters}")
    print(f"  within pooled_std={report['within']['pooled_std']}  "
          f"across_std={report['across']['across_std']}  "
          f"ratio={report['granularity']['within_across_ratio']}")
    print(f"  建议：{report['granularity']['recommendation']}")
    print(f"已写出 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())