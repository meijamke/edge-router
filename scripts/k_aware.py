"""K-aware c 标定脚本（A4b 参数化落地载体）：读 canonical 题集 → 单机直连 llama.cpp 采 margin
→ 均值差基线估 c → 写出 JSON。B1/B2/B3 将替换估计口径（分位点对齐 + 配对同源 + CI），不改默认 c。

用法：python scripts/k_aware.py [--canonical PATH] [--device NAME] [--datasets a,b,c] [--out PATH]
  默认 canonical = <repo_root>/results/canonical_questions.json
       device    = jiuwen
       datasets  = arcc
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

from src.eval.harness import bootstrap_max, estimate_c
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
    """argparse 暴露 --canonical/--device/--datasets/--out，默认值安全、可覆盖、无绝对路径。"""
    p = argparse.ArgumentParser(
        description="K-aware c 标定：读 canonical 题集、单机采 margin、均值差基线估 c",
    )
    p.add_argument("--canonical", type=str, default=str(DEFAULT_CANONICAL),
                   help="canonical 题集 JSON 路径（默认 <repo_root>/results/canonical_questions.json）")
    p.add_argument("--device", type=str, default=DEFAULT_DEVICE,
                   help="采样设备名（默认 jiuwen）")
    p.add_argument("--datasets", type=str, default=DEFAULT_DATASETS,
                   help="逗号分隔的数据集名（默认 arcc）")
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


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    canonical = resolve(args.canonical)
    out = resolve(args.out)
    datasets = parse_datasets(args.datasets)

    rows = gather_margins(canonical, args.device, datasets)
    margins_one = [m for m, _, _ in rows]
    margins_k = bootstrap_max(margins_one, DEFAULT_K)
    c = estimate_c(margins_one, margins_k, DEFAULT_K)

    per_ds: dict = defaultdict(list)
    for m, ds, _ in rows:
        per_ds[ds].append(m)

    result = {
        "c": round(c, 6),
        "k": DEFAULT_K,
        "method": "mean-difference baseline (A4b); B1/B2/B3 will refine",
        "device": args.device,
        "datasets": datasets,
        "n": len(rows),
        "mean_margin": round(sum(margins_one) / len(margins_one), 6) if margins_one else None,
        "per_dataset_mean_margin": {
            ds: round(sum(ms) / len(ms), 6) for ds, ms in sorted(per_ds.items())
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"c 估计 = {result['c']} (k={DEFAULT_K}, n={len(rows)})")
    print(f"已写出 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
