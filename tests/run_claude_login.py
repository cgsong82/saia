"""Claude 전용 기록 폴더(CLAUDE_CONFIG_DIR), 새 창 로그인, 모델 상태 창의 로그인·로그아웃, 옛 세션 기록 옮기기 시험."""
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
work = Path(tempfile.mkdtemp(prefix="saia-claude-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18799, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"], "gates": [],
    "agents": {"claude": {"cmd": [sys.executable, fake, "--termauth"]},
               "codex": {"cmd": [sys.executable, fake],   # Codex CLI 대신: CODEX_HOME에 로그인 파일을 만들고 지운다
                         "login_cmd": [sys.executable, "-c", "import os,pathlib; pathlib.Path(os.environ['CODEX_HOME'],'auth.json').write_text('{}')"],
                         "logout_cmd": [sys.executable, "-c", "import os,pathlib; pathlib.Path(os.environ['CODEX_HOME'],'auth.json').unlink()"]},
               "gemini": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18799"
events = []
home = app / "runtime" / "claude-home"
cred = home / ".credentials.json"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def wait_for(pred, t=15):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


def wait_file(f, exists=True, t=10):
    end = time.time() + t
    while time.time() < end:
        if f.exists() == exists:
            return
        time.sleep(0.1)
    raise AssertionError(f"{f} {'생기지' if exists else '지워지지'} 않음")


# 옛 세션 기록 옮기기: 개인 Claude 폴더에 있던 세션을 SAIA 전용 폴더로 복사한다
old = work / "개인claude"
sid = "0123abcd-0000-4000-8000-00000000beef"
(old / "projects" / "C--work-x").mkdir(parents=True)
(old / "projects" / "C--work-x" / f"{sid}.jsonl").write_text('{"type":"user"}\n', encoding="utf-8")
r = subprocess.run([sys.executable, "-c", f"import saia; saia.migrate_session('claude', '{sid}'); saia.migrate_session('claude', '../../x')"],
                   cwd=app, env=dict(os.environ, CLAUDE_CONFIG_DIR=str(old)), capture_output=True, text=True)
assert r.returncode == 0, r.stderr
assert (home / "projects" / "C--work-x" / f"{sid}.jsonl").exists(), list(home.rglob("*"))
print("옛 세션 기록 옮김:", (home / "projects" / "C--work-x" / f"{sid}.jsonl").relative_to(app))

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
    st = call("/api/state")
    assert st["agents"]["claude"]["name"] == "Claude", st["agents"]["claude"]
    lg = call("/api/check")["agents"]["claude"]["login"]
    assert lg == {"how": "SAIA 전용 로그인을 씁니다", "signed_in": False, "logout": True, "login": True, "hint": ""}, lg
    p = call("/api/project/create", {"name": "클로드로그인", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    need = wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "auth_required")
    assert [(m["id"], m["name"]) for m in need["methods"]] == [("claude-ai-login", "Claude 구독 계정으로 로그인")], need   # 사용량 과금 로그인은 숨김
    call("/api/chat/auth", {"id": c["id"], "method": "claude-ai-login"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "ready")
    assert cred.exists()
    err = next((app / "runtime" / "logs").glob(f"claude_{c['id']}.stderr.log")).read_text(encoding="utf-8")
    assert f"CLAUDE_CONFIG_DIR={home}" in err, err
    print("새 창 로그인 뒤 채팅 시작, 전용 폴더:", home.relative_to(app))
    assert call("/api/check")["agents"]["claude"]["login"]["signed_in"] is True
    call("/api/agent/logout", {"agent": "claude"})
    assert not cred.exists()
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "suspended")
    print("로그아웃: 로그인 파일 지움, 열린 채팅은 꺼짐")
    call("/api/agent/login", {"agent": "claude"})
    wait_file(cred, True)
    print("모델 상태 창의 로그인 단추: 새 창 로그인으로 로그인 파일 생김")
    chome = app / "runtime" / "codex-home"
    lg = call("/api/check")["agents"]["codex"]["login"]
    assert lg["login"] is True and lg["signed_in"] is False, lg
    call("/api/agent/login", {"agent": "codex"})
    wait_file(chome / "auth.json", True)
    assert call("/api/check")["agents"]["codex"]["login"]["signed_in"] is True
    call("/api/agent/logout", {"agent": "codex"})
    assert not (chome / "auth.json").exists()
    print("Codex도 모델 상태 창에서 로그인·로그아웃(Codex CLI, 전용 폴더)")
    try:
        call("/api/agent/login", {"agent": "gemini"})
        raise AssertionError("Gemini는 모델 상태 창에서 로그인하지 않아야 함")
    except urllib.error.HTTPError as e:
        assert "채팅을 열면" in json.loads(e.read().decode())["error"]
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
