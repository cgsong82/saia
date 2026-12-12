"""SAIA를 껐다 켜도 닫지 않은 대화가 되살아나고, 글을 보내면 이어서 켜지는지 시험한다.

DeepSeek 자리에는 세션 불러오기를 지원하는 가짜 에이전트를, Claude Code 자리에는 지원하지 않는 가짜 에이전트를 둔다.
"""
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-restart-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18793, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"local": {"cmd": [sys.executable, fake, "--load"]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18793"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def start_server():
    srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
    for _ in range(60):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)

    def sse():
        try:
            with urllib.request.urlopen(base + "/api/events", timeout=120) as r:
                for raw in r:
                    line = raw.decode().strip()
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
        except Exception:
            pass
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    return srv


def wait_for(pred, t=15):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


def ask(cid, text):
    n = len(events)
    call("/api/chat/prompt", {"id": cid, "text": text})
    perm = wait_for(lambda e: e in events[n:] and e["chat"] == cid and e["kind"] == "permission")
    call("/api/chat/permission", {"id": cid, "pid": perm["pid"], "option": "a1"})
    wait_for(lambda e: e in events[n:] and e["chat"] == cid and e["kind"] == "turn_end")
    return "".join(e["update"]["content"]["text"] for e in events[n:] if e["chat"] == cid and e["kind"] == "update"
                   and e["update"].get("sessionUpdate") == "agent_message_chunk")


srv = start_server()
try:
    p = call("/api/project/create", {"name": "되살리기", "grade": "공개", "purpose": "", "location": ""})
    a = call("/api/chat/open", {"project": p["id"], "agent": "local"})
    b = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    for c in (a, b):
        wait_for(lambda e, c=c: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")
        ask(c["id"], "첫 질문")
    srv.send_signal(signal.SIGINT)   # 앱을 끄는 것처럼(에이전트를 모두 끄고 닫는다)
    srv.wait(10)
    for c in (a, b):   # 앱을 끄면서 끈 에이전트는 기록에 '꺼졌습니다(종료 코드 …)'로 남기지 않는다
        lg = next((Path(p["path"]) / ".saia" / "chats").glob(f"*_{c['id']}.jsonl")).read_text(encoding="utf-8")
        assert "종료 코드" not in lg, lg[-400:]

    log_a = next((Path(p["path"]) / ".saia" / "chats").glob(f"*_{a['id']}.jsonl"))
    with open(log_a, "a", encoding="utf-8") as f:
        f.write('{"chat": "' + a["id"] + '", "kind": "upd')   # 끄는 순간 반쯤 써진 줄
    events.clear()
    srv = start_server()
    st = {c["id"]: c for c in call("/api/state")["chats"]}
    assert st[a["id"]]["status"] == "suspended" and st[b["id"]]["status"] == "suspended", st
    assert len(call(f"/api/chat/events?id={a['id']}")) > 5
    print("다시 켠 뒤 대화:", [(c["title"], c["status"]) for c in st.values()])
    if os.environ.get("SHOT"):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            pg = br.new_page(viewport={"width": 1280, "height": 800})
            pg.goto(base + "/")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.environ["SHOT"])
            br.close()

    ans = ask(a["id"], "둘째 질문")
    readies = [e for e in events if e["chat"] == a["id"] and e["kind"] == "ready"]
    ready, first_session = readies[-1], readies[0]["session"]
    assert ready["session"] == first_session and not ready["note"], ready   # 지난 세션을 불러왔고, 그때는 따로 알리지 않는다
    assert "(지난 대화 다시 보내기)" not in ans, ans
    print("세션 불러오기 지원: 같은 세션을 이어서 켬(알림 없음) / 답:", ans.splitlines()[0])

    ans = ask(b["id"], "둘째 질문")
    ready = [e for e in events if e["chat"] == b["id"] and e["kind"] == "ready"][-1]
    assert "이어 받지 못해" in ready["note"] and ans.startswith("[이전 대화 받음]"), (ready, ans)
    print("세션 불러오기 미지원:", ready["note"], "/ 답:", ans.splitlines()[0])

    call("/api/chat/close", {"id": b["id"]})
    srv.terminate()
    srv.wait(5)
    srv = start_server()
    left = [c["title"] for c in call("/api/state")["chats"]]
    assert left == ["DeepSeek"], left
    print("닫은 대화는 되살리지 않음:", left)

    # 꺼진 대화에서 마지막 질문 다시 시도: 세션을 불러올 수 있으면 그 세션을 불러와 같은 세션에서 다시 한다
    n = len(events)
    try:
        call("/api/chat/retry", {"id": a["id"], "at": 1})
    except urllib.error.HTTPError as e:
        raise AssertionError(e.read().decode()) from None
    perm = wait_for(lambda e: e in events[n:] and e["chat"] == a["id"] and e["kind"] == "permission")
    call("/api/chat/permission", {"id": a["id"], "pid": perm["pid"], "option": "a1"})
    wait_for(lambda e: e in events[n:] and e["chat"] == a["id"] and e["kind"] == "turn_end")
    ready = [e for e in events[n:] if e["chat"] == a["id"] and e["kind"] == "ready"][-1]
    log = next((app / "runtime" / "logs").glob(f"local_{a['id']}.stderr.log")).read_text(encoding="utf-8")
    last = [l[8:-2] for l in log.splitlines() if l.startswith("PROMPT<<")][-1]
    assert ready["session"] == first_session and last.startswith("[다시 시도]") and "[이전 대화]" not in last and last.endswith("둘째 질문"), (ready, last)
    print("꺼진 대화에서 마지막 질문 다시 시도: 지난 세션을 불러와 같은 세션에서 다시 함")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
