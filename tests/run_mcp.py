"""내 도구의 MCP 서버 시험: 주소(http)와 실행 명령(stdio)과 설정 JSON으로 추가하고, 연결을 미리 확인하고,
키를 화면에 보내지 않고, 대화를 열 때 고른 에이전트에만 붙이는지(http를 못 받는 에이전트는 다리로) 확인한다."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-mcp-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
KEY, ENVKEY = "s3cret-header-value", "k1-secret-value"


# 원격 MCP 흉내(Streamable HTTP, JSON 답). 머리글 X-API-Key가 맞아야 받는다.
class Remote(BaseHTTPRequestHandler):
    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("X-API-Key") != KEY:
            self.send_response(401)
            self.end_headers()
            return
        if msg.get("id") is None:
            self.send_response(202)
            self.end_headers()
            return
        res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-kosis"}} \
            if msg["method"] == "initialize" else {"tools": [{"name": "kosis_search"}, {"name": "kosis_get_data"}]}
        body = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Mcp-Session-Id", "sess-1")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


msrv = ThreadingHTTPServer(("127.0.0.1", 18921), Remote)
threading.Thread(target=msrv.serve_forever, daemon=True).start()

# 실행 명령으로 켜는 MCP 흉내(stdio). 환경 변수 KOSIS_API_KEY가 맞아야 받는다.
script = work / "fake_stat_mcp.py"
script.write_text(f'''import json, os, sys
for line in sys.stdin:
    m = json.loads(line)
    if m.get("id") is None:
        continue
    if m["method"] == "initialize" and os.environ.get("KOSIS_API_KEY") != "{ENVKEY}":
        out = {{"jsonrpc": "2.0", "id": m["id"], "error": {{"code": -32001, "message": "bad key"}}}}
    elif m["method"] == "initialize":
        out = {{"jsonrpc": "2.0", "id": m["id"], "result": {{"protocolVersion": "2025-06-18", "capabilities": {{}}, "serverInfo": {{"name": "fake-stat"}}}}}}
    else:
        out = {{"jsonrpc": "2.0", "id": m["id"], "result": {{"tools": [{{"name": "a"}}, {{"name": "b"}}, {{"name": "c"}}]}}}}
    sys.stdout.write(json.dumps(out) + "\\n")
    sys.stdout.flush()
''', encoding="utf-8")

(app / "saia.json").write_text(json.dumps({
    "port": 18922, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "agents": {"gemini": {"cmd": [sys.executable, fake, "--nohttp"]}, "claude": {"cmd": [sys.executable, fake]},
               "codex": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18922"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(json.loads(e.read().decode())["error"]) from None


def servers_of(chat):
    """가짜 에이전트가 받은 mcpServers(이름, 종류, 명령)."""
    end = time.time() + 30
    while time.time() < end and not any(x["id"] == chat["id"] and x["status"] == "idle" for x in call("/api/state")["chats"]):
        time.sleep(0.2)
    call("/api/chat/prompt", {"id": chat["id"], "text": "서버 목록 보여 줘"})
    while time.time() < end:
        logs = list((app / "runtime" / "logs").glob(f"*_{chat['id']}.stderr.log"))
        if logs and "servers=" in logs[0].read_text(encoding="utf-8"):
            return {s["name"]: s for s in json.loads(logs[0].read_text(encoding="utf-8").split("servers=")[1].splitlines()[0])}
        time.sleep(0.2)
    raise AssertionError("서버 목록이 오지 않음")


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    st = call("/api/tools")
    assert {a["id"] for a in st["mcp_agents"]} >= {"claude", "codex", "gemini", "local"}, st["mcp_agents"]

    # 1) 주소 + 머리글
    r = call("/api/tools/mcp/add", {"name": "kosis", "text": "http://127.0.0.1:18921/mcp", "extra": f"X-API-Key: {KEY}",
                                    "agents": ["claude", "gemini"]})["added"][0]
    assert r["check"]["ok"] and r["check"]["tools"] == 2 and r["header_names"] == ["X-API-Key"], r
    print("주소로 추가:", r["check"]["detail"])
    bad = call("/api/tools/mcp/add", {"name": "kosis-bad", "text": "http://127.0.0.1:18921/mcp", "agents": ["claude"]})["added"][0]
    assert bad["check"]["ok"] is False and "401" in bad["check"]["detail"], bad
    print("키 없이:", bad["check"]["detail"])

    # 2) 실행 명령 + 환경 변수(이름은 명령에서 정함)
    r = call("/api/tools/mcp/add", {"text": f'"{sys.executable}" "{script}"', "extra": f"KOSIS_API_KEY={ENVKEY}", "agents": ["claude", "codex"]})["added"][0]
    assert r["name"] == "fake_stat_mcp" and r["check"]["ok"] and r["check"]["tools"] == 3 and r["env_names"] == ["KOSIS_API_KEY"], r
    print("명령으로 추가:", r["name"], r["check"]["detail"])

    # 3) 안내서의 설정 JSON을 그대로
    cfg = {"mcpServers": {"stat2": {"command": sys.executable, "args": [str(script)], "env": {"KOSIS_API_KEY": "wrong"}}}}
    r = call("/api/tools/mcp/add", {"text": json.dumps(cfg), "agents": ["codex"]})["added"][0]
    assert r["name"] == "stat2" and r["check"]["ok"] is False and "bad key" in r["check"]["detail"], r
    print("설정 JSON으로 추가(틀린 키):", r["check"]["detail"])

    # 4) 화면에는 키를 보내지 않는다
    st = call("/api/tools")
    text = json.dumps(st)
    assert KEY not in text and ENVKEY not in text, "키가 화면으로 나감"
    assert {t["name"] for t in st["mine"] if t["kind"] == "mcp"} == {"kosis", "kosis-bad", "fake_stat_mcp", "stat2"}
    print("화면에는 키 이름만 보냄")

    # 5) 대화를 열 때 고른 에이전트에만 붙인다. http를 못 받는 에이전트(Gemini 자리)는 다리로
    p = call("/api/project/create", {"name": "mcp", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    sv = servers_of(c)
    assert sv["kosis"]["type"] == "http" and sv["fake_stat_mcp"]["command"] and "stat2" not in sv, sv
    g = call("/api/chat/open", {"project": p["id"], "agent": "gemini"})
    sv = servers_of(g)
    assert sv["kosis"]["command"] and not sv["kosis"]["type"] and "fake_stat_mcp" not in sv, sv
    print("Claude 자리: 주소(http)와 명령(stdio)으로 받음 / Gemini 자리: 주소는 다리로 받음")

    # 6) 다리가 X-API-Key 같은 머리글도 넘기는지
    br = subprocess.run([sys.executable, str(SRC / "saia_bridge.py"), "http://127.0.0.1:18921/mcp"], capture_output=True, timeout=30,
                        input=(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}) + "\n").encode(),
                        env=dict(os.environ, SAIA_BRIDGE_HEADERS=json.dumps({"X-API-Key": KEY})))
    out = json.loads(br.stdout.decode().splitlines()[0])
    assert out["result"]["serverInfo"]["name"] == "fake-kosis", out
    print("다리: 다른 머리글도 넘김")

    # 7) 쓰는 에이전트 바꾸기, 다시 확인, 제거
    r = call("/api/tools/agents", {"name": "kosis", "agents": ["codex"]})
    assert r["agents"] == ["codex"], r
    r = call("/api/tools/mcp/check", {"name": "fake_stat_mcp"})
    assert r["check"]["ok"] and r["check"]["tools"] == 3, r
    call("/api/tools/remove", {"name": "kosis-bad"})
    assert "kosis-bad" not in {t["name"] for t in call("/api/tools")["mine"]}
    for body, word in ((({"text": "", "agents": ["claude"]}), "넣으세요"), ({"text": "http://x.y/mcp", "agents": []}, "에이전트"),
                       ({"name": "saia-x", "text": "http://x.y/mcp", "agents": ["claude"]}, "다른 이름")):
        try:
            call("/api/tools/mcp/add", body)
            raise AssertionError("거절되어야 함")
        except RuntimeError as e:
            assert word in str(e), e
    print("에이전트 바꾸기, 다시 확인, 제거, 잘못된 입력 거절")
    print("MCP 서버 시험 통과")
finally:
    srv.terminate()
    msrv.shutdown()
