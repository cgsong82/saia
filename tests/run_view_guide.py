"""화면 문법 안내가 바뀐 뒤(업데이트)의 알림 시험. 시험용 에이전트에게는 허락을 묻지 않는 질문(파일 알려줘)만 보낸다.
- 예전 안내를 받은 대화에는 다음 질문 앞에 한 번만 알림을 붙여, 새 안내를 받게 한다.
- 지금 안내를 받은 대화와 안내를 받은 적이 없는 대화에는 붙이지 않는다.
- 0.4.0 전의 기록(버전을 적지 않고 도구만 부른 차례)은 예전 안내로 본다."""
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
sys.path.insert(0, str(SRC))
import saia  # noqa: E402

# 1) 기록만 보고 가리는 규칙
call_old = {"kind": "update", "update": {"sessionUpdate": "tool_call", "title": "saia-chat: chat_view_guide"}}
user = {"kind": "user", "text": "질문"}
assert not saia.stale_view_guide([user, {"kind": "turn_end"}], "v2"), "안내를 받은 적이 없는 대화"
assert saia.stale_view_guide([user, call_old, user], "v2"), "0.4.0 전에 도구만 부른 대화는 예전 안내"
assert not saia.stale_view_guide([user, call_old, {"kind": "view_guide", "version": "v2"}, user], "v2"), "지금 안내를 받은 대화"
assert not saia.stale_view_guide([user, {"kind": "view_guide", "version": "v2"}, call_old, user], "v2"), "같은 차례에서 도구 알림이 늦게 와도 지금 안내"
assert saia.stale_view_guide([user, {"kind": "view_guide", "version": "v1"}, user], "v2"), "버전이 바뀐 안내"
assert not saia.stale_view_guide([user, call_old, user, {"kind": "view_guide_note", "version": "v2"}, user], "v2"), "알림은 한 번만"
print("기록 규칙: 받은 적 없음, 예전 안내, 지금 안내, 알림 뒤를 가림")

# 2) 실제 대화: 안내를 받은 뒤 안내가 바뀌면 다음 질문에 한 번만 알린다
work = Path(tempfile.mkdtemp(prefix="saia-guide-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18817, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18817"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def turns(cid):
    return len([e for e in events if e["chat"] == cid and e["kind"] == "turn_end"])


def ask(cid, text):
    n = turns(cid)
    call("/api/chat/prompt", {"id": cid, "text": text})
    end = time.time() + 30
    while time.time() < end:
        if turns(cid) > n and any(e["chat"] == cid and e["kind"] == "status" and e.get("status") == "idle" for e in events[-5:]):
            return
        time.sleep(0.1)
    raise AssertionError("답이 오지 않음: " + text)


def last_prompt(cid):
    f = next((app / "runtime" / "logs").glob(f"claude_{cid}.stderr.log"))
    return [l[8:-2] for l in f.read_text(encoding="utf-8").splitlines() if l.startswith("PROMPT<<")][-1]


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_NO_UPDATE="1", SAIA_NO_PROBE="1"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)

    def sse():
        with urllib.request.urlopen(base + "/api/events", timeout=120) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
    threading.Thread(target=sse, daemon=True).start()
    p = call("/api/project/create", {"name": "안내 시험", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    cid = c["id"]
    end = time.time() + 20
    while time.time() < end and not any(e["chat"] == cid and e["kind"] == "status" and e.get("status") == "idle" for e in events):
        time.sleep(0.1)

    ask(cid, "파일 알려줘")
    assert "[앱 알림]" not in last_prompt(cid), "안내를 받은 적이 없는데 알림을 붙임"
    ask(cid, "화면 안내 받아")
    got = [e for e in events if e["chat"] == cid and e["kind"] == "view_guide"]
    assert got and got[-1]["version"] == saia.view_guide_version(), got
    ask(cid, "파일 알려줘")
    assert "[앱 알림]" not in last_prompt(cid), "지금 안내를 받았는데 알림을 붙임"
    print("안내를 받으면 그 버전을 기록하고, 같은 버전이면 알리지 않음")

    guide = app / "web" / "view-guide.md"
    guide.write_text(guide.read_text(encoding="utf-8") + "\n- 새 규칙(시험)\n", encoding="utf-8")   # 업데이트로 안내가 바뀐 것처럼
    ask(cid, "파일 알려줘")
    first = last_prompt(cid)
    assert first.startswith("[앱 알림]") and "chat_view_guide" in first and first.endswith("파일 알려줘"), first[:200]
    ask(cid, "파일 알려줘")
    assert "[앱 알림]" not in last_prompt(cid), "알림을 두 번 붙임"
    print("안내가 바뀐 뒤 첫 질문에만 알림을 붙임:", first.split("⏎")[1][:60], "…")
    print("모든 시험 통과")
finally:
    srv.terminate()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
