"""뒤로 돌려놓은 일 시험: 도구가 일을 뒤로 돌려놓고 끝나면 '뒤에서 일하는 중'으로 두고, 이어서 일하다가 답을 기다리는 도구가 열려 있는 동안은 끝내지 않는지."""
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
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-bg-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18799, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "late_quiet_seconds": 1.5,
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"claude": {"cmd": [sys.executable, fake, "--bg"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18799"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def wait_for(pred, t=20):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)

    def sse():
        with urllib.request.urlopen(base + "/api/events", timeout=60) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    e = json.loads(line[6:])
                    events.append(e)
                    if e["kind"] == "permission":
                        threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "뒤로 돌린 일", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/prompt", {"id": c["id"], "text": "질문"})
    end1 = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "turn_end")
    bg = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "background")
    assert bg["t"] >= end1["t"] and "하위 에이전트" in bg["detail"], bg
    print("차례를 마친 뒤: 하위 에이전트 작업 중")
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "late_start")
    end2 = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "turn_end" and e.get("stop") == "late", 30)
    idle = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle" and e["t"] >= end2["t"])
    lates = [e for e in events if e["chat"] == c["id"] and e["kind"] == "turn_end" and e.get("stop") == "late"]
    assert len(lates) == 1, f"답을 기다리는 동안 끝났다가 다시 일함: {len(lates)}"
    tail = [e for e in events if e["chat"] == c["id"] and e["kind"] == "update" and e["update"].get("sessionUpdate") == "agent_message_chunk"]
    assert end2["t"] >= tail[-1]["t"], "마지막 글보다 먼저 끝남"
    print(f"이어서 일한 뒤: 답을 기다리는 도구가 열린 동안({4}초) 끝내지 않고, 마지막 글 뒤에 쉬는 중으로 돌아옴")
    st = [x for x in call("/api/state")["chats"] if x["id"] == c["id"]][0]["status"]
    assert st == "idle", st
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
