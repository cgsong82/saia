"""근거 한 줄 화면 시험: 게이트(수요 DB) 결과로 답하면 답 아래에 근거 줄이 붙고 답의 숫자에 일치·찾지 못함 표시가 붙는지,
줄을 누르면 호출별 조건·결과·버전·유의사항·숫자 대조가 펼쳐지는지, 자료 조회 없이 숫자를 쓴 답에는 흐린 줄만 붙는지,
다시 열어도 근거가 남는지, 영어 화면도 본다. 사진은 /tmp/ui_evidence_*.png."""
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

        # 1) 게이트 결과로 쓴 답: 근거 줄과 숫자 표시
        ask("근거 시험", 1)
        pg.wait_for_selector("#col .evid", timeout=8000)
        line = pg.inner_text("#col .evid .evl")
        assert "출처: 수요 DB(인구·가구 v3) · 조회 12-11 19:33 · 호출 1건" in line and "자료와 일치 2" in line and "자료에서 찾지 못함 1" in line, line
        ok = pg.locator("#col .a.md .enum.ok").all_inner_texts()
        no = pg.locator("#col .a.md .enum.no").all_inner_texts()
        assert ok == ["1,737,745", "174만"] and no == ["150만"], (ok, no)
        assert pg.get_attribute("#col .enum.ok >> nth=1", "title") == "호출 1: 1인 · 가구 수 · 2020 = 1,737,745", pg.get_attribute("#col .enum.ok >> nth=1", "title")   # 맞은 칸(행 이름 · 시점)과 값
        under = "el=>getComputedStyle(el).borderBottomStyle"
        assert pg.eval_on_selector("#col .enum.ok", under) == "none"     # 일치한 숫자는 근거를 펼치기 전에는 밑줄이 없다
        assert pg.eval_on_selector("#col .enum.no", "el=>getComputedStyle(el).backgroundColor") != "rgba(0, 0, 0, 0)"   # 찾지 못한 숫자는 늘 보인다
        txt = pg.inner_text("#col .a.md")
        assert "2020년" in txt and "주 1)" in txt   # 연도와 주 번호는 표시하지 않는다(그대로 남음)
        pg.screenshot(path="/tmp/ui_evidence_line.png")
        print("근거 줄: 출처·조회 시각·호출 수, 일치 2·찾지 못함 1, 숫자 표시와 툴팁")

        # 2) 펼치기: 호출별 조건·결과·버전, 유의사항, 숫자 대조, 원문 보기, 근거 복사
        pg.locator("#col .evid .evl").click()
        pg.wait_for_selector("#col .ebox", timeout=5000)
        assert pg.eval_on_selector("#col .enum.ok", under) == "solid"    # 펼치면 일치한 숫자에 밑줄이 보인다
        box = pg.inner_text("#col .ebox")
        for w in ("count", "65세 이상 여부 = 65세 이상", "표 3행", "g3-0.5", "인구·가구 v3", "일반가구 밖 가구", "숫자 대조", "호출 1 · count", "174만 (1,737,745)",
                  "자료 정의는 과제에서 쓸 수 있습니다. 이 대화를 과제로 옮기면 쓸 수 있습니다"):   # 일반 대화에는 과제 자료 대조 대신 안내 한 줄
            assert w in box, (w, box)
        pg.screenshot(path="/tmp/ui_evidence_open.png")
        pg.locator("#col [data-evcopy]").click()
        pg.wait_for_selector(".toast:has-text('근거를 복사했습니다')", timeout=5000)
        assert pg.evaluate("navigator.clipboard.readText()") == "출처: 수요 DB(인구·가구 v3), 2026-12-11 조회"
        pg.locator("#col [data-evraw]").click()
        pg.wait_for_selector("pre.evraw", timeout=5000)
        assert "답에 쓸 것" in pg.inner_text("pre.evraw")
        pg.locator(".dlg [data-cancel]").click()
        print("펼친 근거: 조건·결과·버전·유의사항·숫자 대조, 출처 줄 복사, 기록 원문")

        # 3) 자료 조회 없이 숫자만 쓴 답: 흐린 줄, 숫자 표시 없음
        ask("숫자만 써", 2)
        pg.wait_for_function("()=>document.querySelectorAll('#col .evid').length===2", timeout=8000)
        last = pg.locator("#col .evid").last
        assert "none" in last.get_attribute("class") and "자료 조회 없이 쓴 숫자 2개" in last.inner_text(), last.inner_text()
        assert pg.locator("#col .a.md").last.locator(".enum").count() == 0
        last.locator(".evl").click()
        pg.wait_for_function("()=>document.querySelectorAll('#col .ebox').length===2", timeout=5000)
        assert "5,168만" in pg.locator("#col .ebox").last.inner_text()
        print("조회 없는 숫자: 흐린 줄과 목록, 답에는 표시 없음")

        # 4) 다시 열어도(새로 고침) 근거가 남는다
        pg.reload()
        pg.wait_for_selector("#rlist .rci", timeout=10000)
        pg.locator("#rlist .rci").first.click()   # 다시 켜면 새 대화 화면이 열리므로 최근 대화에서 연다
        pg.wait_for_selector("#col .evid", timeout=10000)
        assert pg.locator("#col .evid").count() == 2 and pg.locator("#col .enum.ok").count() == 2
        print("새로 고침 뒤에도 근거가 남음")

        # 5) 영어 화면
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#col .evid", timeout=10000)
        line = pg.inner_text("#col .evid .evl")
        assert "Source: 수요 DB(인구·가구 v3) · retrieved 12-11 19:33 · 1 call(s)" in line and "Matches data: 2" in line and "Not in data: 1" in line, line
        assert "written without a data lookup" in pg.locator("#col .evid").last.inner_text()
        pg.locator("#col .evid .evl").first.click()
        pg.wait_for_selector("#col .ebox", timeout=5000)
        box = pg.inner_text("#col .ebox")
        assert "Call and conditions" in box and "Number check" in box and "View raw record" in box and "Call 1 · count" in box, box
        pg.screenshot(path="/tmp/ui_evidence_en.png")
        print("영어 화면: 근거 줄과 펼친 근거가 영어")

        # 6) 실제 KOSIS 응답: 출처 줄의 이름, 안내문 없는 결과 요약, 찾지 못한 숫자 먼저, 일치는 호출별로
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#col .evid", timeout=10000)
        ask("KOSIS 시험", 3)
        pg.wait_for_function("()=>document.querySelectorAll('#col .evid').length===3", timeout=8000)
        last = pg.locator("#col .evid").last
        assert pg.locator("#col .a.md").last.locator(".etab").inner_text() == "이 표의 숫자 6개: 일치 6(호출 2)", pg.locator("#col .a.md").last.locator(".etab").inner_text()
        assert pg.locator("#col .a.md").last.locator(".enum.ok").first.evaluate(under) == "none"
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_evidence_kosis_closed.png")
        line = last.locator(".evl").inner_text()
        assert "출처: 국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002) · 조회" in line and "호출 2건" in line and "자료에서 찾지 못함 2" in line, line
        last.locator(".evl").click()
        pg.wait_for_function("()=>document.querySelectorAll('#col .ebox').length>=1&&[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
        box = last.locator(".ebox").inner_text()
        assert "🚨" not in box and "주요 인구지표" in box and "표 30행" in box and "분류항목 [DT_1BPA401]" in box, box
        assert box.index("찾지 못함") < box.index("호출 2 · kosis_get_data"), box
        assert pg.locator("#col .a.md").last.locator(".enum.no").all_inner_texts() == ["31", "100"]
        assert pg.locator("#col .a.md").last.locator(".enum.ok").first.evaluate(under) == "solid"
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_evidence_kosis.png")
        assert not errors, errors
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#col .etab", timeout=10000)
        assert pg.locator("#col .etab").last.inner_text() == "6 numbers in this table: 6 match (call 2)", pg.locator("#col .etab").last.inner_text()
        assert not errors, errors
        print("KOSIS 응답: 출처 이름과 표 번호, 안내문 없는 결과 요약, 표 아래 요약, 찾지 못한 숫자 먼저, 호출별 일치")

        # 7) 일반 대화를 과제로 옮기면 그 대화에서 한 조회가 과제의 조회 기록(lookups.jsonl)에 들어간다(0.6.9). 일반 대화에서는 남기지 않는다
        def post(path, body):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=20).read())
        cid = pg.evaluate("()=>S.tab[curProject().id]")
        pj = post("/api/project/create", {"name": "옮길 과제", "grade": "공개", "purpose": "", "location": ""})
        assert not list((work / "projects").glob("*/.saia/lookups.jsonl")), list((work / "projects").glob("*/.saia/lookups.jsonl"))
        post("/api/chat/move", {"id": cid, "project": pj["id"]})
        lk = Path(pj["path"]) / ".saia" / "lookups.jsonl"
        rows = [json.loads(x) for x in lk.read_text(encoding="utf-8").splitlines()]
        assert {r["chat"] for r in rows} == {cid} and any(r["tool"] == "kosis_get_data" and r["cells"] for r in rows), rows
        print("일반 대화를 과제로 옮기면 그 대화의 조회가 과제의 조회 기록에 들어감")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
