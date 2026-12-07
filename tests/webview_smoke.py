"""SAIA.exe의 앱 창(WebView2) 시험. GitHub의 Windows 빌드에서 돈다.

SAIA.exe를 그냥 켜서(앱 창 모드) 창이 SAIA.exe의 것인지, 화면이 뜨는지, 오른쪽 클릭 메뉴와 단축키가 켜졌는지,
글자를 고를 수 있는지, 화면 설정(언어)이 다시 켜도 남는지, 창을 닫으면 SAIA가 꺼지는지 본다.
창에는 WebView2의 디버그 포트로 붙는다(SAIA_WEBVIEW_DEBUG_PORT).
사용: python tests/webview_smoke.py dist/SAIA.exe
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
src = Path(sys.argv[1]).resolve()
app = Path(tempfile.mkdtemp(prefix="saia-webview-")) / "SAIA"
app.mkdir(parents=True)
shutil.copyfile(src, app / "SAIA.exe")
(app / "saia.json").write_text(json.dumps({"port": 18961, "work_root": str(app.parent / "work")}), encoding="utf-8")
env = dict(os.environ, SAIA_WEBVIEW_DEBUG_PORT="9333", SAIA_NO_UPDATE="1", SAIA_NO_PROBE="1")
u32 = ctypes.windll.user32


def windows_of(pid_names):
    """보이는 창 가운데 제목이 SAIA인 창과 그 창을 가진 프로세스 이름."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        if u32.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(h, buf, 256)
            if buf.value == "SAIA":
                pid = wintypes.DWORD()
                u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                out = subprocess.run(["tasklist", "/FI", f"PID eq {pid.value}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
                found.append((h, out.split(",")[0].strip('"')))
        return True
    u32.EnumWindows(each, 0)
    return found


def start():
    p = subprocess.Popen([str(app / "SAIA.exe")], env=env)
    for _ in range(90):
        try:
            with urllib.request.urlopen("http://127.0.0.1:9333/json/version", timeout=2):
                return p
        except Exception:  # noqa: BLE001
            time.sleep(1)
    raise AssertionError("WebView2 창이 뜨지 않음: " + (app / "runtime" / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")[-1500:]
                         if (app / "runtime" / "logs" / "app.log").exists() else "기록 없음")


def saia_page(b):
    """창이 SAIA 화면을 다 열 때까지 기다린다(처음에는 빈 페이지일 수 있다)."""
    for _ in range(60):
        hit = [x for c in b.contexts for x in c.pages if "127.0.0.1:18961" in x.url]
        if hit:
            return hit[0]
        time.sleep(0.5)
    with urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=5) as r:
        targets = r.read().decode("utf-8", "replace")
    logf = app / "runtime" / "logs" / "app.log"
    raise AssertionError("SAIA 화면이 열리지 않음. 대상: " + targets[:1500] + "\n기록: "
                         + (logf.read_text(encoding="utf-8", errors="replace")[-2500:] if logf.exists() else "없음"))


def close_and_wait(p):
    wins = windows_of(None)
    assert wins, "SAIA 창을 찾지 못함"
    for h, _ in wins:
        u32.PostMessageW(h, 0x0010, 0, 0)   # WM_CLOSE: 창의 닫기 단추와 같다
    try:
        p.wait(30)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        raise AssertionError("창을 닫았는데 SAIA가 꺼지지 않음") from None


p = start()
try:
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
        pg = saia_page(b)
        pg.wait_for_selector("#btnVer", timeout=30000)
        ua = pg.evaluate("navigator.userAgent")
        assert "Edg/" in ua, ua
        assert pg.evaluate("getComputedStyle(document.body).userSelect") != "none", "글자를 고를 수 없음"
        pg.evaluate("I18N.set('en')")   # 화면 설정이 다시 켜도 남는지 본다
        pg.wait_for_selector("#btnVer")
        assert pg.inner_text("#btnVer").startswith("ⓘVersion") or "Version" in pg.inner_text("#btnVer")
        b.close()
    wins = windows_of(None)
    assert wins and all(name.lower() == "saia.exe" for _, name in wins), wins
    print("앱 창: WebView2(Edg) 엔진, 창의 주인은", wins[0][1], "/ 글자 고르기 됨")
    log = (app / "runtime" / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
    assert "창: webview" in log and "앱 창 설정을 바꾸지 못했습니다" not in log, log[-1500:]
    print("오른쪽 클릭 메뉴와 단축키 켜기: 오류 없음")
    close_and_wait(p)
    print("창을 닫으면 SAIA가 꺼짐")

    # 다시 켜면 화면 설정(영어)이 남아 있다
    p = start()
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
        pg = saia_page(b)
        pg.wait_for_selector("#btnVer", timeout=30000)
        assert "Version" in pg.inner_text("#btnVer"), pg.inner_text("#btnVer")
        b.close()
    print("다시 켜도 화면 설정(언어)이 남음")
    close_and_wait(p)
finally:
    if p.poll() is None:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
print("앱 창 시험 통과")
