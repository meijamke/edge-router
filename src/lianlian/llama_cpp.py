"""直连 llama.cpp 拿 logprobs（T-14 置信度/域漂移基础设施）。

已实测：ollama 内部的 llama.cpp 服务的 OpenAI 兼容端点 `/v1/chat/completions` 带
`logprobs:true` 能**一次调用同时拿到规范 chat 答案 + logprobs**（logprobs 在
`choices[0].logprobs.content`，每 token {logprob, top_logprobs}，值为对数概率）。
这是唯一数据面入口；不再使用 /completion 裸补全路径。

extract_pairs / margin_mean 是纯函数（可单测）；find_port / send_chat_logprobs 需真机。
"""
from __future__ import annotations

import base64
import json
import math
import sys
import time
from typing import List, Tuple

import paramiko

from .ssh_ollama import MODEL, get_nodes, warm

Pair = Tuple[float, float]   # (top1_prob, top2_prob)


def extract_pairs(logprobs: List[dict]) -> List[Pair]:
    """从 logprobs 列表提取每 token 的 (top1, top2) 线性概率。

    llama.cpp 结构：每项 = {token, logprob, top_logprobs:[{token, logprob}, ...]}，
    值为**对数概率**；读 top_logprobs 前两个并 exp 回线性概率。
    """
    pairs: List[Pair] = []
    for cp in logprobs:
        tl = cp.get("top_logprobs", [])
        l1 = tl[0].get("logprob", None) if tl else None
        l2 = tl[1].get("logprob", None) if len(tl) > 1 else None
        p1 = math.exp(l1) if l1 is not None else 0.0
        p2 = math.exp(l2) if l2 is not None else 0.0
        pairs.append((p1, p2))
    return pairs


def margin_mean(pairs: List[Pair]) -> float:
    """跨 token 的平均 confidence margin（top1−top2）；越大越确定。空返回 0。

    与 src/signals.py 的 confidence_margin 关系：signals 是「单个分布」的 margin，
    这里是「逐 token 分布」的 margin 再按 token 平均——真机多 token 生成时的聚合口径。
    路由决策统一入口是 ``signals.route_signals(logprobs, prompt, vocab_size)``（内部调
    ``confidence_margin`` + ``difficulty``）；本函数保留给「单独采 margin 定 K/c、漂移
    量化」等脚本路径（`scripts/*`），不参与 route_step 决策。
    """
    if not pairs:
        return 0.0
    return sum(p1 - p2 for p1, p2 in pairs) / len(pairs)


def find_port(device_id: str) -> int:
    """SSH 找到 ollama 内部 llama.cpp 的端口（命令行含 --model …/ollama/models/blobs 的那个）。"""
    ip, user, pwd = get_nodes()[device_id]
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(ip, username=user, password=pwd, timeout=15, look_for_keys=False, allow_agent=False)
    _, o, _ = c.exec_command(
        "ps -axo command | grep llama-server | grep 'ollama/models/blobs' "
        "| grep -oE -- '--port [0-9]+' | grep -oE '[0-9]+' | head -1", timeout=30)
    port = o.read().decode("utf-8", "replace").strip()
    c.close()
    if not port.isdigit():
        raise RuntimeError(f"{device_id} 未找到 ollama 内部 llama.cpp 端口")
    return int(port)


def _find_port_or_warm(device_id: str) -> int:
    """find_port；失败则 warm 重新加载模型再试一次（端口随 keep_alive 卸载而消失）。"""
    try:
        return find_port(device_id)
    except RuntimeError:
        warm(device_id)
        return find_port(device_id)


def send_chat_logprobs(device_id: str, prompt: str, n_probs: int = 2,
                       max_tokens: int = 512) -> Tuple[str, List[dict], float]:
    """/v1/chat/completions + logprobs：一次调用同时拿规范 chat 答案 + logprobs。

    logprobs 在 choices[0].logprobs.content（每 token {logprob, top_logprobs}），
    可直接喂 extract_pairs。端口消失（模型 keep_alive 卸载）→ warm 重试一次；
    响应非法/失败打 stderr 告警（不静默）。
    """
    port = _find_port_or_warm(device_id)
    ip, user, pwd = get_nodes()[device_id]
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "logprobs": True,
        "top_logprobs": n_probs,
        "stream": False,
    })
    b64 = base64.b64encode(body.encode("utf-8")).decode("ascii")
    cmd = "echo '%s' | base64 -d | curl -s --max-time 300 http://127.0.0.1:%d/v1/chat/completions -d @-" % (b64, port)

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(ip, username=user, password=pwd, timeout=15, look_for_keys=False, allow_agent=False)
    t0 = time.time()
    _, o, _ = c.exec_command(cmd, timeout=320)
    out = o.read().decode("utf-8", "replace")
    dt = time.time() - t0
    c.close()

    try:
        data = json.loads(out)
        ch = data["choices"][0]
        content = ch["message"]["content"]
        probs = ch.get("logprobs", {}).get("content", [])
        return content, probs, dt
    except Exception:
        print(f"[!] {device_id} 响应非法/失败: {out.strip()[:200]}", file=sys.stderr)
        return "", [], dt