"""차례가 끝난 뒤에도 에이전트가 글을 보내면 '일하는 중'으로 돌렸다가, 조용해지면 끝내는지 시험."""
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
work = Path(tempfile.mkdtemp(prefix="saia-late-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18799, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "late_quiet_seconds": 2,
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"claude": {"cmd": [sys.executable, fake, "--late"]}}}), encoding="utf-8")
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


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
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
    p = call("/api/project/create", {"name": "늦은 글", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/prompt", {"id": c["id"], "text": "질문"})
    end1 = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "turn_end")
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "late_start")
    st = [x for x in call("/api/state")["chats"] if x["id"] == c["id"]][0]["status"]
    assert st == "working", st
    try:
        call("/api/chat/prompt", {"id": c["id"], "text": "끼어들기"})
        raise AssertionError("일하는 중에 새 글을 받음")
    except urllib.error.HTTPError:
        pass
    end2 = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "turn_end" and e.get("stop") == "late")
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle" and e["t"] >= end2["t"])
    print(f"늦은 글: 첫 끝 뒤 '일하는 중'으로 돌렸다가 {end2['t'] - end1['t']:.1f}초 뒤 마무리하고 쉬는 상태로 돌아옴")

    # 쉬는 동안 에이전트가 대화를 요약해 줄이면(0.6.10): '일하는 중'으로 돌리지 않고, 늦은 차례도 만들지 않으며, 한 줄 기록만 남긴다
    call("/api/chat/prompt", {"id": c["id"], "text": "요약 시험"})
    end3 = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "turn_end" and e["t"] > end2["t"])
    cmp = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "compacted")
    assert cmp["pre"] == 214833 and cmp["post"] == 13439 and cmp["trigger"] == "idle", cmp
    time.sleep(3)   # 조용한 시간(2초)보다 오래 기다린다
    after = [e for e in events if e["chat"] == c["id"] and e["t"] > end3["t"]]
    assert not [e for e in after if e["kind"] in ("late_start", "turn_end") or (e["kind"] == "status" and e["status"] != "idle")], after
    st = [x for x in call("/api/state")["chats"] if x["id"] == c["id"]][0]["status"]
    assert st == "idle", st
    print("쉬는 동안의 대화 요약: 일하는 중으로 돌리지 않고 요약 기록만 남김")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
