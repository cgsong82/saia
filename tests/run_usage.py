"""모델 상태 창 시험: 쓰는 모델과 쓰지 않는 모델, 계정 사용량(Claude는 대화 중에 받은 값과 지난 기록, Codex는 자기 기록 파일)."""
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
work = Path(tempfile.mkdtemp(prefix="saia-usage-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "보관"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18802, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"local": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]},
               "codex": {"cmd": [sys.executable, fake, "--config"]}, "gemini": {"cmd": ["없는-명령-agy"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18802"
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
                events.append(json.loads(line[6:]))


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

    # 1) 정한 적이 없으면 설치된 모델만 쓰는 모델
    ag = call("/api/state")["agents"]
    assert ag["claude"]["use"] and ag["codex"]["use"] and not ag["gemini"]["use"], ag
    chk = call("/api/check")["agents"]
    assert chk["claude"]["use"] and not chk["gemini"]["use"] and chk["claude"]["usage"] is None and chk["codex"]["usage"] is None, chk
    print("처음: 설치된 모델만 쓰는 모델, 사용량 없음")

    # 2) 쓰지 않음으로 바꾸기, 다시 쓰기
    assert call("/api/agent/use", {"agent": "codex", "use": False})["ok"]
    assert not call("/api/state")["agents"]["codex"]["use"] and not call("/api/check")["agents"]["codex"]["use"]
    assert call("/api/agent/use", {"agent": "gemini", "use": True})["ok"]
    assert call("/api/state")["agents"]["gemini"]["use"]
    assert "모르는" in call("/api/agent/use", {"agent": "없는모델", "use": True}).get("error", "")
    call("/api/agent/use", {"agent": "codex", "use": True})
    print("쓰지 않음 ↔ 쓰기 바꾸기와 저장")

    # 3) Codex: 자기 기록 파일의 rate_limits
    day = app / "runtime" / "codex-home" / "sessions" / "2026" / "12" / "07"
    day.mkdir(parents=True)
    rl = {"limit_id": "codex", "primary": {"used_percent": 17.0, "window_minutes": 10080, "resets_at": 1796903157},
          "secondary": {"used_percent": 3.4, "window_minutes": 300, "resets_at": 1796700000}, "rate_limit_reached_type": None}
    (day / "rollout-2026-12-07T10-00-00-aaa.jsonl").write_text(
        json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {**rl, "primary": {**rl["primary"], "used_percent": 9.0}}}}) + "\n"
        + json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": None, "rate_limits": rl}}) + "\n"
        + json.dumps({"type": "response_item", "payload": {"text": "끝"}}) + "\n", encoding="utf-8")
    u = call("/api/check")["agents"]["codex"]["usage"]
    assert [(w["name"], w["pct"]) for w in u["windows"]] == [("이번 주", 17), ("5시간", 3)], u
    print("Codex 사용량:", u["windows"])

    # 4) Claude: 지난 채팅 기록에서 처음 한 번 찾아 온다
    p = call("/api/project/create", {"name": "사용량 시험", "grade": "공개", "purpose": "", "location": ""})
    logs = Path(p["path"]) / ".saia" / "chats"
    logs.mkdir(parents=True, exist_ok=True)
    old = {"kind": "update", "t": 1796600000, "update": {"sessionUpdate": "usage_update", "used": 5, "size": 9,
           "_meta": {"_claude/rateLimit": {"unifiedWindows": {"seven_day": {"utilization": 0.21, "resetsAt": 1797123600, "status": "allowed"}}}}}}
    (logs / "20261207-080000_claude_abcd1234.jsonl").write_text(json.dumps(old) + "\n", encoding="utf-8")
    u = call("/api/check")["agents"]["claude"]["usage"]
    assert u["windows"] == [{"name": "이번 주", "pct": 21, "resets": 1797123600, "limited": False}] and u["t"] == 1796600000, u
    print("Claude 사용량(지난 기록):", u["windows"])

    # 5) Claude: 대화 중에 받은 값으로 바뀌고, 다시 켜도 남는다
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "ready")
    n = len(events)
    call("/api/chat/prompt", {"id": c["id"], "text": "사용량"})
    wait_for(lambda e: e in events[n:] and e["chat"] == c["id"] and e["kind"] == "turn_end")
    u = call("/api/check")["agents"]["claude"]["usage"]
    assert [(w["name"], w["pct"]) for w in u["windows"]] == [("5시간", 42), ("이번 주", 23)], u
    assert json.loads((app / "runtime" / "usage.json").read_text(encoding="utf-8"))["claude"]["windows"][1]["pct"] == 23
    print("Claude 사용량(대화 중):", [(w["name"], w["pct"]) for w in u["windows"]])
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
