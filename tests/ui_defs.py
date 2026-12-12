"""자료 정의 화면 시험: 과제 대화의 근거에서 '이 자료를 과제 자료에 더하기'로 definitions.md를 만들고(자료 표에 한 줄), 머리의 '자료' 창에서 보고 고친다.
고친 정의는 다음 글에 함께 가고(대화에 알림), 버전이 다르면 근거 줄에 '과제 자료와 다름'이 붙는다. 에이전트가 요청을 받아 정의를 고치면
그 차례에 바뀐 줄이 보이고, 답의 코드 칸에는 복사 단추가 있다. 영어 화면도 본다. 사진은 /tmp/ui_defs_*.png."""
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
work = Path(tempfile.mkdtemp(prefix="saia-uidefs-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18943, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18943"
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
        ctx = b.new_context(viewport={"width": 1360, "height": 900})
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_timeout(800)
        pg.evaluate("dlgNew()")
        pg.fill("#nname", "자료 정의 시험")
        pg.click("[data-ok]")
        pg.wait_for_selector("#ncOpen", timeout=8000)
        pg.click("#ncOpen")
        pg.wait_for_selector("#view textarea", timeout=8000)
        folder = Path(pg.evaluate("curProject().path"))

        def ask(text, n):
            pg.fill("#view textarea", text)
            pg.keyboard.press("Enter")
            pg.wait_for_function("n=>{const c=S.chats[S.tab[S.cur]];return c&&c.events.filter(e=>e.kind==='turn_end').length>=n&&c.status==='idle'}", arg=n, timeout=30000)

        # 1) 정의가 없는 과제: 근거를 펼치면 '이 자료를 과제 자료에 더하기'
        ask("근거 시험", 1)
        pg.wait_for_selector("#col .evid", timeout=8000)
        pg.locator("#col .evid .evl").first.click()
        box = pg.locator("#col .ebox").first
        box.wait_for(timeout=5000)
        assert "과제 자료와 대조" in box.inner_text() and "이 과제에는 아직 자료 정의가 없습니다" in box.inner_text(), box.inner_text()
        assert box.locator("[data-defre]").count() == 0
        box.locator("[data-defadd]").click()
        pg.wait_for_selector(".toast:has-text('과제 자료에 더했습니다')", timeout=5000)
        txt = (folder / "definitions.md").read_text(encoding="utf-8")
        assert "| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB(인구·가구 v3) | g3-0.5 |  |\n" in txt and txt.startswith("# 자료 정의"), txt
        assert pg.locator("#col [data-defadd]").count() == 0   # 더한 뒤에는 단추가 없어진다
        ask("근거 시험", 2)   # 목록에 든 자료이고 버전도 같으면 더하기와 다시 확인 단추가 없다
        pg.locator("#col .evid .evl").last.click()
        pg.wait_for_function("()=>[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
        eb2 = pg.locator("#col .evid").last.locator(".ebox")
        assert "버전 g3-0.5: 과제에 고정한 버전과 같습니다" in eb2.inner_text() and eb2.locator("[data-defadd]").count() == 0 and eb2.locator("[data-defre]").count() == 0, eb2.inner_text()
        print("근거에서 더하기: definitions.md를 만들고 자료 표에 자료와 버전을 적음, 같으면 단추 없음")

        # 2) 머리의 '자료' 창에서 보고 고친다
        pg.click(".tab[data-dataart]")
        pg.wait_for_selector("#art .dview", timeout=5000)
        dv = pg.inner_text("#art .dview")
        assert pg.inner_text("#art .an") == "자료 정의" and "수요 DB(인구·가구 v3)" in dv and "g3-0.5" in dv and pg.locator("#art .dview table").count() == 1, dv
        assert "on" in pg.get_attribute(".tab[data-dataart]", "class") and "on" not in pg.get_attribute(".tab[data-arttoggle]", "class")
        pg.click("#dEdit")
        assert "자료 | 버전 | 표" in pg.inner_text("#art .redit .hint")
        pg.fill("#dpane", txt.replace("g3-0.5", "g3-0.6").replace("## 용어\n", "## 용어\n- 빈곤율: 처분가능소득 중위 50% 미만\n"))
        pg.click("#dSave")
        pg.wait_for_selector(".toast:has-text('자료 정의를 저장했습니다')", timeout=5000)
        assert "빈곤율: 처분가능소득 중위 50% 미만" in pg.inner_text("#art .dview")
        pg.screenshot(path="/tmp/ui_defs_panel.png")
        print("자료 창: 보기, 고치기, 저장")

        # 3) 다음 글에 정의가 함께 가고, 대화에 알림이 붙는다(같은 정의는 다시 보내지 않는다)
        ask("정의 받았나", 3)
        pg.wait_for_function("()=>{const a=[...document.querySelectorAll('#col .a.md')].pop();return a&&a.innerText.includes('정의 받음')}", timeout=8000)
        assert "정의 받음: 예 (g3-0.6)" in pg.locator("#col .a.md").last.inner_text(), pg.locator("#col .a.md").last.inner_text()
        assert pg.locator("#col .dnote").count() == 2 and "과제 자료 정의(definitions.md)를 함께 보냈습니다" in pg.inner_text("#col .dnote >> nth=1")   # 더한 뒤 한 번, 고친 뒤 한 번
        ask("근거 시험", 4)
        assert pg.locator("#col .dnote").count() == 2
        print("정의를 다음 글에 함께 보냄(한 번), 대화에 알림")

        # 4) 버전이 다르면 근거 줄에 '과제 자료와 다름'
        pg.wait_for_function("()=>{const l=[...document.querySelectorAll('#col .evid')].pop();return l&&l.innerText.includes('과제 자료와 다름')}", timeout=8000)
        last = pg.locator("#col .evid").last
        assert "과제 자료와 다름 1" in last.locator(".evl").inner_text(), last.locator(".evl").inner_text()
        last.locator(".evl").click()
        pg.wait_for_function("()=>[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
        ebox = last.locator(".ebox")
        assert "버전: 과제는 g3-0.6, 이번 조회는 g3-0.5" in ebox.inner_text(), ebox.inner_text()
        ebox.locator("[data-defre]").click()
        assert pg.input_value("#view textarea").startswith("과제 자료 정의(definitions.md)에 맞게 방금 답을 다시 확인해 주세요")
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_defs_check.png")
        print("버전이 다르면 근거 줄에 알림, 정의대로 다시 확인 요청을 입력 칸에 넣음")

        # 4-1) 에이전트가 요청을 받아 정의를 고치면 그 차례에 바뀐 줄이 보이고, 열어 둔 자료 창도 새로 읽는다. 다음 글에는 정의를 다시 보내지 않는다
        pg.fill("#view textarea", "")
        ask("정의 고쳐", 5)
        pg.wait_for_selector("#col .dchg", timeout=8000)
        assert "이번 차례에 자료 정의(definitions.md)가 바뀌었습니다 · 더한 줄 1 · 뺀 줄 1" in pg.inner_text("#col .dchg"), pg.inner_text("#col .dchg")
        pg.locator("#col .dchg .dnote").click()
        pg.wait_for_selector("#col .ddiff", timeout=5000)
        dd = pg.inner_text("#col .ddiff")
        assert pg.eval_on_selector("#col .dnote svg", "el=>getComputedStyle(el).fill") == "none"   # 알림 줄의 아이콘은 선으로 그린다(까맣게 채우지 않음)
        assert "+ | 수요 DB(인구·가구 v3) | g3-0.7 |" in dd and "- | 수요 DB(인구·가구 v3) | g3-0.6 |" in dd, dd
        pg.wait_for_function("()=>document.querySelector('#art .dview')&&document.querySelector('#art .dview').innerText.includes('g3-0.7')", timeout=8000)
        # 답의 코드 칸: 복사 단추
        code = pg.locator("#col .a.md pre").last
        assert code.locator(".cpy svg").count() == 1 and code.locator(".cpy").get_attribute("title") == "복사"   # 답 아래 복사 단추와 같은 아이콘
        code.locator(".cpy").click()
        pg.wait_for_selector(".toast:has-text('복사했습니다')", timeout=5000)
        assert pg.evaluate("navigator.clipboard.readText()").strip() == "| 수요 DB(인구·가구 v3) | g3-0.7 |  |"
        # 바뀐 줄 칸에도 복사 단추(뺀 줄이 있으면 +, - 표시와 함께 복사한다)
        pg.locator("#col .ddiff .cpy").click()
        pg.wait_for_function("()=>navigator.clipboard.readText().then(t=>t.startsWith('- |'))", timeout=5000)
        assert pg.evaluate("navigator.clipboard.readText()") == "- | 수요 DB(인구·가구 v3) | g3-0.6 |  |\n+ | 수요 DB(인구·가구 v3) | g3-0.7 |  |"
        assert pg.locator("#col .dwarn").count() == 0   # 자료 표가 있으면 알리지 않는다
        pg.locator("#col .dchg").scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_defs_change.png")
        ask("정의 받았나", 6)
        pg.wait_for_function("()=>[...document.querySelectorAll('#col .a.md')].pop().innerText.includes('정의 받음')", timeout=8000)
        assert "정의 받음: 아니오" in pg.locator("#col .a.md").last.inner_text()
        assert pg.locator("[data-rulesart]").count() == 0   # 지침은 오른쪽 창에 열지 않는다
        print("에이전트가 고친 정의: 바뀐 줄 표시, 자료 창 새로 읽음, 다음 글에 다시 보내지 않음, 코드 칸과 바뀐 줄 칸 복사")

        # 4-2) 에이전트가 자료 표 없이 제 구성으로 정의를 쓰면, 바뀐 줄 알림과 자료 창에 표가 없다고 알리고 고쳐 달라는 요청을 입력 칸에 넣을 수 있다
        ask("정의 새로 써", 7)
        pg.wait_for_function("()=>document.querySelectorAll('#col .dchg').length===2", timeout=8000)
        last = pg.locator("#col .dchg").last
        assert "「쓰는 자료와 버전」 표가 없어" in last.inner_text() and last.locator("[data-dfix]").count() == 1, last.inner_text()
        assert pg.locator("#col .dchg").first.locator("[data-dfix]").count() == 0   # 단추는 마지막 알림에만
        pg.wait_for_function("()=>document.querySelector('#art .dview')&&document.querySelector('#art .dview').innerText.includes('표가 없어')", timeout=8000)
        last.locator("[data-dfix]").click()
        assert "「| 자료 | 버전 | 표 |」 표로 옮겨 적어 주세요" in pg.input_value("#view textarea")
        pg.fill("#view textarea", "")
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_defs_notable.png")
        print("자료 표가 없는 정의: 바뀐 줄 알림과 자료 창에 알림, 고쳐 달라는 요청 넣기")

        # 5) 영어 화면
        pg.fill("#view textarea", "")
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector(".tab[data-dataart]", timeout=10000)
        pg.wait_for_timeout(1500)
        assert pg.inner_text(".tab[data-dataart]") == "Data", pg.inner_text(".tab[data-dataart]")
        pg.wait_for_selector("#art .an", timeout=5000)
        assert pg.inner_text("#art .an") == "Data definitions"
        ev4 = pg.locator("#col .evid", has_text="Differs from project data").first   # 버전이 달랐던 차례
        line = ev4.locator(".evl").inner_text()
        assert "Differs from project data: 1" in line, line
        if not ev4.locator(".ebox").count():
            ev4.locator(".evl").click()
        ev4.locator(".ebox").wait_for(timeout=5000)
        eb = ev4.locator(".ebox").inner_text()
        assert "Version: the project uses g3-0.6, this lookup used g3-0.5" in eb and "Check against project data" in eb, eb
        assert "Sent the project's data definitions" in pg.inner_text("#col .dnote >> nth=0")
        assert "The data definitions (definitions.md) changed in this turn · 1 line(s) added · 1 removed" in pg.inner_text("#col .dchg")
        assert pg.locator("#col .a.md pre .cpy").last.get_attribute("title") == "Copy"
        assert not errors, errors
        print("영어 화면: 자료 단추와 버전, 대조 줄, 알림")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
