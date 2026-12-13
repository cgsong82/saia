"""출처 한 줄 화면 시험(0.7.0): 자료를 조회해 답하면 답 아래에 출처 줄(출처 이름, 조회 시각, 호출 수)이 붙고 답의 숫자에는 아무 표시도 없는지,
줄을 누르면 호출별 조건·결과·버전·유의사항이 펼쳐지고 원문 보기와 출처 복사가 되는지, 조회 없이 쓴 답에는 줄이 없는지,
다시 열어도 출처 줄이 남는지, 실제 KOSIS 응답의 출처 이름, 영어 화면을 본다. 사진은 /tmp/ui_evidence_*.png."""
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
work = Path(tempfile.mkdtemp(prefix="saia-uiev-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18941, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18941"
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
        ctx = b.new_context(viewport={"width": 1300, "height": 950})
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#gq", timeout=10000)

        def ask(text, n):
            if pg.locator("#gq").count():
                pg.fill("#gq", text)
            else:
                pg.fill(".composer textarea", text)
            pg.keyboard.press("Enter")
            pg.wait_for_function("n=>{const p=curProject();const c=p&&S.chats[S.tab[p.id]];return c&&c.events.filter(e=>e.kind==='turn_end').length>=n&&c.status==='idle'}",
                                 arg=n, timeout=30000)

        # 1) 게이트 결과로 쓴 답: 출처 줄만 붙고 답의 숫자에는 표시가 없다
        ask("근거 시험", 1)
        pg.wait_for_selector("#col .evid", timeout=8000)
        line = pg.inner_text("#col .evid .evl")
        assert "출처: 수요 DB(인구·가구 v3) · 조회 12-11 19:33 · 호출 1건" in line, line
        for w in ("일치", "찾지 못함", "값만 같음"):
            assert w not in line, (w, line)
        ans = pg.locator("#col .a.md").first
        assert ans.locator("span[class^='e'], .enum, .etab").count() == 0, ans.inner_html()
        assert "1,737,745" in ans.inner_text() and "주 1)" in ans.inner_text()
        pg.screenshot(path="/tmp/ui_evidence_line.png")
        print("출처 줄: 출처 이름·조회 시각·호출 수, 답에는 숫자 표시 없음")

        # 2) 펼치기: 호출별 조건·결과·버전, 유의사항, 원문 보기, 출처 복사
        pg.locator("#col .evid .evl").click()
        pg.wait_for_selector("#col .ebox", timeout=5000)
        box = pg.inner_text("#col .ebox")
        for w in ("count", "65세 이상 여부 = 65세 이상", "표 3행", "g3-0.5", "인구·가구 v3", "일반가구 밖 가구",
                  "자료 정의는 과제에서 쓸 수 있습니다. 이 대화를 과제로 옮기면 쓸 수 있습니다"):   # 일반 대화에는 과제 자료 대조 대신 안내 한 줄
            assert w in box, (w, box)
        for w in ("숫자 대조", "찾지 못함", "앞선 조회"):
            assert w not in box, (w, box)
        pg.screenshot(path="/tmp/ui_evidence_open.png")
        pg.locator("#col [data-evcopy]").click()
        pg.wait_for_selector(".toast:has-text('근거를 복사했습니다')", timeout=5000)
        assert pg.evaluate("navigator.clipboard.readText()") == "출처: 수요 DB(인구·가구 v3), 2026-12-11 조회"
        pg.locator("#col [data-evraw]").click()
        pg.wait_for_selector("pre.evraw", timeout=5000)
        assert "답에 쓸 것" in pg.inner_text("pre.evraw")
        pg.locator(".dlg [data-cancel]").click()
        print("펼친 근거: 조건·결과·버전·유의사항, 출처 줄 복사, 기록 원문")

        # 3) 자료 조회 없이 숫자만 쓴 답: 출처 줄이 붙지 않는다
        ask("숫자만 써", 2)
        pg.wait_for_function("()=>document.querySelectorAll('#col .a.md').length===2", timeout=8000)
        pg.wait_for_timeout(300)
        assert pg.locator("#col .evid").count() == 1, pg.locator("#col .evid").count()
        print("조회 없는 답: 출처 줄 없음")

        # 4) 다시 열어도(새로 고침) 출처 줄이 남는다
        pg.reload()
        pg.wait_for_selector("#rlist .rci", timeout=10000)
        pg.locator("#rlist .rci").first.click()   # 다시 켜면 새 대화 화면이 열리므로 최근 대화에서 연다
        pg.wait_for_selector("#col .evid", timeout=10000)
        assert pg.locator("#col .evid").count() == 1
        print("새로 고침 뒤에도 출처 줄이 남음")

        # 5) 실제 KOSIS 응답: 출처 줄의 이름과 표 번호, 안내문 없는 결과 요약
        ask("KOSIS 시험", 3)
        pg.wait_for_function("()=>document.querySelectorAll('#col .evid').length===2", timeout=8000)
        last = pg.locator("#col .evid").last
        line = last.locator(".evl").inner_text()
        assert "출처: 국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002) · 조회" in line and "호출 2건" in line, line
        assert pg.locator("#col .a.md").last.locator(".enum, .etab").count() == 0
        last.locator(".evl").click()
        pg.wait_for_function("()=>[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
        box = last.locator(".ebox").inner_text()
        assert "🚨" not in box and "주요 인구지표" in box and "표 30행" in box and "분류항목 [DT_1BPA401]" in box and "kosis_get_data (kosis)" in box, box
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_evidence_kosis.png")
        assert not errors, errors
        print("KOSIS 응답: 출처 이름과 표 번호, 안내문 없는 결과 요약")

        # 6) 영어 화면
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#col .evid", timeout=10000)
        line = pg.inner_text("#col .evid .evl")
        assert "Source: 수요 DB(인구·가구 v3) · retrieved 12-11 19:33 · 1 call(s)" in line, line
        pg.locator("#col .evid .evl").first.click()
        pg.wait_for_selector("#col .ebox", timeout=5000)
        box = pg.inner_text("#col .ebox")
        assert "Call and conditions" in box and "View raw record" in box and "Number check" not in box, box
        pg.screenshot(path="/tmp/ui_evidence_en.png")
        pg.evaluate("I18N.set('ko')")
        assert not errors, errors
        print("영어 화면: 출처 줄과 펼친 근거가 영어")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
