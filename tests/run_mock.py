"""saia.py를 시험용 에이전트로 띄워 과제 만들기 → 채팅 → 허락 → 파일 쓰기 → 전달까지 확인한다."""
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
work = Path(tempfile.mkdtemp(prefix="saia-test-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18791, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"local": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
env = dict(os.environ, SAIA_API_KEY="test-key", SAIA_FAKE_PICK=str(work / "고른 폴더"))
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=env)
base = "http://127.0.0.1:18791"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


events = []


def sse():
    with urllib.request.urlopen(base + "/api/events", timeout=60) as r:
        for raw in r:
            line = raw.decode().strip()
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))


def wait_for(pred, t=15):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


try:
    for _ in range(50):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "시험 과제", "grade": "공개", "purpose": "모의 시험", "location": ""})
    folder = Path(p["path"])
    assert folder == work / "projects" / "시험 과제", folder
    picked = call("/api/pick-folder", {"initial": "", "title": "시험"})["path"]
    p2 = call("/api/project/create", {"name": "위치 지정", "grade": "공개", "purpose": "", "location": picked})
    assert Path(p2["path"]) == Path(picked) / "위치 지정", p2["path"]
    try:
        call("/api/project/create", {"name": "a/b", "grade": "공개", "purpose": "", "location": ""})
        raise AssertionError("잘못된 이름을 받아들임")
    except urllib.error.HTTPError as e:
        print("잘못된 이름:", json.loads(e.read())["error"])
    try:
        call("/api/chat/open", {"project": p["id"], "agent": "codex"})
        raise AssertionError("설치되지 않은 에이전트를 열었음")
    except urllib.error.HTTPError as e:
        msg = json.loads(e.read())["error"]
        assert "모델 상태 창에서 '설치'" in msg, msg
        print("설치 안 된 에이전트:", msg)
    logo = urllib.request.urlopen(base + "/brand-logo")
    assert logo.headers["Content-Type"] == "image/svg+xml" and b"<svg" in logo.read()
    assert b'rx="114"' in urllib.request.urlopen(base + "/brand-logo?icon=1").read()   # 앱 아이콘은 바탕이 있는 그림
    page = urllib.request.urlopen(base + "/").read().decode("utf-8")
    assert "<title>SAIA</title>" in page and "__APP__" not in page and "__LSP__" not in page and "__LOGOV__" not in page and "__ICONS__" not in page and 'sizes="256x256"' in page
    print("만들 위치 지정:", p2["path"], "/ 로고 응답 확인")
    names = sorted(x.name for x in folder.iterdir())
    print("과제 폴더:", names)
    assert {"CLAUDE.md", "AGENTS.md", "목적.md", "작업기록.md", ".mcp.json", "opencode.json", "결과", ".saia"} <= set(names)
    assert "GEMINI.md" not in names   # Gemini를 켜지 않았으면 깔지 않는다
    oc = json.loads((folder / "opencode.json").read_text(encoding="utf-8"))
    assert oc["model"] == "saia/test-model" and oc["provider"]["saia"]["options"]["baseURL"] == "http://127.0.0.1:9/api", oc
    assert oc["provider"]["saia"]["options"]["apiKey"] == "{env:SAIA_API_KEY}" and set(oc["mcp"]) == {"saia-synthpop", "saia-datasets", "saia-knpm", "saia-fiscalkr"}
    rules = (folder / "CLAUDE.md").read_text(encoding="utf-8")
    assert "{{" not in rules and "saia-chat" in rules and "saia-synthpop" in rules and "KIRA" not in rules and "\n\n\n" not in rules
    assert "{{" not in (folder / "작업기록.md").read_text(encoding="utf-8") and "로컬 모델만" not in rules
    c1 = call("/api/chat/open", {"project": p["id"], "agent": "local"})
    wait_for(lambda e: e["chat"] == c1["id"] and e["kind"] == "status" and e["status"] == "idle")
    ready = wait_for(lambda e: e["chat"] == c1["id"] and e["kind"] == "ready")
    print("준비:", ready.get("gates"), "곳 게이트")
    call("/api/chat/prompt", {"id": c1["id"], "text": "65세 이상 1인가구는?"})
    perm = wait_for(lambda e: e["chat"] == c1["id"] and e["kind"] == "permission")
    print("허락 요청 선택지:", [o["kind"] for o in perm["options"]])
    call("/api/chat/permission", {"id": c1["id"], "pid": perm["pid"], "option": "a1"})
    wait_for(lambda e: e["chat"] == c1["id"] and e["kind"] == "turn_end")
    assert (folder / "결과" / "test.md").exists(), "파일이 써지지 않음"
    text = "".join(e["update"]["content"]["text"] for e in events if e["chat"] == c1["id"] and e["kind"] == "update"
                   and e["update"].get("sessionUpdate") == "agent_message_chunk")
    print("답:", text.replace("\n", " / "))
    c2 = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c2["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/forward", {"from": c1["id"], "to": c2["id"], "text": text, "note": "검증해 줘"})
    perm2 = wait_for(lambda e: e["chat"] == c2["id"] and e["kind"] == "permission")
    call("/api/chat/permission", {"id": c2["id"], "pid": perm2["pid"], "option": "r1"})
    wait_for(lambda e: e["chat"] == c2["id"] and e["kind"] == "turn_end")
    talk = (folder / ".saia" / "대화기록.md").read_text(encoding="utf-8")
    assert "→" in talk and "검증해 줘" in talk
    print("대화기록 첫 줄들:", talk.splitlines()[:4])
    files = call(f"/api/project/files?id={p['id']}")
    print("결과 목록:", [r["name"] for r in files["results"]])
    s = call("/api/project/create", {"name": "비밀 과제", "grade": "비공개", "purpose": "", "location": ""})
    try:
        call("/api/chat/open", {"project": s["id"], "agent": "claude"})
        raise AssertionError("비공개 과제에서 외부 에이전트가 열림")
    except urllib.error.HTTPError as e:
        print("비공개 과제의 외부 에이전트:", json.loads(e.read().decode())["error"])
    logs = list((folder / ".saia" / "chats").glob("*.jsonl"))
    print("채팅 기록 파일:", len(logs))
    print("모든 시험 통과")
finally:
    srv.terminate()
