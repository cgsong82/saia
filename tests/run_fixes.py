"""배포 전 점검에서 나온 문제 시험: 같은 폴더를 다른 설정으로 다시 등록, 붙일 수 있는 파일 수, 켜지는 중인 작업자에게 맡긴 일을 멈춤으로 취소."""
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
work = Path(tempfile.mkdtemp(prefix="saia-fixes-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "보관"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18803, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"local": {"cmd": [sys.executable, fake, "--slowinit"]}, "claude": {"cmd": [sys.executable, fake]},
               "codex": {"cmd": [sys.executable, fake, "--config"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18803"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


def sse():
    with urllib.request.urlopen(base + "/api/events", timeout=300) as r:
        for raw in r:
            line = raw.decode().strip()
            if line.startswith("data: "):
                e = json.loads(line[6:])
                events.append(e)
                if e["kind"] == "permission":   # 작업자의 허락 요청은 허락한다
                    threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()


def wait_for(pred, t=40):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in list(events) if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)

    # 1) 같은 폴더를 다른 설정으로 다시 등록하면 거절하고, 같은 설정이면 그 과제를 돌려준다
    p = call("/api/project/create", {"name": "점검 시험", "grade": "공개", "purpose": "", "location": ""})
    r = call("/api/project/add", {"name": "", "path": p["path"], "grade": "비공개", "purpose": ""})
    assert "이미 「점검 시험」 과제로 등록된 폴더" in r.get("error", "") and "외부 모델 허용" in r["error"] and "로컬 모델만" in r["error"], r
    assert [x["grade"] for x in call("/api/state")["projects"]] == ["공개"]
    assert call("/api/project/add", {"name": "", "path": p["path"], "grade": "공개", "purpose": ""})["id"] == p["id"]
    print("다시 등록:", r["error"])

    # 2) 붙일 수 있는 파일 수를 넘으면 거절한다(말없이 자르지 않음)
    assert call("/api/state")["max_files"] == 10
    a = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "ready")
    for i in range(11):
        (Path(p["path"]) / "results" / f"자료{i}.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    r = call("/api/chat/prompt", {"id": a["id"], "text": "비교해 줘", "files": [f"results/자료{i}.csv" for i in range(11)]})
    assert "10개까지" in r.get("error", "") and "11개" in r["error"], r
    assert not any(e["chat"] == a["id"] and e["kind"] == "user" for e in events)
    print("파일 11개:", r["error"])

    # 3) 켜는 중인 작업자에게 맡긴 일은 멈춤을 누르면 넘기지 않는다
    n = len(events)
    assert call("/api/chat/prompt", {"id": a["id"], "text": "내부 작업 역할 맡겨"}).get("ok")
    w = wait_for(lambda e: e in events[n:] and e["kind"] == "opened" and e.get("parent") == a["id"])
    assert [c["status"] for c in call("/api/state")["chats"] if c["id"] == w["chat"]] == ["starting"]
    call("/api/chat/cancel", {"id": a["id"]})
    end = wait_for(lambda e: e in events[n:] and e["chat"] == a["id"] and e["kind"] == "turn_end", 30)
    said = "".join(e["update"]["content"]["text"] for e in events[n:] if e["chat"] == a["id"] and e["kind"] == "update"
                   and e["update"].get("sessionUpdate") == "agent_message_chunk")
    assert "취소" in said, said
    wait_for(lambda e: e["chat"] == w["chat"] and e["kind"] == "ready", 20)   # 작업자는 나중에 켜지지만
    time.sleep(2)
    assert not any(e["chat"] == w["chat"] and e["kind"] == "user" for e in events), "멈춘 일이 작업자에게 넘어감"
    print("멈춤:", said[:60], "| 작업자는 켜졌지만 일을 받지 않음")

    # 4) 멈추지 않으면 켜지는 중인 작업자도 일을 받는다(늦게 켜지는 작업자에게 맡기는 기능은 그대로)
    n = len(events)
    call("/api/chat/close", {"id": w["chat"]})
    assert call("/api/chat/prompt", {"id": a["id"], "text": "내부 작업 역할 맡겨"}).get("ok")
    w2 = wait_for(lambda e: e in events[n:] and e["kind"] == "opened" and e.get("parent") == a["id"])
    wait_for(lambda e: e in events[n:] and e["chat"] == a["id"] and e["kind"] == "turn_end", 40)
    assert any(e["chat"] == w2["chat"] and e["kind"] == "user" for e in events)
    print("멈추지 않으면: 늦게 켜진 작업자가 일을 받음")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
