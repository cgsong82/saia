"""Codex 전용 기록 폴더(CODEX_HOME)와 화면 로그인, 채팅 이름·지난 채팅 목록 시험."""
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
work = Path(tempfile.mkdtemp(prefix="saia-auth-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18796, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"codex": {"cmd": [sys.executable, fake, "--needauth"]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18796"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def wait_for(pred, t=15):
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
        with urllib.request.urlopen(base + "/api/events", timeout=120) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    e = json.loads(line[6:])
                    events.append(e)
                    if e["kind"] == "permission":
                        threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "로그인", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "codex"})
    need = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "auth_required")
    assert [m["id"] for m in need["methods"]] == ["chatgpt"], need   # API 키 로그인은 보이지 않는다
    assert [x for x in call("/api/state")["chats"] if x["id"] == c["id"]][0]["status"] == "auth"
    if os.environ.get("SHOT"):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            pg = br.new_page(viewport={"width": 1280, "height": 700})
            pg.goto(base + "/")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=os.environ["SHOT"])
            br.close()
    call("/api/chat/auth", {"id": c["id"], "method": "chatgpt"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "ready")
    home = app / "runtime" / "codex-home"
    err = next((app / "runtime" / "logs").glob(f"codex_{c['id']}.stderr.log")).read_text(encoding="utf-8")
    assert home.is_dir() and f"CODEX_HOME={home}" in err, err
    print("Codex 전용 기록 폴더:", home.relative_to(app), "/ 로그인 단추로 로그인 후 시작")
    # 채팅 이름과 지난 채팅
    a = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/prompt", {"id": a["id"], "text": "2020년 65세 이상 1인가구 수\n둘째 줄"})
    wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "turn_end")
    st = [x for x in call("/api/state")["chats"] if x["id"] == a["id"]][0]
    assert st["name"] == "2020년 65세 이상 1인가구 수", st
    call("/api/chat/close", {"id": a["id"]})
    past = call(f"/api/project/chats?id={p['id']}")
    assert past and past[0]["first"] == "2020년 65세 이상 1인가구 수" and past[0]["t"] > 0, past
    assert call("/api/state")["agents"]["codex"]["mark"] == "X"
    print("채팅 이름:", st["name"], "/ 지난 채팅:", [(x["title"], x["first"]) for x in past])
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
