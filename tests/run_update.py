"""버전 표시와 새 버전 확인 시험: 가짜 GitHub 릴리스로 새 버전을 알아보고, 내려받은 파일을 SHA-256으로 확인하고,
확인을 끄고 켜고, 화면 왼쪽 아래에 버전과 새 버전이 보이는지 본다(소스로 실행할 때는 내려받는 곳을 연다)."""
import hashlib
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
work = Path(tempfile.mkdtemp(prefix="saia-update-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", ".git"))
SETUP = b"fake installer " * 1000
GH = "http://127.0.0.1:18931"
REL = {"tag_name": "v9.9.9", "html_url": GH + "/page", "body": "## What's new in 9.9.9\n\n- 새 기능", "published_at": "2026-12-08T00:00:00Z",
       "assets": [{"name": "SAIA-Setup-9.9.9.exe", "browser_download_url": GH + "/dl/setup", "size": len(SETUP),
                   "digest": "sha256:" + hashlib.sha256(SETUP).hexdigest()},
                  {"name": "SAIA.exe", "browser_download_url": GH + "/dl/exe", "size": 3, "digest": ""}]}


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(REL).encode() if self.path == "/latest" else SETUP if self.path == "/dl/setup" else b"exe"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


fsrv = ThreadingHTTPServer(("127.0.0.1", 18931), Fake)
threading.Thread(target=fsrv.serve_forever, daemon=True).start()
(app / "saia.json").write_text(json.dumps({"port": 18932, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
                                           "update_url": GH + "/latest"}), encoding="utf-8")
base = "http://127.0.0.1:18932"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


ver = subprocess.run([sys.executable, str(app / "saia.py"), "--version"], capture_output=True, text=True).stdout.split()[-1]
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))
try:
    for _ in range(80):
        try:
            st = call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    assert st["version"] == ver, st["version"]
    # 켤 때 뒤에서 새 버전을 보고 화면에 알린다(채팅의 update 이벤트와 다른 이름)
    got = []

    def listen():
        with urllib.request.urlopen(base + "/api/events", timeout=30) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: ") and json.loads(line[6:]).get("kind") == "app_update":
                    got.append(json.loads(line[6:]))
                    return
    threading.Thread(target=listen, daemon=True).start()
    end = time.time() + 20
    while time.time() < end and not got:
        time.sleep(0.2)
    assert got and got[0]["info"]["latest"] == "9.9.9" and got[0]["info"]["newer"], got
    print("켤 때 새 버전 확인: 화면에 app_update로 알림")
    u = call("/api/update/check", {})
    assert u["newer"] and u["latest"] == "9.9.9" and u["current"] == ver and u["mode"] == "source" and u["enabled"], u
    assert u["setup"]["name"] == "SAIA-Setup-9.9.9.exe" and "새 기능" in u["notes"], u
    print("새 버전 확인:", u["current"], "→", u["latest"], "/ 실행 방식:", u["mode"])
    r = call("/api/update/apply", {})
    assert r["open"] == GH + "/page", r
    print("소스로 실행할 때 업데이트: 내려받는 곳을 엶")
    u = call("/api/update/settings", {"check": False})
    assert u["enabled"] is False and json.loads((app / "saia.json").read_text(encoding="utf-8"))["update_check"] is False, u
    u = call("/api/update/settings", {"check": True})
    assert u["enabled"] is True
    print("새 버전 확인 끄고 켜기: 개인 설정에 저장")

    # 내려받기와 SHA-256 확인(서버 함수를 직접 부른다)
    code = r'''
import json, sys, saia
info = saia.check_update(force=True)
p = saia.download_update(info["setup"])
assert p.read_bytes().startswith(b"fake installer") and p.parent.name == "updates", p
bad = dict(info["setup"], digest="sha256:" + "0" * 64)
try:
    saia.download_update(bad)
    raise SystemExit("불일치를 받아들임")
except ValueError as e:
    assert "SHA-256" in str(e), e
assert not list(p.parent.glob("*.part"))
assert saia.vtuple("v0.1.10") > saia.vtuple("0.1.9") and saia.vtuple("1.0") is None
print("ok")
'''
    r = subprocess.run([sys.executable, "-c", code], cwd=app, capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), (r.stdout, r.stderr)
    print("내려받기: SHA-256이 맞으면 저장, 다르면 지우고 거절")

    # 화면
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1300, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("response", lambda r: errors.append(f"{r.status} {r.url}") if "/api/" in r.url and r.status >= 400 else None)
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_function("document.querySelector('#verSum') && document.querySelector('#verSum').textContent.includes('9.9.9')")
        assert pg.inner_text("#verSum") == "새 버전 9.9.9"
        pg.click("#btnVer")
        pg.wait_for_selector("#ubody .row")
        body = pg.inner_text(".dlg")
        assert ver in body and "9.9.9" in body and "새 기능" in body and pg.inner_text("#ugo") == "내려받는 곳 열기", body
        pg.screenshot(path="/tmp/ui_update.png")
        # 단추를 실제로 누른다: 지금 확인, 그리고 업데이트(소스로 실행할 때는 내려받는 곳을 새 창으로 연다)
        pg.click("#uchk")
        pg.wait_for_function("document.querySelector('#uchk').textContent === '지금 확인'")
        assert not pg.locator(".toast").count() or "없는 주소" not in pg.inner_text("body"), pg.inner_text("body")[-300:]
        with pg.context.expect_page() as newp:
            pg.click("#ugo")
        assert newp.value.url.rstrip("/").endswith("/page"), newp.value.url
        # 서버로 가는 요청이 모두 성공했는지(없는 주소 404가 없어야 한다)
        assert not errors, errors
        b.close()
    print("화면: 왼쪽 아래에 '새 버전 9.9.9', 버전 창에 지금 버전, 새 버전, 바뀐 점")
    print("버전 시험 통과")
finally:
    srv.terminate()
    fsrv.shutdown()
