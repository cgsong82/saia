"""다시 시도·고쳐 보내기: 마지막 질문은 같은 세션에서 버린 답을 돌아보며 다시 하고, 앞쪽 질문은 새 세션에서 앞의 대화만 넘긴다.
버린 대화에서 만든 파일은 알려 주고, 꺼진 채팅에서도 된다."""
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
import saia  # noqa: E402

work = Path(tempfile.mkdtemp(prefix="saia-retry-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18805, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"], "gates": [], "project_venv": False,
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
    sid = [e for e in events if e["chat"] == c["id"] and e["kind"] == "ready"][-1]["session"]

    # 1) 마지막 질문을 고쳐 보내기: 같은 세션에서, 버린 답을 돌아보라는 안내와 함께 보낸다(지난 대화를 글로 다시 넘기지 않는다)
    call("/api/chat/retry", {"id": c["id"], "at": 1, "text": "둘째 질문 고침"})
    turn(c["id"], 3)
    last = prompts(c["id"])[-1]
    assert last.startswith("[다시 시도]") and "고쳐서 다시 보냈다" in last and "바로 앞의 답은 사람이 버렸다" in last, last
    assert "[이전 대화]" not in last and last.endswith("둘째 질문 고침"), last
    ready = [e for e in events if e["chat"] == c["id"] and e["kind"] == "ready"][-1]
    assert ready.get("retry") and ready["session"] == sid and "같은 세션" in ready["note"], ready
    vis = saia.visible_events(call(f"/api/chat/events?id={c['id']}"))
    assert [e["text"] for e in vis if e["kind"] == "user"] == ["첫 질문 가", "둘째 질문 고침"]
    print("마지막 질문 고쳐 보내기: 같은 세션에서 다시 하고, 버린 답을 돌아보라는 안내를 붙임")

    # 2) 파일을 만든 마지막 질문을 다시 시도: 버린 답에서 만든 파일을 알려 준다
    call("/api/chat/prompt", {"id": c["id"], "text": "그림 그려 줘"})
    turn(c["id"], 4)
    call("/api/chat/retry", {"id": c["id"], "at": 2})
    turn(c["id"], 5)
    last = prompts(c["id"])[-1]
    assert "이 질문을 다시 보냈다" in last and "- results/chart.html" in last and "덮어쓰지 말고 새 이름으로" in last and last.endswith("그림 그려 줘"), last
    print("파일을 만든 답을 다시 시도: 버린 답에서 만든 파일 목록과 덮어쓰지 말라는 안내를 붙임")

    # 3) 앞쪽 질문 다시 시도: 새 세션에서 그 앞의 대화만 글로 넘기고, 뒤에서 만든 파일을 알려 준다
    call("/api/chat/retry", {"id": c["id"], "at": 1})
    turn(c["id"], 6)
    last = prompts(c["id"])[-1]
    assert last.startswith("[이전 대화]") and "첫 질문 가" in last and "그림 그려 줘" not in last.split("[다시 시도]")[0], last
    assert "이 질문부터 다시 작업한다" in last and "- results/chart.html" in last and last.endswith("둘째 질문 고침"), last
    ready = [e for e in events if e["chat"] == c["id"] and e["kind"] == "ready"][-1]
    assert ready.get("retry") and "새로 시작" in ready["note"], ready
    vis = saia.visible_events(call(f"/api/chat/events?id={c['id']}"))
    assert [e["text"] for e in vis if e["kind"] == "user"] == ["첫 질문 가", "둘째 질문 고침"]
    print("앞쪽 질문 다시 시도: 새 세션에서 앞의 대화만 넘기고, 뒤에서 만든 파일을 알려 줌")

    call("/api/chat/retry", {"id": c["id"], "at": 0})
    turn(c["id"], 7)
    last = prompts(c["id"])[-1]
    assert "[이전 대화]" not in last and last.startswith("[다시 시도]") and last.endswith("첫 질문 가"), last
    print("첫 글 다시 시도: 앞의 대화 없이 새로 시작")
    try:
        call("/api/chat/retry", {"id": c["id"], "at": 5})
        raise AssertionError("없는 글은 거절해야 함")
    except RuntimeError as e:
        assert "그런 글이 없습니다" in str(e)

    # 4) 꺼진 채팅(닫았다가 다시 연 채팅)에서 마지막 질문 다시 시도: 세션을 불러오지 못하는 에이전트면 지난 대화를 글로 넘긴다
    call("/api/chat/prompt", {"id": c["id"], "text": "셋째 질문 다"})
    turn(c["id"], 8)
    call("/api/chat/close", {"id": c["id"]})
    past = call(f"/api/project/chats?id={p['id']}")
    r = call("/api/chat/reopen", {"project": p["id"], "file": past[0]["file"]})
    assert r["status"] == "suspended", r
    n_end = len([x for x in events if x["chat"] == r["id"] and x["kind"] == "turn_end"])
    n_ready = len([x for x in events if x["chat"] == r["id"] and x["kind"] == "ready"])
    call("/api/chat/retry", {"id": r["id"], "at": 1, "text": "셋째 질문 고침"})
    wait_for(lambda e: e["chat"] == r["id"] and e["kind"] == "ready" and len([x for x in events if x["chat"] == r["id"] and x["kind"] == "ready"]) > n_ready)
    turn(r["id"], n_end + 1)
    last = prompts(r["id"])[-1]
    assert last.startswith("[이전 대화]") and "첫 질문 가" in last and "셋째 질문 다" not in last, last
    assert last.count("셋째 질문 고침") == 1 and last.endswith("셋째 질문 고침") and "바로 앞의 답은 사람이 버렸다" in last, last
    print("꺼진 채팅에서 마지막 질문 다시 시도: 지난 대화를 한 번만 넘기고(질문이 겹치지 않음) 다시 시도 안내를 붙임")

    # 지난 대화를 글로 넘겨야 할 때 /로 시작하는 명령을 보내면, 명령은 그대로 보내고 지난 대화는 다음 질문에 붙인다
    call("/api/chat/close", {"id": r["id"]})
    past = call(f"/api/project/chats?id={p['id']}")
    r2 = call("/api/chat/reopen", {"project": p["id"], "file": past[0]["file"]})
    n_end = len([x for x in events if x["chat"] == r2["id"] and x["kind"] == "turn_end"])
    call("/api/chat/prompt", {"id": r2["id"], "text": "/compact"})
    turn(r2["id"], n_end + 1)
    assert prompts(r2["id"])[-1] == "/compact", prompts(r2["id"])[-1]
    call("/api/chat/prompt", {"id": r2["id"], "text": "넷째 질문 라"})
    turn(r2["id"], n_end + 2)
    last = prompts(r2["id"])[-1]
    assert last.startswith("[이전 대화]") and "셋째 질문 고침" in last and last.endswith("넷째 질문 라"), last
    print("명령(/compact)은 그대로 보내고, 지난 대화는 다음 질문에 붙여 넘김")

    # 5) 넘기는 글의 양: 문맥 크기를 알려 온 에이전트는 더 많이, 오래된 글부터 통째로 덜어 낸다
    ch = saia.Chat.__new__(saia.Chat)
    ch.title, ch.events = "Claude", []
    for k in range(60):
        ch.events += [{"kind": "user", "text": f"질문 {k} " + "가" * 2000, "meta": {}},
                      {"kind": "update", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": f"답 {k} " + "나" * 2000}}}]
    ch.events.append({"kind": "user", "text": "맡긴 일", "meta": {"from": "Codex"}})
    t = ch.transcript()
    assert len(t) <= 30100 and t.startswith("(이보다 앞의 대화는 길어서 뺐다)") and "\n\n사용자: 질문" in t and "Codex 채팅이 보낸 글: 맡긴 일" in t, t[:200]
    ch.events.append({"kind": "update", "update": {"sessionUpdate": "usage_update", "used": 1, "size": 1000000}})
    t2 = ch.transcript()
    assert 150000 < len(t2) <= 200100 and "질문 0 " not in t2 and "질문 59 " in t2, len(t2)
    print("넘기는 글: 문맥 크기를 모르면 3만 자, 100만 토큰이면", len(t2), "자, 오래된 글부터 통째로 덜고 다른 채팅의 글은 구분해 표시")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
