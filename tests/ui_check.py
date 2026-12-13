"""사이드바 표시 화면 시험: 켜져 있다는 점은 없고, 일하는 중 점과 보지 않은 대화의 새 결과 점(열면 지워짐, 줄 오른쪽 끝, 마우스를 올리면 지우기 단추),
쉬는 동안의 대화 요약은 도구 줄 대신 한 줄 기록, 영어 화면. 사진은 /tmp/ui_check_*.png."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-uicheck-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18947, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18947"
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))

try:
    for _ in range(80):
        try:
            urllib.request.urlopen(base + "/api/state", timeout=5)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1360, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_timeout(800)
        pg.evaluate("dlgNew()")
        pg.fill("#nname", "표시 시험")
        pg.click("[data-ok]")
        pg.wait_for_selector("#ncOpen", timeout=8000)
        pg.click("#ncOpen")
        pg.wait_for_selector("#view textarea", timeout=8000)
        chat_a = pg.evaluate("S.tab[S.cur]")

        def ask(text, n, wait=True):
            pg.fill("#view textarea", text)
            pg.keyboard.press("Enter")
            if wait:
                pg.wait_for_function("n=>{const c=S.chats[S.tab[S.cur]];return c&&c.events.filter(e=>e.kind==='turn_end').length>=n&&c.status==='idle'}",
                                     arg=n, timeout=30000)

        # 1) 사이드바: 켜져 있다는 점은 없고, 보고 있지 않은 대화에 새 결과가 나오면 점이 생겼다가 열면 지워진다
        pg.wait_for_function(f"()=>S.chats['{chat_a}']&&S.chats['{chat_a}'].status==='idle'", timeout=15000)
        pg.wait_for_function(f"()=>!document.querySelector(\".citem[data-chat='{chat_a}'] .dot\")", timeout=8000)   # 대기 중인 대화에는 점이 없다
        ask("화면 보여 줘", 1, wait=False)   # 2~3초 걸리는 답
        pg.wait_for_function(f"()=>S.chats['{chat_a}'].status==='working'", timeout=8000)
        pg.wait_for_selector(f".citem[data-chat='{chat_a}'] .dot.busy", timeout=5000)   # 일하는 중은 보인다
        pg.click(".tab[data-tab=home]")
        pg.wait_for_selector("#ncOpen", timeout=8000)
        pg.click("#ncOpen")
        pg.wait_for_function(f"()=>S.tab[S.cur]&&S.tab[S.cur]!=='{chat_a}'&&S.tab[S.cur]!=='home'", timeout=8000)
        chat_b = pg.evaluate("S.tab[S.cur]")
        pg.wait_for_function(f"()=>S.chats['{chat_a}'].status==='idle'&&S.chats['{chat_a}'].events.filter(e=>e.kind==='turn_end').length>=1", timeout=30000)
        pg.wait_for_selector(f".citem[data-chat='{chat_a}'] .dot.new", timeout=5000)
        assert pg.get_attribute(f".citem[data-chat='{chat_a}'] .dot.new", "title") == "새 결과가 있습니다"
        pg.wait_for_selector(f".tab[data-tab='{chat_a}'] .dot.new", timeout=5000)   # 탭에도 새 결과 점
        assert pg.locator(f".tab[data-tab='{chat_b}'] .dot").count() == 0   # 보고 있는 대화(대기)는 점이 없다
        pg.screenshot(path="/tmp/ui_check_unread.png")
        row = pg.locator(f".citem[data-chat='{chat_a}']")
        x_dot = row.locator(".dot.new").bounding_box()["x"]
        assert x_dot > row.bounding_box()["x"] + row.bounding_box()["width"] - 24, (x_dot, row.bounding_box())   # 점은 줄의 오른쪽 끝에 있다
        row.hover()
        assert not row.locator(".dot.new").is_visible() and row.locator(".del").is_visible()   # 마우스를 올리면 점 자리에 지우기(✕)
        pg.mouse.move(700, 450)
        print("사이드바: 대기 점 없음, 일하는 중 점, 보지 않은 대화의 새 결과 점")

        # 2) 새 결과 점은 그 대화를 열면 지워진다
        pg.locator(f".citem[data-chat='{chat_a}']").click()
        pg.wait_for_function(f"()=>S.tab[S.cur]==='{chat_a}'", timeout=5000)
        pg.wait_for_timeout(300)
        assert pg.locator(f".citem[data-chat='{chat_a}'] .dot.new").count() == 0
        assert pg.locator(f".citem[data-chat='{chat_b}'] .dot").count() == 0   # B는 본 대화
        print("새 결과 점: 대화를 열면 지워짐")

        # 3) 쉬는 동안의 대화 요약: 도구 줄 대신 한 줄 기록만 보인다(기록을 넣어 화면만 본다)
        PUSH = "cid=>{const c=S.chats[cid],m={claudeCode:{toolName:'compact'}};\n          c.events.push({kind:'update',chat:cid,t:Date.now()/1000,update:{sessionUpdate:'tool_call',toolCallId:'cmpX',title:'Compact conversation',kind:'think',status:'in_progress',_meta:m}},\n                        {kind:'update',chat:cid,t:Date.now()/1000,update:{sessionUpdate:'tool_call_update',toolCallId:'cmpX',status:'completed',rawOutput:{trigger:'idle',preTokens:214833,postTokens:13439},_meta:m}},\n                        {kind:'compacted',chat:cid,t:Date.now()/1000,pre:214833,post:13439,trigger:'idle'});render()}"
        pg.evaluate(PUSH, chat_a)
        col = pg.inner_text("#col")
        assert "대화가 길어 에이전트가 앞의 내용을 요약해 줄였습니다 · 214,833 → 13,439 토큰" in col and "Compact conversation" not in col, col[-400:]
        print("대화 요약: 도구 줄 없이 한 줄 기록")

        # 4) 영어 화면
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#rlist .rci, #col", timeout=10000)
        if pg.evaluate("S.tab[S.cur]") != chat_a:
            pg.evaluate("id=>openChat(id)", chat_a) if pg.evaluate("typeof openChat") == "function" else pg.locator(f".citem[data-chat='{chat_a}']").click()
            pg.wait_for_function(f"()=>S.tab[S.cur]==='{chat_a}'", timeout=8000)
        pg.evaluate(PUSH, chat_a)   # 새로 읽으면 화면에만 넣은 기록은 없어지므로 다시 넣는다
        pg.wait_for_function("()=>document.querySelector('#col').innerText.includes('so the agent summarized the earlier part · 214,833 → 13,439 tokens')", timeout=10000)
        pg.evaluate("I18N.set('ko')")
        assert not errors, errors
        print("영어 화면: 대화 요약 기록")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
    shutil.rmtree(work, ignore_errors=True)
