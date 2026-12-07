"""파일·그림 붙이기 시험: 올리기, '첨부' 폴더 저장, 에이전트에게 그림과 파일 위치로 넘기기."""
import base64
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
work = Path(tempfile.mkdtemp(prefix="saia-attach-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18798, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18798"
events = []
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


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
    p = call("/api/project/create", {"name": "붙이기", "grade": "공개", "purpose": "", "location": ""})
    a = call("/api/project/upload", {"id": p["id"], "name": "그래프 시안.png", "data": "data:image/png;base64," + PNG})
    b = call("/api/project/upload", {"id": p["id"], "name": "표.csv", "data": base64.b64encode("구분,값\n계,1\n".encode()).decode()})
    b2 = call("/api/project/upload", {"id": p["id"], "name": "표.csv", "data": base64.b64encode(b"x").decode()})
    assert a["path"].startswith("attachments/") and a["path"].endswith("_그래프 시안.png") and b2["path"] != b["path"], (a, b, b2)
    assert (Path(p["path"]) / a["path"]).read_bytes() == base64.b64decode(PNG)
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")
    call("/api/chat/prompt", {"id": c["id"], "text": "이 그림과 표를 봐 줘", "files": [a["path"], b["path"]]})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "turn_end")
    u = [e for e in events if e["chat"] == c["id"] and e["kind"] == "user"][-1]
    ans = "".join(e["update"]["content"]["text"] for e in events if e["chat"] == c["id"] and e["kind"] == "update"
                  and e["update"].get("sessionUpdate") == "agent_message_chunk")
    assert u["meta"]["files"] == [a["path"], b["path"]] and ans.startswith("[붙인 파일 2개, 그림 1개]"), (u, ans)
    print("붙이기:", [a["path"], b["path"], b2["path"]], "/ 에이전트가 받은 것:", ans.split("]")[0] + "]")
    try:
        call("/api/chat/prompt", {"id": c["id"], "text": "x", "files": ["../밖.txt"]})
        wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "error" and "밖" in e["text"])
        print("과제 폴더 밖 파일은 막음")
    except urllib.error.HTTPError:
        print("과제 폴더 밖 파일은 막음")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
