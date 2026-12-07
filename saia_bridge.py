#!/usr/bin/env python3
"""표준 입출력(stdio)으로 받은 MCP 요청을 http MCP 서버로 넘기는 다리.

http 연결을 지원하지 않는 에이전트(예: Gemini)에게 게이트와 채팅 연결 도구를 붙일 때 SAIA가 띄운다.
  python saia_bridge.py <MCP 주소>      (인증 머리글은 환경 변수 SAIA_BRIDGE_AUTH로 받는다)
"""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

URL = sys.argv[1]
AUTH = os.environ.get("SAIA_BRIDGE_AUTH", "")
STATE = {"session": None}
OUT_LOCK = threading.Lock()


def write(obj):
    data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    with OUT_LOCK:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


def fail(msg, text):
    if isinstance(msg, dict) and msg.get("id") is not None:
        write({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": text}})


def post(msg):
    hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if AUTH:
        hdr["Authorization"] = AUTH
    if STATE["session"]:
        hdr["Mcp-Session-Id"] = STATE["session"]
    req = urllib.request.Request(URL, data=json.dumps(msg).encode("utf-8"), headers=hdr, method="POST")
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


def main():
    first = True
    for raw in sys.stdin.buffer:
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
    main()
