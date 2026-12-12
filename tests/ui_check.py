"""숫자 대조 화면 시험(0.6.7): 값만 같은 숫자(시점·항목이 다른 칸), 앞선 차례의 조회, 다른 대화의 조회, 결과 파일(HTML)의 숫자,
사이드바의 새 결과 표시(보면 지워짐)와 켜져 있다는 점이 없어진 것. 영어 화면도 본다. 사진은 /tmp/ui_check_*.png."""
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
        pg.fill("#nname", "대조 시험")
        pg.click("[data-ok]")
        pg.wait_for_selector("#ncOpen", timeout=8000)
        pg.click("#ncOpen")
        pg.wait_for_selector("#view textarea", timeout=8000)
        folder = Path(pg.evaluate("curProject().path"))
        chat_a = pg.evaluate("S.tab[S.cur]")

        def ask(text, n, wait=True):
            pg.fill("#view textarea", text)
            pg.keyboard.press("Enter")
            if wait:
                pg.wait_for_function("n=>{const c=S.chats[S.tab[S.cur]];return c&&c.events.filter(e=>e.kind==='turn_end').length>=n&&c.status==='idle'}",
                                     arg=n, timeout=30000)

        def open_last():
            last = pg.locator("#col .evid").last
            last.locator(".evl").click()
            pg.wait_for_function("()=>[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
            return last

        # 1) 값만 같은 숫자: 2025년보다 8.7%(0~14세 구성비 2030년 값과 같음), 노년부양비 69.4(15~64세 구성비 2025년 값과 같음)
        ask("값만 같음 시험", 1)
        pg.wait_for_selector("#col .evid", timeout=8000)
        line = pg.inner_text("#col .evid .evl")
        assert "자료와 일치 1" in line and "값만 같음 2" in line and "찾지 못함" not in line, line
        assert pg.locator("#col .a.md .enum.weak").all_inner_texts() == ["8.7%", "69.4"]
        tip = pg.get_attribute("#col .a.md .enum.weak >> nth=0", "title")
        assert tip == "값만 같음: 호출 1: - 구성비(%): 0-14세 · 2030 = 8.7 (답이 가리키는 시점과 다름)", tip
        assert "항목과 다름" in pg.get_attribute("#col .a.md .enum.weak >> nth=1", "title")
        assert pg.eval_on_selector("#col .enum.weak", "el=>getComputedStyle(el).borderBottomStyle") == "dashed"   # 펼치지 않아도 보인다
        last = open_last()
        box = last.locator(".ebox").inner_text()
        assert "값만 같음" in box and "8.7% (- 구성비(%): 0-14세 · 2030)" in box and "다른 칸의 값입니다" in box and "호출 1 · kosis_get_data" in box, box
        pg.screenshot(path="/tmp/ui_check_weak.png")
        print("값만 같은 숫자: 근거 줄 표시, 답에 점선(늘 보임), 맞은 칸과 까닭을 툴팁으로")

        # 2) 앞선 차례의 조회: 이번에 부른 도구가 없어도 앞선 조회와 맞춘다
        ask("앞선 조회 시험", 2)
        pg.wait_for_function("()=>document.querySelectorAll('#col .evid').length===2", timeout=8000)
        line = pg.locator("#col .evid").last.inner_text()
        assert "출처: 국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002) · 앞선 조회" in line and "자료와 일치 1" in line, line
        last = open_last()
        box = last.locator(".ebox").inner_text()
        assert "앞1" in box and "이 대화의 앞선 차례" in box and "앞선 조회 1 · kosis_get_data" in box, box
        print("앞선 차례의 조회: 출처 줄과 앞선 조회 행")

        # 3) 결과 파일: 이번 차례에 만든 HTML의 숫자를 대조한다(스크립트·스타일 숫자는 보지 않음)
        ask("파일 시험", 3)
        pg.wait_for_function("()=>document.querySelectorAll('#col .evid').length===3", timeout=8000)
        line = pg.locator("#col .evid").last.inner_text()
        assert "파일 1개 대조" in line and "파일에서 확인할 숫자 1" in line, line
        last = open_last()
        box = last.locator(".ebox").inner_text()
        assert "파일 숫자 대조" in box and "results/파일시험.html" in box and "· 일치 3 · 값만 같음 0 · 찾지 못함 1" in box and "99.9" in box, box
        assert "640" not in box, box
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_check_file.png")
        print("결과 파일의 숫자: 근거 줄에 파일 대조, 펼치면 파일별 일치·찾지 못함")

        # 4) 사이드바: 켜져 있다는 초록 점은 없고, 보고 있지 않은 대화에 새 결과가 나오면 점이 생겼다가 열면 지워진다
        assert pg.locator(f".citem[data-chat='{chat_a}'] .dot").count() == 0, pg.inner_html(f".citem[data-chat='{chat_a}']")
        ask("화면 보여 줘", 4, wait=False)   # 2~3초 걸리는 답
        pg.wait_for_function(f"()=>S.chats['{chat_a}'].status==='working'", timeout=8000)
        pg.wait_for_selector(f".citem[data-chat='{chat_a}'] .dot.busy", timeout=5000)   # 일하는 중은 보인다
        pg.click(".tab[data-tab=home]")
        pg.wait_for_selector("#ncOpen", timeout=8000)
        pg.click("#ncOpen")
        pg.wait_for_function(f"()=>S.tab[S.cur]&&S.tab[S.cur]!=='{chat_a}'&&S.tab[S.cur]!=='home'", timeout=8000)
        chat_b = pg.evaluate("S.tab[S.cur]")
        pg.wait_for_function(f"()=>S.chats['{chat_a}'].status==='idle'&&S.chats['{chat_a}'].events.filter(e=>e.kind==='turn_end').length>=4", timeout=30000)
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

        # 5) 다른 대화의 조회: 새 대화(B)에서 A가 조회한 값을 쓴다
        ask("앞선 조회 시험", 1)
        pg.wait_for_selector("#col .evid", timeout=8000)
        last = open_last()
        box = last.locator(".ebox").inner_text()
        assert "다른 대화:" in box and "앞선 조회 1 · kosis_get_data" in box, box
        assert (folder / ".saia" / "lookups.jsonl").exists() or any(folder.glob("*/lookups.jsonl")), list(folder.iterdir())
        print("다른 대화의 조회: 같은 과제의 조회 기록과 맞춤")

        # 새 결과 점은 그 대화를 열면 지워진다
        pg.locator(f".citem[data-chat='{chat_a}']").click()
        pg.wait_for_function(f"()=>S.tab[S.cur]==='{chat_a}'", timeout=5000)
        pg.wait_for_timeout(300)
        assert pg.locator(f".citem[data-chat='{chat_a}'] .dot.new").count() == 0
        assert pg.locator(f".citem[data-chat='{chat_b}'] .dot").count() == 0   # B는 본 대화
        print("새 결과 점: 대화를 열면 지워짐")

        # 5-1) 같은 숫자가 여러 번: 대조에서 뺀 자리(「100명당」, 「× 100」)는 표시하지 않고 대조한 자리만 표시한다
        ask("같은 숫자 시험", 5)
        pg.wait_for_function("()=>document.querySelectorAll('#col .evid').length===4", timeout=8000)
        ans = pg.locator("#col .a.md").last
        assert ans.locator(".enum.no").all_inner_texts() == ["100"] and ans.locator(".enum").count() == 2, ans.inner_html()
        assert "100명당" in ans.inner_text() and ans.locator(".enum.no").evaluate("el=>el.nextSibling.textContent.startsWith('입니다')"), ans.inner_html()
        print("같은 숫자: 대조한 자리만 표시")

        # 5-2) 쉬는 동안의 대화 요약(0.6.10): 도구 줄 대신 한 줄 기록만 보인다(기록을 넣어 화면만 본다)
        cur = pg.evaluate("S.tab[S.cur]")
        pg.evaluate("""cid=>{const c=S.chats[cid],m={claudeCode:{toolName:'compact'}};
          c.events.push({kind:'update',chat:cid,t:Date.now()/1000,update:{sessionUpdate:'tool_call',toolCallId:'cmpX',title:'Compact conversation',kind:'think',status:'in_progress',_meta:m}},
                        {kind:'update',chat:cid,t:Date.now()/1000,update:{sessionUpdate:'tool_call_update',toolCallId:'cmpX',status:'completed',rawOutput:{trigger:'idle',preTokens:214833,postTokens:13439},_meta:m}},
                        {kind:'compacted',chat:cid,t:Date.now()/1000,pre:214833,post:13439,trigger:'idle'});render()}""", cur)
        col = pg.inner_text("#col")
        assert "대화가 길어 에이전트가 앞의 내용을 요약해 줄였습니다 · 214,833 → 13,439 토큰" in col and "Compact conversation" not in col, col[-400:]
        print("대화 요약: 도구 줄 없이 한 줄 기록")

        # 6) 영어 화면
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#col .evid", timeout=10000)
        first = pg.locator("#col .evid").first.inner_text()
        assert "Value only: 2" in first and "Matches data: 1" in first, first
        third = pg.locator("#col .evid").nth(2).inner_text()   # 대화 A의 세 번째 근거(파일 시험)
        assert "1 file(s) checked" in third and "Numbers to check in files: 1" in third, third
        assert "Value only: call 1: - 구성비(%): 0-14세 · 2030 = 8.7 (a different period than the answer refers to)" == \
            pg.get_attribute("#col .a.md .enum.weak >> nth=0", "title")
        pg.evaluate("I18N.set('ko')")
        assert not errors, errors
        print("영어 화면: 값만 같음, 파일 대조")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
    shutil.rmtree(work, ignore_errors=True)
