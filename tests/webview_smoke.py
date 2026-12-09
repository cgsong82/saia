"""SAIA.exe의 앱 창(WebView2) 시험. GitHub의 Windows 빌드에서 돈다.

SAIA.exe를 그냥 켜서(앱 창 모드) 창이 SAIA.exe의 것인지, 화면이 뜨는지, 오른쪽 클릭 메뉴와 단축키가 켜졌는지,
글자를 고를 수 있는지, 화면 설정(언어)이 다시 켜도 남는지, 창을 닫으면 SAIA가 꺼지는지 본다.
창에는 WebView2의 디버그 포트(SAIA_WEBVIEW_DEBUG_PORT)로 직접 붙어 화면 안에서 자바스크립트를 돌려 본다.
사용: python tests/webview_smoke.py dist/SAIA.exe   (SAIA 위에 만든 다른 앱도 같다. 앱 이름은 exe 파일 이름에서 읽는다)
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

import websocket   # websocket-client

sys.stdout.reconfigure(encoding="utf-8")
src = Path(sys.argv[1]).resolve()
NAME = src.stem
app = Path(tempfile.mkdtemp(prefix="saia-webview-")) / NAME
app.mkdir(parents=True)
shutil.copyfile(src, app / src.name)
(app / f"{NAME.lower()}.json").write_text(json.dumps({"port": 18961, "work_root": str(app.parent / "work")}), encoding="utf-8")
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
            if buf.value == NAME:
                pid = wintypes.DWORD()
                u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                out = subprocess.run(["tasklist", "/FI", f"PID eq {pid.value}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
                found.append((h, out.split(",")[0].strip('"')))
        return True
    u32.EnumWindows(each, 0)
    return found


def start():
    p = subprocess.Popen([str(app / src.name)], env=env)
    for _ in range(90):
        try:
            with urllib.request.urlopen("http://127.0.0.1:9333/json/version", timeout=2):
                return p
        except Exception:  # noqa: BLE001
            time.sleep(1)
    raise AssertionError("WebView2 창이 뜨지 않음: " + (app / "runtime" / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")[-1500:]
                         if (app / "runtime" / "logs" / "app.log").exists() else "기록 없음")


class Page:
    """WebView2 창의 SAIA 화면에 개발자 도구 연결(CDP)로 붙는다."""
    def __init__(self):
        targets = []
        for _ in range(60):
            with urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=5) as r:
                targets = [t for t in json.loads(r.read().decode()) if t.get("type") == "page" and "127.0.0.1:18961" in t.get("url", "")]
            if targets:
                break
            time.sleep(0.5)
        assert targets, "SAIA 화면이 열리지 않음"
        self.ws = websocket.create_connection(targets[0]["webSocketDebuggerUrl"], timeout=20, suppress_origin=True)
        self.n = 0

    def js(self, expr):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": "Runtime.evaluate",
                                 "params": {"expression": expr, "returnByValue": True, "awaitPromise": True}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == self.n:
                res = m.get("result", {})
                if "exceptionDetails" in res:
                    raise AssertionError(f"{expr}: {res['exceptionDetails']}")
                return res.get("result", {}).get("value")

    def wait(self, expr, t=30):
        end = time.time() + t
        while time.time() < end:
            try:
                if self.js(expr):
                    return
            except (AssertionError, websocket.WebSocketException, OSError):
                pass
            time.sleep(0.5)
        raise AssertionError("기다린 상태가 오지 않음: " + expr)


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
    pg = Page()
    pg.wait("!!document.querySelector('#btnVer') && document.querySelector('#verSum').textContent.length > 0")
    ua = pg.js("navigator.userAgent")
    assert "Edg/" in ua, ua
    assert pg.js("getComputedStyle(document.body).userSelect") != "none", "글자를 고를 수 없음"
    want = subprocess.run([str(app / src.name), "--version"], capture_output=True, text=True).stdout.split()[-1]
    assert pg.js("document.querySelector('#verSum').textContent") == want, (pg.js("document.querySelector('#verSum').textContent"), want)
    pg.js("I18N.set('en'); true")   # 화면 설정이 다시 켜도 남는지 본다(언어를 바꾸면 화면을 다시 읽는다)
    time.sleep(2)
    pg = Page()
    pg.wait("document.querySelector('#btnVer') && document.querySelector('#btnVer').innerText.includes('Version')")
    wins = windows_of(None)
    assert wins and all(name.lower() == src.name.lower() for _, name in wins), wins
    print("앱 창: WebView2(Edg) 엔진, 창의 주인은", wins[0][1], "/ 글자 고르기 됨")
    log = (app / "runtime" / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
    assert "창: webview" in log and "앱 창 설정: 오른쪽 클릭 메뉴와 단축키를 켰습니다" in log and "앱 창 설정을 바꾸지 못했습니다" not in log, log[-1500:]
    print("오른쪽 클릭 메뉴와 단축키 켜기: 오류 없음")
    # 답 안의 화면: WebView2 안에서도 격리된 창(iframe)이 exe에 든 화면 언어(view-lang.js)와 그리는 부분(view-render.js)으로 표와 그래프를 그리는지 본다
    view = pg.js("""new Promise(res=>{const f=document.createElement('iframe');f.setAttribute('sandbox','allow-scripts');f.style.width='700px';f.style.height='300px';
      const code='root = Card([c, t])\\nc = ComboChart(\\"총인구와 비율\\", [\\"2025\\", \\"2072\\"], [Series(\\"총인구\\", [5168, 3622])], [Series(\\"비율\\", [20.3, 47.7])], \\"만 명\\", \\"%\\")\\nt = Table(\\"총인구\\", [\\"연도\\", \\"총인구\\"], [[\\"2025\\", 5168], [\\"2072\\", 3622]], \\"만 명\\")';
      let h=0;addEventListener('message',e=>{if(e.source!==f.contentWindow||!e.data||!e.data.oui)return;
        if(e.data.type==='ready')f.contentWindow.postMessage({oui:1,code,streaming:false,theme:'light',lang:'ko'},'*');
        if(e.data.type==='h')h=e.data.h;
        if(e.data.type==='done')setTimeout(()=>res({errors:e.data.errors,empty:e.data.empty,tables:e.data.tables,h}),300)});
      setTimeout(()=>res({timeout:true}),20000);f.src='/view-frame.html?v=x';document.body.appendChild(f)})""")
    assert view and not view.get("timeout") and not view["errors"] and not view["empty"] and view["tables"] == 2 and view["h"] > 250, view
    print("답 안의 화면: WebView2에서 그래프와 표를 그림(높이", view["h"], "px)")
    close_and_wait(p)
    print("창을 닫으면 SAIA가 꺼짐")

    # 다시 켜면 화면 설정(영어)이 남아 있다
    p = start()
    pg = Page()
    pg.wait("document.querySelector('#btnVer') && document.querySelector('#btnVer').innerText.includes('Version')")
    print("다시 켜도 화면 설정(언어)이 남음")
    close_and_wait(p)
finally:
    if p.poll() is None:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
print("앱 창 시험 통과")
