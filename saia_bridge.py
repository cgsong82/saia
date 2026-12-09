#!/usr/bin/env python3
"""표준 입출력(stdio)으로 받은 MCP 요청을 http MCP 서버로 넘기는 다리.

http 연결을 지원하지 않는 에이전트(예: Gemini)에게 게이트와 대화 연결 도구를 붙일 때 SAIA가 띄운다.
  python saia_bridge.py <MCP 주소>      (인증 머리글은 SAIA_BRIDGE_AUTH, 다른 머리글은 SAIA_BRIDGE_HEADERS(JSON)로 받는다)
  SAIA.exe --bridge <MCP 주소>         (SAIA.exe로 실행할 때)
"""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

AUTH = os.environ.get("SAIA_BRIDGE_AUTH", "")
try:   # Authorization 밖의 머리글(예: X-API-Key)
    HEADERS = json.loads(os.environ.get("SAIA_BRIDGE_HEADERS") or "{}")
except ValueError:
    HEADERS = {}
STATE = {"session": None, "url": ""}
IO = {}
OUT_LOCK = threading.Lock()


def std_streams():
    """표준 입출력(바이트). 창 프로그램(SAIA.exe)은 sys.stdin/stdout이 없을 수 있어 넘겨받은 핸들을 직접 연다."""
    if sys.stdin is not None and sys.stdout is not None:
        return sys.stdin.buffer, sys.stdout.buffer
    import ctypes
    import msvcrt
    k = ctypes.windll.kernel32
    k.GetStdHandle.restype = ctypes.c_void_p
    fin = os.fdopen(msvcrt.open_osfhandle(k.GetStdHandle(-10), os.O_RDONLY), "rb", buffering=0)
    fout = os.fdopen(msvcrt.open_osfhandle(k.GetStdHandle(-11), 0), "wb", buffering=0)
    return fin, fout


def write(obj):
    data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    with OUT_LOCK:
        IO["out"].write(data)
        IO["out"].flush()


def fail(msg, text):
    if isinstance(msg, dict) and msg.get("id") is not None:
        write({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": text}})


def post(msg):
    hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **HEADERS}
    if AUTH:
        hdr["Authorization"] = AUTH
    if STATE["session"]:
        hdr["Mcp-Session-Id"] = STATE["session"]
    req = urllib.request.Request(STATE["url"], data=json.dumps(msg).encode("utf-8"), headers=hdr, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid:
                STATE["session"] = sid
            if r.status == 202:
                return
            if "text/event-stream" in (r.headers.get("Content-Type") or ""):
                buf = []
                for raw in r:
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("data:"):
                        buf.append(line[5:].lstrip())
                    elif not line and buf:
                        obj = json.loads("\n".join(buf))
                        buf = []
                        for o in (obj if isinstance(obj, list) else [obj]):
                            write(o)
                            if isinstance(msg, dict) and o.get("id") == msg.get("id") and ("result" in o or "error" in o):
                                return
                if buf:
                    write(json.loads("\n".join(buf)))
                return
            body = r.read()
            if body.strip():
                obj = json.loads(body)
                for o in (obj if isinstance(obj, list) else [obj]):
                    write(o)
    except urllib.error.HTTPError as e:
        fail(msg, f"MCP 서버 응답 {e.code}")
    except Exception as e:  # noqa: BLE001
        fail(msg, f"MCP 서버에 닿지 못했습니다: {e}")


def main(url):
    STATE["url"] = url
    IO["in"], IO["out"] = std_streams()
    first = True
    for raw in IO["in"]:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if first or not isinstance(msg, dict) or msg.get("id") is None:
            post(msg)   # 처음 연결(initialize)과 알림은 차례대로 보낸다
            first = False
        else:
            threading.Thread(target=post, args=(msg,), daemon=True).start()   # 오래 걸리는 도구 호출이 다른 요청을 막지 않게


if __name__ == "__main__":
    main(sys.argv[1])
