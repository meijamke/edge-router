"""真机数据面（T-11）：SSH + curl 直连各 mac 的 ollama（127.0.0.1:11435）。

注意：
    - 模型是 thinking 型（qwen3.6），num_predict 小时只剩 thinking、content 为空；联调用 128。
    - ollama 不暴露 token 级 logprobs，置信度用「答案非空」作代理（真 logprobs 见 llama_cpp.py）。
    - 设备凭据在 `nodes.json`（不入库，见 .gitignore），本文件不硬编码密码。
    - 防 shell 注入：payload 走 base64 编码后 `base64 -d` 喂给 curl，绝不把 prompt 拼进 shell 引号串。
"""
from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path
from typing import Tuple

import paramiko

MODEL = "qwen3.6:35b-a3b-q4_K_M"


_NODES_CACHE = None


def _load_nodes():
    p = Path(__file__).parent / "nodes.json"
    if not p.exists():
        raise RuntimeError("缺少 nodes.json（设备凭据，不入库）。格式: {\"name\": [ip, user, pwd], ...}")
    return json.loads(p.read_text(encoding="utf-8"))


def get_nodes():
    """懒加载设备凭据并缓存：首次真正用到设备（send_timed 等）时才读 nodes.json。

    import 本模块不触发读文件，因此无 nodes.json 的干净 checkout 也能正常 import 与跑纯逻辑测试；
    只有真机数据面调用（send_timed / find_port / send_chat_logprobs）才要求 nodes.json 存在。
    """
    global _NODES_CACHE
    if _NODES_CACHE is None:
        _NODES_CACHE = _load_nodes()
    return _NODES_CACHE


def send_timed(device_id: str, prompt: str, num_predict: int = 2048,
               warn: bool = True) -> Tuple[str, float]:
    """SSH 到 device，curl 本机 11435 生成，返回 (answer, 耗时秒)。空答案 = 生成失败。

    num_predict 默认 2048：qwen3.6 是 thinking 模型，太小会把 token 全耗在思考、content 为空
    （实测 512 仍空、2048 才出 content 且 done_reason=stop）。warn=False 抑制空答案告警（warm 用）。
    """
    ip, user, pwd = get_nodes()[device_id]
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "keep_alive": "30m",
        "options": {"num_predict": num_predict},
    })
    # base64 编码后经管道解码喂给 curl：避免 prompt 里的单引号/;/$() 破坏 shell 或注入
    b64 = base64.b64encode(body.encode("utf-8")).decode("ascii")
    cmd = "echo '%s' | base64 -d | curl -s --max-time 300 http://127.0.0.1:11435/api/chat -d @-" % b64

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(ip, username=user, password=pwd, timeout=15, look_for_keys=False, allow_agent=False)
    t0 = time.time()
    _, o, e = c.exec_command(cmd, timeout=320)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    dt = time.time() - t0
    c.close()

    try:
        answer = json.loads(out).get("message", {}).get("content", "")
    except Exception:
        answer = ""
    if warn and not answer.strip():
        print(f"[!] {device_id} 生成失败/空答案: {err.strip()[:200] or out.strip()[:200]}", file=sys.stderr)
    return answer, dt


def warm(device_id: str) -> None:
    """keep_alive=30m 加载模型，重启 ollama 内部 llama.cpp（供 llama_cpp.send_chat_logprobs 用）。

    走 send_timed 触发一次加载；num_predict 小、thinking 模型 content 空是预期，故关闭告警。
    """
    send_timed(device_id, "Reply OK", num_predict=8, warn=False)


def confidence_proxy(answer: str) -> float:
    """置信度代理：非空答案=1.0，空=0.0（ollama 无 logprobs）。"""
    return 1.0 if answer.strip() else 0.0
