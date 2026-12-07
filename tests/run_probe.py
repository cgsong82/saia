"""설정 목록 미리 받기 시험: 연결 점검 때, 로그인된 에이전트의 모델·추론 수준·모드 목록을 채팅 없이 받아 화면에 알린다.
로그인되지 않은 에이전트는 켜지 않는다."""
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
work = Path(tempfile.mkdtemp(prefix="saia-probe-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "kira.json", "profile", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18912, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "agents": {"codex": {"cmd": [sys.executable, fake, "--config"]}, "claude": {"cmd": [sys.executable, fake, "--config"]}}}), encoding="utf-8")
(app / "runtime" / "codex-home").mkdir(parents=True)
(app / "runtime" / "codex-home" / "auth.json").write_text("{}", encoding="utf-8")   # Codex만 로그인한 것처럼
base = "http://127.0.0.1:18912"
events = []


def get(path):
    with urllib.request.urlopen(base + path, timeout=20) as r:
        return json.loads(r.read())


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
try:
    for _ in range(60):
        try:
            get("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.2)

    def sse():
        with urllib.request.urlopen(base + "/api/events", timeout=60) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.5)
    assert not get("/api/state")["agent_options"], "처음에는 받은 설정 목록이 없어야 함"
    get("/api/check")
    for _ in range(100):
        opts = get("/api/state")["agent_options"]
        if opts.get("codex"):
            break
        time.sleep(0.2)
    cats = sorted(o["category"] for o in opts["codex"])
    assert cats == ["mode", "model", "thought_level"], opts
    assert "claude" not in opts, "로그인되지 않은 Claude를 켜면 안 됨"
    hit = [e for e in events if e.get("kind") == "agent_options" and e.get("agent") == "codex"]
    assert hit and hit[0]["options"] == opts["codex"], events[-3:]
    assert not list((work / "projects").glob("*")) and (app / "runtime" / "probe").is_dir()   # 과제 폴더는 건드리지 않는다
    get("/api/check")   # 이미 받았으면 다시 켜지 않는다
    time.sleep(1)
    assert len([e for e in events if e.get("kind") == "agent_options"]) == 1
    print("설정 목록 미리 받기:", [o["name"] + "=" + str(o["value"]) for o in opts["codex"]])
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(work, ignore_errors=True)
print("설정 목록 미리 받기 시험 통과")
