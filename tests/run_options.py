"""모델·추론 수준·모드 고르기 시험: 새 방식(configOptions)과 예전 방식(models·modes), 원내 모델 숨김, 기억과 되살리기."""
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
work = Path(tempfile.mkdtemp(prefix="saia-opt-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18795, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"claude": {"cmd": [sys.executable, fake, "--config", "--load", "--noloadopts"]}, "local": {"cmd": [sys.executable, fake, "--config"]},
               "codex": {"cmd": [sys.executable, fake, "--legacy"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18795"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def start():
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
                        e = json.loads(line[6:])
                        events.append(e)
                        if e["kind"] == "permission":
                            threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()
        except Exception:
            pass
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    return srv


def opts(cid, after=0, t=10):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events[after:] if e["chat"] == cid and e["kind"] == "options"]
        if hit:
            return {o["id"]: o["value"] for o in hit[-1]["options"]}
        time.sleep(0.1)
    raise AssertionError("설정 알림이 오지 않음")


def ready(cid, after=0):
    end = time.time() + 15
    while time.time() < end:
        if any(e["chat"] == cid and e["kind"] == "ready" for e in events[after:]):
            return
        time.sleep(0.1)
    raise AssertionError("준비되지 않음")


srv = start()
try:
    p = call("/api/project/create", {"name": "설정", "grade": "공개", "purpose": "", "location": ""})
    a = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    ready(a["id"])
    print("처음 설정:", opts(a["id"]))
    n = len(events)
    call("/api/chat/option", {"id": a["id"], "config": "model", "value": "m-b"})
    assert opts(a["id"], n)["model"] == "m-b"
    n = len(events)
    call("/api/chat/option", {"id": a["id"], "config": "effort", "value": "high"})
    o = opts(a["id"], n)
    assert o["effort"] == "high" and o["model"] == "m-b", o
    print("바꾼 뒤:", o, "/ 기억:", json.loads((app / "runtime" / "choices.json").read_text(encoding="utf-8")))
    n = len(events)
    a2 = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    ready(a2["id"], n)
    o2 = opts(a2["id"], n)
    assert o2["model"] == "m-b" and o2["effort"] == "high" and o2["mode"] == "default", o2
    print("새 Claude 채팅은 마지막 고른 값으로 시작:", o2)
    d = call("/api/chat/open", {"project": p["id"], "agent": "local"})
    ready(d["id"])
    od = opts(d["id"])
    assert "model" not in od and "effort" in od, od
    print("원내 모델은 모델 고르기를 숨김:", od)
    c = call("/api/chat/open", {"project": p["id"], "agent": "codex"})
    ready(c["id"])
    print("예전 방식 에이전트:", opts(c["id"]))
    n = len(events)
    call("/api/chat/option", {"id": c["id"], "config": "__model", "value": "x2"})
    assert opts(c["id"], n)["__model"] == "x2"
    call("/api/chat/option", {"id": a2["id"], "config": "mode", "value": "plan"})
    srv.terminate()
    srv.wait(5)

    events.clear()
    srv = start()
    call("/api/chat/option", {"id": a["id"], "config": "effort", "value": "low"})   # 꺼진 채팅에서 고르기
    assert opts(a["id"])["effort"] == "low"
    n = len(events)
    call("/api/chat/prompt", {"id": a["id"], "text": "다시 켜기"})
    ready(a["id"], n)
    o = opts(a["id"], n)
    assert o["model"] == "m-b" and o["effort"] == "low", o
    n = len(events)
    call("/api/chat/prompt", {"id": a2["id"], "text": "다시 켜기"})
    ready(a2["id"], n)
    o2 = opts(a2["id"], n)
    assert o2["mode"] == "plan" and o2["model"] == "m-b" and o2["effort"] == "high", o2
    print("다시 켠 채팅은 그 채팅에서 고른 값을 다시 적용(불러올 때 설정을 안 알려 주는 에이전트 포함):", o)
    call("/api/chat/close", {"id": a2["id"]})
    past = call(f"/api/project/chats?id={p['id']}")
    hit = [x for x in past if x["id"] == a2["id"]]
    assert hit and hit[0]["turns"] == 1, past
    info = call("/api/chat/reopen", {"project": p["id"], "file": hit[0]["file"]})
    assert info["status"] == "suspended" and a2["id"] in [c["id"] for c in call("/api/state")["chats"]]
    print("지난 채팅:", [(x["title"], x["first"]) for x in past], "→ 다시 열기 확인")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
