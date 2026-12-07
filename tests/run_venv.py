"""과제별 파이썬 가상환경: 채팅을 열 때 runtime\\venvs\\<과제 ID>에 만들고, 에이전트의 PATH 맨 앞에 둔다."""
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
work = Path(tempfile.mkdtemp(prefix="saia-venv-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18803, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"], "gates": [],
    "agents": {"local": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18803"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def wait_for(pred, t=60):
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
        with urllib.request.urlopen(base + "/api/events", timeout=120) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "가상환경", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "local"})
    ready = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "ready")
    venv = app / "runtime" / "venvs" / p["id"]
    assert "가상환경을 만들었습니다" in ready["note"] and ready["venv"] == str(venv), ready
    vpy = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")   # Windows 가상환경은 Scripts 폴더
    out = subprocess.run([str(vpy), "-c", "import sys; print(sys.prefix != sys.base_prefix)"], capture_output=True, text=True).stdout.strip()
    assert out == "True", out
    err = next((app / "runtime" / "logs").glob(f"local_{c['id']}.stderr.log")).read_text(encoding="utf-8")
    assert f"VIRTUAL_ENV={venv}" in err and f"PATH0={venv / ('Scripts' if os.name == 'nt' else 'bin')}" in err, err
    print("첫 채팅: 가상환경을 만들고 PATH 맨 앞에 둠:", venv.relative_to(app))
    c2 = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    r2 = wait_for(lambda e: e["chat"] == c2["id"] and e["kind"] == "ready")
    assert "가상환경" not in (r2["note"] or "") and r2["venv"] == str(venv), r2
    print("같은 과제의 두 번째 채팅: 같은 가상환경을 그대로 씀")
    q = call("/api/project/create", {"name": "다른과제", "grade": "공개", "purpose": "", "location": ""})
    c3 = call("/api/chat/open", {"project": q["id"], "agent": "local"})
    r3 = wait_for(lambda e: e["chat"] == c3["id"] and e["kind"] == "ready")
    assert r3["venv"] == str(app / "runtime" / "venvs" / q["id"]), r3
    rule = (Path(p["path"]) / "CLAUDE.md").read_text(encoding="utf-8")
    assert "가상환경을 따로 만들거나" in rule
    print("다른 과제: 따로 만듦 / 규칙 파일에 작업 환경 규칙 들어감")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
