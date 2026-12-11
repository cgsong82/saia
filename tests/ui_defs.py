"""자료 정의 화면 시험: 과제 대화의 근거에서 '이 자료를 과제 자료에 더하기'로 definitions.md를 만들고, 머리의 '자료' 판에서 보고 고친다.
고친 정의는 다음 글에 함께 가고(대화에 알림), 판이 다르면 근거 줄에 '과제 자료와 다름'이 붙는다. 영어 화면도 본다. 사진은 /tmp/ui_defs_*.png."""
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
        pg = b.new_page(viewport={"width": 1360, "height": 900})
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
        assert "- 수요 DB(인구·가구 v3) | 판: g3-0.5" in txt and txt.startswith("# 자료 정의"), txt
        assert pg.locator("#col [data-defadd]").count() == 0   # 더한 뒤에는 단추가 없어진다
        print("근거에서 더하기: definitions.md를 만들고 자료와 판을 적음")

        # 2) 머리의 '자료' 판에서 보고 고친다
        pg.click(".tab[data-dataart]")
        pg.wait_for_selector("#art .dview", timeout=5000)
        assert pg.inner_text("#art .an") == "자료 정의" and "수요 DB(인구·가구 v3) | 판: g3-0.5" in pg.inner_text("#art .dview")
        assert "on" in pg.get_attribute(".tab[data-dataart]", "class") and "on" not in pg.get_attribute(".tab[data-arttoggle]", "class")
        pg.click("#dEdit")
        pg.fill("#dpane", txt.replace("g3-0.5", "g3-0.6").replace("## 용어\n", "## 용어\n- 빈곤율: 처분가능소득 중위 50% 미만\n"))
        pg.click("#dSave")
        pg.wait_for_selector(".toast:has-text('자료 정의를 저장했습니다')", timeout=5000)
        assert "빈곤율: 처분가능소득 중위 50% 미만" in pg.inner_text("#art .dview")
        pg.screenshot(path="/tmp/ui_defs_panel.png")
        print("자료 판: 보기, 고치기, 저장")

        # 3) 다음 글에 정의가 함께 가고, 대화에 알림이 붙는다(같은 정의는 다시 보내지 않는다)
        ask("정의 받았나", 2)
        pg.wait_for_function("()=>{const a=[...document.querySelectorAll('#col .a.md')].pop();return a&&a.innerText.includes('정의 받음')}", timeout=8000)
        assert "정의 받음: 예 (g3-0.6)" in pg.locator("#col .a.md").last.inner_text(), pg.locator("#col .a.md").last.inner_text()
        assert pg.locator("#col .dnote").count() == 1 and "과제 자료 정의(definitions.md)를 함께 보냈습니다" in pg.inner_text("#col .dnote")
        ask("근거 시험", 3)
        assert pg.locator("#col .dnote").count() == 1
        print("정의를 다음 글에 함께 보냄(한 번), 대화에 알림")

        # 4) 판이 다르면 근거 줄에 '과제 자료와 다름'
        pg.wait_for_function("()=>{const l=[...document.querySelectorAll('#col .evid')].pop();return l&&l.innerText.includes('과제 자료와 다름')}", timeout=8000)
        last = pg.locator("#col .evid").last
        assert "과제 자료와 다름 1" in last.locator(".evl").inner_text(), last.locator(".evl").inner_text()
        last.locator(".evl").click()
        pg.wait_for_function("()=>[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
        ebox = last.locator(".ebox")
        assert "판: 과제는 g3-0.6, 이번 조회는 g3-0.5" in ebox.inner_text(), ebox.inner_text()
        ebox.locator("[data-defre]").click()
        assert pg.input_value("#view textarea").startswith("과제 자료 정의(definitions.md)에 맞게 방금 답을 다시 확인해 주세요")
        last.scroll_into_view_if_needed()
        pg.screenshot(path="/tmp/ui_defs_check.png")
        print("판이 다르면 근거 줄에 알림, 정의대로 다시 확인 요청을 입력 칸에 넣음")

        # 5) 영어 화면
        pg.fill("#view textarea", "")
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector(".tab[data-dataart]", timeout=10000)
        pg.wait_for_timeout(1500)
        assert pg.inner_text(".tab[data-dataart]") == "Data", (pg.inner_text(".tab[data-dataart]"), pg.inner_text(".tab[data-rulesart]"))
        pg.wait_for_selector("#art .an", timeout=5000)
        assert pg.inner_text("#art .an") == "Data definitions"
        line = pg.locator("#col .evid").last.locator(".evl").inner_text()
        assert "Differs from project data: 1" in line, line
        pg.locator("#col .evid").last.locator(".evl").click()
        pg.wait_for_function("()=>[...document.querySelectorAll('#col .evid')].pop().querySelector('.ebox')", timeout=5000)
        eb = pg.locator("#col .evid").last.locator(".ebox").inner_text()
        assert "Release: the project uses g3-0.6, this lookup used g3-0.5" in eb and "Check against project data" in eb, eb
        assert "Sent the project's data definitions" in pg.inner_text("#col .dnote")
        assert not errors, errors
        print("영어 화면: 자료 단추와 판, 대조 줄, 알림")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
