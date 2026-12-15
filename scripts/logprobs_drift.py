"""T-14 置信度域漂移：直连 llama.cpp 拿 logprobs，测不同任务/语言下 confidence margin 的变化。

用法：python scripts/logprobs_drift.py [device]   # device 默认 jiuwen
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lianlian.llama_cpp import extract_pairs, margin_mean, send_chat_logprobs


def main():
    device = sys.argv[1] if len(sys.argv) > 1 else "jiuwen"
    queries = [
        ("en-fact", "The capital of France is"),
        ("zh-fact", "中国的首都是"),
        ("code", "def fib(n):"),
        ("math", "1+1="),
    ]
    out = []
    for tag, q in queries:
        content, probs, dt = send_chat_logprobs(device, q, n_probs=2, max_tokens=32)
        pairs = extract_pairs(probs)
        out.append({"tag": tag, "margin": round(margin_mean(pairs), 4),
                    "ntokens": len(pairs), "content": content.strip()[:40], "sec": round(dt, 1)})
        print(json.dumps(out[-1], ensure_ascii=False), flush=True)
    print("\nSUMMARY", json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()