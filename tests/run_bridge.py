"""stdio 다리(saia_bridge.py)와 결과 보기·지우기 시험.

1) 다리가 SSE로 답하고 세션 번호(Mcp-Session-Id)를 요구하는 http MCP 서버와도 주고받는지
2) http 연결을 지원하지 않는 에이전트(Gemini 자리)가 다리를 거쳐 게이트와 saia-chat을 받고, 다른 채팅에 일을 맡기는지
3) 차례가 끝나면 만든 파일을 알리고, 원본을 격리해서 내주는지
4) SAIA 화면 밖에서 온 요청을 막는지, 채팅 지우기와 과제 빼기
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent

# ---- 1) SSE + 세션 번호를 쓰는 가짜 게이트
class Gate(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers.get("Authorization") == "Bearer key123"
        if msg.get("method") != "initialize" and self.headers.get("Mcp-Session-Id") != "S1":
            self.send_response(400)
            self.end_headers()
            return
        if "id" not in msg:
            self.send_response(202)
            self.end_headers()
            return
        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "g"}} if msg["method"] == "initialize" \
            else {"content": [{"type": "text", "text": "합계 1,737,745"}]}
        body = ("event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}, ensure_ascii=False) + "\n\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Mcp-Session-Id", "S1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


gate = ThreadingHTTPServer(("127.0.0.1", 18890), Gate)
threading.Thread(target=gate.serve_forever, daemon=True).start()
br = subprocess.Popen([sys.executable, str(SRC / "saia_bridge.py"), "http://127.0.0.1:18890/mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      env=dict(os.environ, SAIA_BRIDGE_AUTH="Bearer key123"))
for m in ({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
          {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "count", "arguments": {}}}):
    br.stdin.write((json.dumps(m) + "\n").encode())
    br.stdin.flush()
r1, r2 = json.loads(br.stdout.readline()), json.loads(br.stdout.readline())
br.terminate()
assert r1["id"] == 1 and r2["result"]["content"][0]["text"] == "합계 1,737,745", (r1, r2)
print("다리: SSE 답과 세션 번호를 처리함")

# ---- 2~4) SAIA
work = Path(tempfile.mkdtemp(prefix="saia-bridge-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18797, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"gemini": {"cmd": [sys.executable, fake, "--nohttp"]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18797"
events = []


def call(path, body=None, headers=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def wait_for(pred, t=30):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
try:
    for _ in range(60):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)

    def sse():
        with urllib.request.urlopen(base + "/api/events", timeout=200) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    e = json.loads(line[6:])
                    events.append(e)
                    if e["kind"] == "permission":
                        threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "다리", "grade": "공개", "purpose": "", "location": ""})
    g = call("/api/chat/open", {"project": p["id"], "agent": "gemini"})
    ready = wait_for(lambda e: e["chat"] == g["id"] and e["kind"] == "ready")
    assert ready["gates"] == 4 and ready["chat_tool"], ready
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/prompt", {"id": g["id"], "text": "서버 목록 보여 줘"})
    wait_for(lambda e: e["chat"] == g["id"] and e["kind"] == "turn_end")
    err = next((app / "runtime" / "logs").glob(f"gemini_{g['id']}.stderr.log")).read_text(encoding="utf-8")
    servers = json.loads(err.split("servers=")[1].splitlines()[0])
    assert len(servers) == 5 and all(s["command"] and not s["type"] for s in servers), servers
    print("Gemini 자리: 게이트 4곳과 saia-chat을 stdio 다리로 받음")
    n = len(events)
    call("/api/chat/prompt", {"id": g["id"], "text": "Claude에게 맡겨"})
    wait_for(lambda e: e in events[n:] and e["chat"] == g["id"] and e["kind"] == "turn_end", 60)
    ans = "".join(e["update"]["content"]["text"] for e in events[n:] if e["chat"] == g["id"] and e["kind"] == "update"
                  and e["update"].get("sessionUpdate") == "agent_message_chunk")
    assert "Claude 채팅의 답" in ans, ans
    print("Gemini 자리: 다리를 거쳐 Claude 채팅에 일을 맡기고 답을 받음")
    # 3) 결과 보기
    n = len(events)
    call("/api/chat/prompt", {"id": c["id"], "text": "그림 만들어 줘"})
    art = wait_for(lambda e: e in events[n:] and e["chat"] == c["id"] and e["kind"] == "artifacts")
    paths = [f["path"] for f in art["files"]]
    assert "results/chart.html" in paths and "worklog.md" not in paths and "CLAUDE.md" not in paths, paths
    with urllib.request.urlopen(base + "/api/project/raw?id=" + p["id"] + "&path=" + urllib.parse.quote("results/chart.html")) as r:
        assert "sandbox" in r.headers["Content-Security-Policy"] and r.headers["Content-Type"].startswith("text/html")
    arts = call(f"/api/project/artifacts?id={p['id']}")
    assert {x["path"] for x in arts["results"]} == {"results/chart.html", "results/test.md"} and not arts["others"], arts
    assert [x["name"] for x in arts["records"]] == ["작업기록", "목적", "대화기록"], arts["records"]
    print("결과 보기: 만든 파일", paths, "/ HTML은 격리해서 내줌 / 결과물 목록:", [x["name"] for x in arts["results"]], [x["name"] for x in arts["records"]])
    # 4) 밖에서 온 요청 막기
    try:
        call("/api/chat/prompt", {"id": c["id"], "text": "x"}, {"Origin": "null"})
        raise AssertionError("밖에서 온 요청이 통과함")
    except urllib.error.HTTPError as e:
        assert e.code == 403
    moved = call("/api/chat/delete", {"project": p["id"], "id": c["id"]})["moved"]
    assert (Path(p["path"]) / moved).exists() and c["id"] not in [x["id"] for x in call("/api/state")["chats"]]
    call("/api/project/remove", {"id": p["id"]})
    st = call("/api/state")
    assert not st["projects"] and not st["chats"], st
    print("밖에서 온 요청 거절, 채팅 지우기:", moved, "/ 과제 빼기")
    print("모든 시험 통과")
finally:
    srv.terminate()
    gate.shutdown()
    shutil.rmtree(work, ignore_errors=True)
