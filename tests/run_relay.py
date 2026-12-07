"""채팅끼리 일 주고받기(saia-chat) 시험: 맡기기와 답 돌려받기, 연쇄 금지, 횟수 상한, 대화기록."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-relay-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18794, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"local": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18794"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def sse():
    with urllib.request.urlopen(base + "/api/events", timeout=300) as r:
        for raw in r:
            line = raw.decode().strip()
            if line.startswith("data: "):
                e = json.loads(line[6:])
                events.append(e)
                if e["kind"] == "permission":   # 받는 쪽의 허락 요청은 사람이 허락했다고 친다
                    threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()


def wait_for(pred, t=40):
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
    wait_for(lambda e: e in events[n:] and e["chat"] == cid and e["kind"] == "turn_end")
    time.sleep(0.2)
    return "".join(e["update"]["content"]["text"] for e in events[n:] if e["chat"] == cid and e["kind"] == "update"
                   and e["update"].get("sessionUpdate") == "agent_message_chunk")


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
try:
    for _ in range(60):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "함께 일하기", "grade": "공개", "purpose": "", "location": ""})
    a = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    b = call("/api/chat/open", {"project": p["id"], "agent": "local"})
    for c in (a, b):
        r = wait_for(lambda e, c=c: e["chat"] == c["id"] and e["kind"] == "ready")
        assert r.get("chat_tool"), r
    # 1) 맡기고 답 돌려받기
    ans = ask(a["id"], "DeepSeek에게 맡겨")
    assert "DeepSeek 채팅의 답" in ans and "1,737,745" in ans, ans
    got = [e for e in events if e["chat"] == b["id"] and e["kind"] == "user"][-1]
    assert got["meta"]["by_agent"] and got["text"].startswith("[Claude에서 맡긴 일]"), got
    assert any(e["chat"] == b["id"] and e["kind"] == "relay_reply" for e in events)
    print("맡기고 답 받기:", ans[:70], "…")
    if os.environ.get("SHOT"):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            pg = br.new_page(viewport={"width": 1280, "height": 800})
            pg.goto(base + "/")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.environ["SHOT"] + "_a.png")
            pg.click(f".tab[data-tab='{b['id']}']")
            pg.wait_for_timeout(500)
            pg.screenshot(path=os.environ["SHOT"] + "_b.png")
            br.close()
    # 2) 맡은 일을 다시 넘기려 하면 거절
    ans = ask(a["id"], "연쇄로 맡겨")
    assert "넘길 수 없습니다" in ans, ans
    print("연쇄 금지: 받은 쪽이 다시 넘기려다 거절됨")
    # 3) 사람 질문 하나에 3번까지
    ans = ask(a["id"], "4번 맡겨")
    assert ans.count("DeepSeek 채팅의 답") == 3 and "횟수(3번)" in ans, ans
    print("횟수 상한: 3번 맡기고 4번째는 거절됨")
    # 4) 대화기록
    talk = (Path(p["path"]) / ".saia" / "conversation-log.md").read_text(encoding="utf-8")
    assert "Claude → DeepSeek (에이전트가 맡김)" in talk and "DeepSeek → Claude (답)" in talk
    print("대화기록 항목 수:", talk.count("\n## "))
    # 5) 열쇠 없이 /mcp 를 부르면 거절
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/mcp", data=b"{}", headers={"Content-Type": "application/json"}))
        raise AssertionError("열쇠 없이 통과")
    except urllib.error.HTTPError as e:
        assert e.code == 401
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
