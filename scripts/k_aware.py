"""K-aware c 标定脚本（A4b 参数化落地载体）：读 canonical 题集 → 单机直连 llama.cpp 采 margin
→ 配对同源基线估 c → 写出 JSON。B2 已把基线改为同源配对分位比差；B1 已把分位对齐到阈值 θ
的实际作用点（传 --theta 时按 P(margin<θ) 反推分位，等价于反推 θ(K)）；B3 加 bootstrap CI
与多数据集覆盖，不改 CloudGate 默认 c=0.1。

用法：python scripts/k_aware.py [--canonical PATH] [--device NAME] [--datasets a,b,c]
                              [--theta FLOAT] [--q FLOAT] [--ci FLOAT] [--out PATH]
  默认 canonical = <repo_root>/results/canonical_questions.json
       device    = jiuwen
       datasets  = arcc
       theta     = None（未给出 → 用 --q 的显式分位）
       q         = 0.9（仅 --theta 未给出时生效；max-of-K 撑高效应集中的高分位尾部）
       ci        = 0.95（c 点估计的 bootstrap 置信水平）
       out       = <repo_root>/results/k_aware_c.json
  相对路径一律相对**仓库根**解析（pathlib），换机/换设备不用改代码。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.eval.harness import estimate_c_ci
from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs
from src.lianlian.ssh_ollama import warm

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_CANONICAL = REPO_ROOT / "results" / "canonical_questions.json"
DEFAULT_OUT = REPO_ROOT / "results" / "k_aware_c.json"
DEFAULT_DEVICE = "jiuwen"
DEFAULT_DATASETS = "arcc"

# 候选池大小 K（c·logK 修正的 K）。A4b 只做参数化落地，用基线 2；B 组标定会显式化/配对这个量。
DEFAULT_K = 2


def build_parser() -> argparse.ArgumentParser:
    """argparse 暴露 --canonical/--device/--datasets/--theta/--q/--ci/--out，默认值安全、可覆盖、无绝对路径。"""
    p = argparse.ArgumentParser(
        description="K-aware c 标定：读 canonical 题集、单机采 margin、配对同源基线估 c",
    )
    p.add_argument("--canonical", type=str, default=str(DEFAULT_CANONICAL),
                   help="canonical 题集 JSON 路径（默认 <repo_root>/results/canonical_questions.json）")
    p.add_argument("--device", type=str, default=DEFAULT_DEVICE,
                   help="采样设备名（默认 jiuwen）")
    p.add_argument("--datasets", type=str, default=DEFAULT_DATASETS,
                   help="逗号分隔的数据集名（默认 arcc）")
    p.add_argument("--theta", type=float, default=None,
                   help="上云阈值 θ：给出时按 θ 在 margin 分布上的实际作用分位 P(margin<θ) 估 c"
                        "（B1 分位对齐，等价反推 θ(K)）；默认 None → 用 --q 的显式分位")
    p.add_argument("--q", type=float, default=0.9,
                   help="显式分位 q（仅 --theta 未给出时生效）；默认 0.9 = max-of-K 撑高效应集中的高分位尾部")
    p.add_argument("--ci", type=float, default=0.95,
                   help="c 点估计的 bootstrap 置信水平（默认 0.95）")
    p.add_argument("--out", type=str, default=str(DEFAULT_OUT),
                   help="输出 JSON 路径（默认 <repo_root>/results/k_aware_c.json）")
    return p


def resolve(path_str: str) -> Path:
    """相对路径按仓库根解析；绝对路径原样返回。用 pathlib，避免机器相关绝对路径。"""
    p = Path(path_str)
    return p if p.is_absolute() else (REPO_ROOT / p).resolve()


def parse_datasets(raw: str) -> List[str]:
    """逗号分隔的数据集名 → 去空白、去空的列表。空串返回 []。"""
    return [s.strip() for s in raw.split(",") if s.strip()]


def gather_margins(canonical: Path, device: str, datasets: List[str]) -> List[Tuple[float, str, str]]:
    """读题 → 按数据集过滤 → 逐题在 device 采 margin。返回 [(margin, dataset_id, ground_truth)]。

    真机步骤（SSH + curl），只在 scripts 层调用；判分/估计类纯逻辑见 src/eval/harness.py。
    """
    all_qs = json.loads(canonical.read_text(encoding="utf-8"))
    by_ds: dict = defaultdict(list)
    for q in all_qs:
        by_ds[q["dataset_id"]].append(q)
    qs = [q for ds in datasets for q in by_ds[ds]]
    print(f"采样 {len(qs)} 题，数据集: {[(ds, len(by_ds[ds])) for ds in datasets]}")

    rows: List[Tuple[float, str, str]] = []
    warm(device)   # 先加载模型（keep_alive=30m），否则 ollama 内部 llama.cpp 端口会消失
    for q in qs:
        content, probs, _ = send_chat_logprobs(device, q["prompt"], n_probs=2, max_tokens=512)
        margin = margin_mean(extract_pairs(probs))
        rows.append((margin, q["dataset_id"], q["ground_truth"]))
    return rows


def build_result(rows: List[Tuple[float, str, str]], device: str,
                 datasets: List[str], k: int = DEFAULT_K,
                 q: float = 0.9, theta: float | None = None,
                 ci: float = 0.95) -> dict:
    """由采样 rows 汇总 c 点估计 + bootstrap CI + 数据集覆盖（B3）。

    rows = [(margin, dataset_id, ground_truth)]；纯函数、不碰真机，可单测。
    - 池化（全部 rows）估一次 c + CI；
    - 再按数据集分别估 c + CI 与 n（数据集覆盖），供「CI 达标 + 多数据集一致」的人审门槛判断；
    - 始终不改 CloudGate 默认 c=0.1（default_c_unchanged 恒为 True，只做记录不触发修改）。
    """
    margins = [m for m, _, _ in rows]
    pooled = estimate_c_ci(margins, k, q=q, theta=theta, ci=ci)

    per_ds: dict = defaultdict(list)
    for m, ds, _ in rows:
        per_ds[ds].append(m)

    per_dataset = {}
    for ds, ms in sorted(per_ds.items()):
        r = estimate_c_ci(ms, k, q=q, theta=theta, ci=ci)
        per_dataset[ds] = {
            "n": len(ms),
            "c": round(r["point"], 6),
            "ci_low": round(r["ci_low"], 6),
            "ci_high": round(r["ci_high"], 6),
            "mean_margin": round(sum(ms) / len(ms), 6) if ms else None,
        }

    # 记下本次 c 用的分位口径：θ 路径（与判据自洽）还是显式 q 路径（默认高分位尾部）
    quantile_basis = (
        f"theta-aligned (B1): q=P(margin<θ), θ={theta}"
        if theta is not None
        else f"explicit quantile q={q} (default high tail; pass --theta to align with θ)"
    )
    return {
        "c": round(pooled["point"], 6),
        "ci": ci,
        "ci_low": round(pooled["ci_low"], 6),
        "ci_high": round(pooled["ci_high"], 6),
        "k": k,
        "method": "paired same-source baseline (B2): same-device K=1 vs K=K quantile difference / log(k)",
        "quantile_basis": quantile_basis,
        "theta": theta,
        "q": q,
        "device": device,
        "datasets": datasets,
        "n": len(rows),
        "mean_margin": round(sum(margins) / len(margins), 6) if margins else None,
        "per_dataset": per_dataset,
        "coverage": {
            "datasets": sorted(per_ds.keys()),
            "n_per_dataset": {ds: len(ms) for ds, ms in sorted(per_ds.items())},
            "n_total": len(rows),
        },
        "default_c_unchanged": True,
        "human_review_gate": (
            "改默认 c=0.1 需人审：CI 达标（区间宽度可控且不含 0）+ 多数据集一致"
            "（各数据集 c 点估计与 CI 重叠）方可提交人审；受限于 n 与单数据集时只产出估计 + CI，"
            "不改 CloudGate 默认 c。"
        ),
    }


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    canonical = resolve(args.canonical)
    out = resolve(args.out)
    datasets = parse_datasets(args.datasets)

    rows = gather_margins(canonical, args.device, datasets)
    result = build_result(rows, args.device, datasets, DEFAULT_K,
                          q=args.q, theta=args.theta, ci=args.ci)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"c 估计 = {result['c']} [{result['ci_low']}, {result['ci_high']}] "
          f"(k={DEFAULT_K}, n={len(rows)}, CI={result['ci']})")
    print(f"数据集覆盖: {result['coverage']}")
    print(f"已写出 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
