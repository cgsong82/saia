"""다시 시도·고쳐 보내기: 그 글부터 새 세션에서 다시 답하고, 앞의 대화만 넘기며, 버린 시도는 넘기지 않는다. 꺼진 채팅에서도 된다."""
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
sys.path.insert(0, str(SRC))
import saia as kira  # noqa: E402

work = Path(tempfile.mkdtemp(prefix="saia-retry-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18805, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"], "gates": [], "project_venv": False,
    "agents": {"local": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18805"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(json.loads(e.read().decode())["error"]) from None


def wait_for(pred, t=30):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


def turn(cid, n):
    return wait_for(lambda e: e["chat"] == cid and e["kind"] == "turn_end" and len([x for x in events if x["chat"] == cid and x["kind"] == "turn_end"]) >= n)


def prompts(cid):
    f = next((app / "runtime" / "logs").glob(f"local_{cid}.stderr.log"))
    return [l[8:-2] for l in f.read_text(encoding="utf-8").splitlines() if l.startswith("PROMPT<<")]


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
    p = call("/api/project/create", {"name": "다시시도", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "local"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/prompt", {"id": c["id"], "text": "첫 질문 가"})
    turn(c["id"], 1)
    call("/api/chat/prompt", {"id": c["id"], "text": "둘째 질문 나"})
    turn(c["id"], 2)
    call("/api/chat/retry", {"id": c["id"], "at": 1, "text": "둘째 질문 고침"})
    turn(c["id"], 3)
    last = prompts(c["id"])[-1]
    assert last.startswith("[이전 대화]") and "첫 질문 가" in last and "둘째 질문 나" not in last and last.endswith("둘째 질문 고침"), last
    evs = call(f"/api/chat/events?id={c['id']}")
    vis = kira.visible_events(evs)
    assert [e["text"] for e in vis if e["kind"] == "user"] == ["첫 질문 가", "둘째 질문 고침"]
    assert any(e["kind"] == "ready" and e.get("retry") for e in vis)
    print("고쳐 보내기: 새 세션에서 앞의 대화(첫 질문)만 넘기고, 버린 시도(둘째 질문 나)는 넘기지 않음")
    call("/api/chat/retry", {"id": c["id"], "at": 0})
    turn(c["id"], 4)
    last = prompts(c["id"])[-1]
    assert not last.startswith("[이전 대화]") and last == "첫 질문 가", last
    vis = kira.visible_events(call(f"/api/chat/events?id={c['id']}"))
    assert [e["text"] for e in vis if e["kind"] == "user"] == ["첫 질문 가"]
    print("첫 글 다시 시도: 앞의 대화 없이 새로 시작, 뒤의 대화는 접힘")
    try:
        call("/api/chat/retry", {"id": c["id"], "at": 5})
        raise AssertionError("없는 글은 거절해야 함")
    except RuntimeError as e:
        assert "그런 글이 없습니다" in str(e)
    # 꺼진 채팅(닫았다가 다시 연 채팅)에서 다시 시도
    call("/api/chat/prompt", {"id": c["id"], "text": "셋째 질문 다"})
    turn(c["id"], 5)
    call("/api/chat/close", {"id": c["id"]})
    past = call(f"/api/project/chats?id={p['id']}")
    r = call("/api/chat/reopen", {"project": p["id"], "file": past[0]["file"]})
    assert r["status"] == "suspended", r
    n_end = len([x for x in events if x["chat"] == r["id"] and x["kind"] == "turn_end"])
    n_ready = len([x for x in events if x["chat"] == r["id"] and x["kind"] == "ready"])
    call("/api/chat/retry", {"id": r["id"], "at": 1, "text": "셋째 질문 고침"})
    ready = wait_for(lambda e: e["chat"] == r["id"] and e["kind"] == "ready" and len([x for x in events if x["chat"] == r["id"] and x["kind"] == "ready"]) > n_ready)
    assert "새로 시작" in ready["note"] and ready.get("retry"), ready
    turn(r["id"], n_end + 1)
    last = prompts(r["id"])[-1]
    assert "첫 질문 가" in last and "셋째 질문 다" not in last and last.endswith("셋째 질문 고침"), last
    print("꺼진 채팅에서 다시 시도: 이전 세션을 불러오지 않고 새로 시작, 앞의 대화만 넘김")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
