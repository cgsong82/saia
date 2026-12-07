"""앱처럼 켜기(--app)를 시험용 창으로 확인한다.

- 앱 창을 열 때 이 앱 전용 브라우저 폴더와 앱 주소를 넘기는지
- 앱 창을 닫으면 서버도 꺼지는지
- 브라우저가 창을 넘겨받고 먼저 끝나도(이미 떠 있는 브라우저) 화면이 붙어 있는 동안은 켜 두는지
- 이미 켜져 있으면 창만 하나 더 열고 끝나는지
- 포트를 다른 프로그램이 쓰면 켜지 않고 알리는지
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-app-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", ".git", "projects.json", "runtime", "__pycache__", "kira.json", "saia.json", "profile"))
winlog = work / "windows.jsonl"
PORT = 18794


def config(port=PORT):
    (app / "saia.json").write_text(json.dumps({
        "port": port, "work_root": str(work / "projects"), "app_grace": 2,
        "app_browser": [sys.executable, str(SRC / "tests" / "fake_window.py")]}), encoding="utf-8")


def alive(port=PORT):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1).read()
        return True
    except Exception:
        return False


def launch(mode="stay", secs="3"):
    env = dict(os.environ, FAKE_WINDOW_LOG=str(winlog), FAKE_WINDOW_SECONDS=secs, FAKE_WINDOW_MODE=mode)
    return subprocess.Popen([sys.executable, str(app / "saia.py"), "--app"], env=env)


def windows():
    return [json.loads(x) for x in winlog.read_text(encoding="utf-8").splitlines()] if winlog.exists() else []


config()
# 1) 창을 닫으면 서버도 꺼진다
t0 = time.time()
p = launch("stay", "3")
time.sleep(1.5)
assert alive(), "앱 서버가 켜지지 않음"
p.wait(timeout=30)
took = time.time() - t0
assert not alive(), "창을 닫았는데 서버가 남아 있음"
w = windows()[-1]
assert f"--app=http://127.0.0.1:{PORT}" in w and f"--user-data-dir={app / 'runtime' / 'app-window'}" in w and "--no-first-run" in w, w
print(f"창 닫기: 서버도 꺼짐({took:.1f}초), 앱 창 인자 확인")

# 2) 브라우저가 창을 넘겨받고 바로 끝나도, 화면이 붙어 있는 동안은 켜 둔다
p = launch("handoff", "5")
time.sleep(3.5)
assert p.poll() is None and alive(), "창을 넘겨받은 뒤 서버가 너무 일찍 꺼짐"
# 3) 이미 켜져 있으면 창만 더 연다
n = len(windows())
q = launch("stay", "1")
q.wait(timeout=15)
time.sleep(0.5)   # 창 프로그램이 인자를 적을 때까지
assert len(windows()) == n + 1 and alive(), "두 번째 실행이 창을 열지 않았거나 서버를 건드림"
print("이미 켜져 있을 때: 창만 하나 더 열고 끝남")
p.wait(timeout=30)
assert not alive()
print("창을 넘겨받은 경우: 화면이 붙어 있는 동안 켜 두었다가 닫힌 뒤 꺼짐")


# 4) 다른 프로그램이 포트를 쓰면 켜지 않는다
class Other(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(404)
        self.end_headers()

    def log_message(self, *a):
        pass


other = ThreadingHTTPServer(("127.0.0.1", PORT), Other)
threading.Thread(target=other.serve_forever, daemon=True).start()
n = len(windows())
r = subprocess.run([sys.executable, str(app / "saia.py"), "--app"], capture_output=True, text=True, timeout=30,
                   env=dict(os.environ, FAKE_WINDOW_LOG=str(winlog)))
assert "다른 프로그램이 쓰고 있어" in r.stdout and len(windows()) == n, r.stdout
other.shutdown()
print("포트가 막혔을 때:", r.stdout.strip().split("] ", 1)[-1][:60])
print("모든 시험 통과")
