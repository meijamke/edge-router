"""直连 llama.cpp /completion 拿 logprobs（调整 1A，T-14 置信度/域漂移基础设施）。

已实测：ollama 内部的 llama.cpp 服务 `/completion` 带 `n_probs` 会返回
`completion_probabilities`（每生成 token 的 top-k 概率）。且直连 llama.cpp 是「裸补全」，
不会像 ollama /api/chat 那样先吐一大段 thinking（所以更快、content 直接是答案）。

extract_pairs 是纯函数（可单测）；find_port / send_logprobs 需真机。
"""
from __future__ import annotations

import base64
import json
import time
from typing import List, Tuple

import paramiko

from .ssh_ollama import MODEL, NODES

Pair = Tuple[float, float]   # (top1_prob, top2_prob)


def extract_pairs(completion_probabilities: List[dict]) -> List[Pair]:
    """从 /completion 的 completion_probabilities 提取每 token 的 (top1, top2) 线性概率。

    实测 llama.cpp 返回结构：每项 = {token, logprob, top_logprobs:[{token, logprob}, ...]}，
    值为**对数概率**；这里读 top_logprobs 前两个并 exp 回线性概率。
    """
    import math
    pairs: List[Pair] = []
    for cp in completion_probabilities:
        tl = cp.get("top_logprobs", [])
        l1 = tl[0].get("logprob", None) if tl else None
        l2 = tl[1].get("logprob", None) if len(tl) > 1 else None
        p1 = math.exp(l1) if l1 is not None else 0.0
        p2 = math.exp(l2) if l2 is not None else 0.0
        pairs.append((p1, p2))
    return pairs


def find_port(device_id: str) -> int:
    """SSH 找到 ollama 内部 llama.cpp 的端口（命令行含 --model …/ollama/models/blobs 的那个）。"""
    ip, user, pwd = NODES[device_id]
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
        from .ssh_ollama import warm
        warm(device_id)
        return find_port(device_id)


def send_logprobs(device_id: str, prompt: str, n_probs: int = 2,
                  num_predict: int = 32) -> Tuple[str, List[dict], float]:
    """直连 llama.cpp /completion，返回 (content, completion_probabilities, 耗时秒)。"""
    port = find_port(device_id)
    ip, user, pwd = NODES[device_id]
    body = json.dumps({"prompt": prompt, "n_predict": num_predict, "n_probs": n_probs})
    b64 = base64.b64encode(body.encode("utf-8")).decode("ascii")
    cmd = "echo '%s' | base64 -d | curl -s --max-time 300 http://127.0.0.1:%d/completion -d @-" % (b64, port)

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
    except Exception:
        return "", [], dt          # 空/非法响应（超时或服务瞬断）→ 返回空，不崩
    if not isinstance(data, dict) or "error" in data:
        return "", [], dt
    return data.get("content", ""), data.get("completion_probabilities", []), dt


def send_chat_logprobs(device_id: str, prompt: str, n_probs: int = 2,
                       max_tokens: int = 512) -> Tuple[str, List[dict], float]:
    """/v1/chat/completions + logprobs：一次调用同时拿规范 chat 答案 + logprobs。

    logprobs 在 choices[0].logprobs.content（每 token {logprob, top_logprobs}），
    结构与 /completion 的 completion_probabilities 一致，可直接喂 extract_pairs。
    端口消失（模型 keep_alive 卸载）→ warm 重试一次。
    """
    port = _find_port_or_warm(device_id)
    ip, user, pwd = NODES[device_id]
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
        return "", [], dt