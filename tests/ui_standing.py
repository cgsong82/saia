"""상시 과제 화면 시험(0.8.0): 상시 서버 연결 대화상자, 왼쪽 「상시 과제」와 승인 대기 수, 승인 화면(펼쳐 본문 보기, 메모 남겨 승인),
관할 밖이면 결정 단추 대신 기다림 안내, 필요 목록 보태기와 해결, 결정 기록, 제안 올리기, 이 PC 과제와 잇기, 영어 화면.
사진은 /tmp/ui_standing_*.png."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-uist-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18943, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18943"

# 상시 서버: 관리자(리드), 가람(소득 관할), 나래
root = work / "server"
run = lambda *a: subprocess.run([sys.executable, str(SRC / "saia_runner.py"), "--root", str(root), *a], capture_output=True, text=True, check=True).stdout
key_of = lambda out: [w for w in out.split() if w.startswith("saia_")][0]
k_admin, k_a, k_b = key_of(run("add-member", "관리자", "--admin")), key_of(run("add-member", "가람")), key_of(run("add-member", "나래"))
run("new-project", "demo", "--name", "시험 상시 과제", "--purpose", "점검 시험", "--leads", "관리자")
pj = json.loads((root / "projects/demo/project.json").read_text(encoding="utf-8"))
pj["areas"] = {"소득": ["가람"], "돌봄": ["나래"]}
(root / "projects/demo/project.json").write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
inbox = root / "projects/demo/inbox/proposals"
(inbox / "a.md").write_text("---\ntitle: 지표 A 갱신\nkind: update\narea: 소득\ntarget: tables/indicators.csv\nby: 공표 확인 작업\n---\n\n## 바꾸려는 것\n- 10.2 → 10.5\n\n## 근거\n- 공표 표 확인\n", encoding="utf-8")
(inbox / "b.md").write_text("---\ntitle: 지표 B 정의 바꾸기\nkind: change\narea: 돌봄\nby: 정의 점검\n---\n\n본문\n", encoding="utf-8")
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    rport = s.getsockname()[1]
runner = subprocess.Popen([sys.executable, str(SRC / "saia_runner.py"), "--root", str(root), "serve", "--port", str(rport), "--inbox-every", "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
rurl = f"http://127.0.0.1:{rport}"
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))

try:
    for u in (base + "/api/state", rurl + "/api/health"):
        for _ in range(100):
            try:
                urllib.request.urlopen(u, timeout=5)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
    for _ in range(60):   # 서버가 inbox의 두 제안을 받아 번호를 붙일 때까지
        if not list(inbox.glob("*.md")):
            break
        time.sleep(0.5)
    assert not list(inbox.glob("*.md")), "inbox를 비우지 못함"
    # 이 PC의 과제 하나
    req = urllib.request.Request(base + "/api/project/create", data=json.dumps({"name": "PC 분석", "grade": "공개", "location": str(work / "projects")}).encode(), headers={"Content-Type": "application/json", "Origin": base})
    pcid = json.loads(urllib.request.urlopen(req, timeout=10).read())["id"]

    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_context(viewport={"width": 1300, "height": 900}).new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))

        def wait_toast(word, timeout=8000):   # 알림은 사라지므로 화면의 toast 함수가 받은 글을 모아 본다
            end = time.time() + timeout / 1000
            while time.time() < end:
                got = pg.evaluate("() => window.__toasts || []")
                if any(word in t for t in got):
                    pg.evaluate("() => { window.__toasts = []; }")
                    return
                pg.wait_for_timeout(100)
            raise AssertionError(f"알림 없음: {word} / 받은 알림: {got}")
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#gq", timeout=10000)
        pg.evaluate("() => { window.__toasts = []; const t0 = window.toast; window.toast = t => { window.__toasts.push(t); t0(t); }; }")
        assert pg.locator("#stSec").is_hidden()

        # 1) 연결: 새로 만들기 → 상시 서버 연결, 틀린 키는 거절, 맞는 키는 저장
        def connect(key):
            pg.click("#btnCreate")
            pg.locator("#optMenu .oi", has_text="상시 서버").click()
            pg.wait_for_function("() => document.activeElement && document.activeElement.id === 'stUrl'")   # 대화상자가 첫 칸에 초점을 준 뒤에 쓴다
            pg.fill("#stUrl", rurl)
            pg.fill("#stKey", key)
            pg.locator(".dlg [data-ok]").click()
        connect("saia_wrong")
        wait_toast("키를 다시 넣어 주세요")
        pg.locator(".dlg [data-cancel]").click()
        connect(k_a)
        wait_toast("가람 이름으로 연결했습니다")
        pg.wait_for_selector("#stlist .stitem", timeout=8000)
        assert pg.locator("#stSec").is_visible() and pg.inner_text("#stlist .stitem .stb") == "2"
        assert k_a not in pg.content() and k_a not in json.dumps(pg.evaluate("S.st.conf"))
        print("연결: 틀린 키 거절, 연결 뒤 왼쪽에 상시 과제와 승인 대기 2")

        # 2) 승인 화면: 내 관할(소득)은 결정 단추, 관할 밖(돌봄)은 기다림 안내
        pg.locator("#stlist .stitem").click()
        pg.wait_for_selector(".stv .stcard", timeout=8000)
        assert pg.locator(".stv .stcard").count() == 2
        mine = pg.locator(".stcard", has_text="지표 A 갱신")
        other = pg.locator(".stcard", has_text="지표 B 정의 바꾸기")
        assert mine.locator("[data-dec=approve]").count() == 1 and other.locator("[data-dec]").count() == 0
        assert "관할자의 결정을 기다립니다" in other.inner_text() and "나래" in other.inner_text()
        assert "자료 갱신" in mine.inner_text() and "정본 변경" in other.inner_text() and "공표 확인 작업" in mine.inner_text()
        mine.locator(".h").click()
        pg.wait_for_selector(".stcard .stbody.md li", timeout=8000)
        assert "10.2 → 10.5" in pg.locator(".stcard .stbody").first.inner_text()
        pg.screenshot(path="/tmp/ui_standing_pending.png")
        mine = pg.locator(".stcard", has_text="지표 A 갱신")
        mine.locator("[data-note]").fill("공표 표와 대조함")
        mine.locator("[data-dec=approve]").click()
        wait_toast("승인했습니다")
        pg.wait_for_function("()=>document.querySelectorAll('.stv .stcard').length===1", timeout=8000)
        assert pg.inner_text("#stlist .stitem .stb") == "1"
        pg.locator("[data-sttab=approved]").click()
        card = pg.locator(".stv .stcard").first
        assert "승인됨" in card.inner_text() and "가람" in card.inner_text() and "공표 표와 대조함" in card.inner_text()
        pg.locator("[data-sttab=decisions]").click()
        row = pg.locator(".stv .strow").first.inner_text()
        assert "지표 A 갱신" in row and "승인됨" in row and "공표 표와 대조함" in row, row
        print("승인 화면: 관할만 결정 단추, 본문 펼침, 메모 남겨 승인, 결정 기록")

        # 3) 필요 목록: 보태기와 해결
        pg.locator("[data-sttab=backlog]").click()
        pg.fill("#stBTitle", "연령별 자료 표")
        pg.fill("#stBWhy", "다음 점검에 씀")
        pg.click("#stBAdd")
        pg.wait_for_selector(".stv .strow[data-bid]", timeout=8000)
        assert "연령별 자료 표" in pg.inner_text(".stv .strow") and "다음 점검에 씀" in pg.inner_text(".stv .strow")
        assert "1" in pg.inner_text("[data-sttab=backlog] .kc")
        pg.locator(".strow [data-bst=done]").click()
        pg.wait_for_selector(".stv .tsec", timeout=8000)
        assert "열린 항목이 없습니다" in pg.inner_text(".stlist") and "해결함" in pg.inner_text(".stlist")
        print("필요 목록: 보태기와 해결")

        # 4) 제안 올리기(사람이 직접): 관할자가 붙고 승인 대기에 보인다
        pg.click("#stPropose")
        pg.fill("#spTitle", "지표 C 표 추가")
        pg.fill("#spArea", "돌봄")
        pg.select_option("#spKind", "improve")
        pg.fill("#spBody", "다음부터 쓴다")
        pg.locator(".dlg [data-ok]").click()
        wait_toast("을 올렸습니다")
        pg.wait_for_function("()=>document.querySelectorAll('.stv .stcard').length===2", timeout=8000)
        new = pg.locator(".stcard", has_text="지표 C 표 추가")
        assert "업무 개선" in new.inner_text() and "나래" in new.inner_text() and new.locator("[data-dec]").count() == 0
        print("제안 올리기: 관할자 자동, 관할 밖이라 결정 단추 없음")

        # 5) 이 PC 과제와 잇기
        pg.click("#stLink")
        pg.locator(".dlg .stlinks input").check()
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_function("()=>S.projects.some(p=>p.standing==='demo')", timeout=8000)
        assert pg.inner_text("#stLink .kc") == "1"
        assert json.loads((app / "projects.json").read_text(encoding="utf-8"))[0]["standing"] == "demo"
        print("잇기: PC 과제", pcid, "→ demo")

        # 6) 다른 사람(관리자)으로 바꾸면 모든 제안에 결정 단추, 거절
        connect(k_admin)
        wait_toast("관리자 이름으로 연결했습니다")
        pg.locator("[data-sttab=pending]").click()
        pg.wait_for_function("()=>document.querySelectorAll('.stv .stcard [data-dec=reject]').length===2", timeout=8000)
        assert "관리자" in pg.inner_text(".stv .stme")
        pg.once("dialog", lambda d: d.accept())
        pg.locator(".stcard", has_text="지표 B 정의 바꾸기").locator("[data-dec=reject]").click()
        wait_toast("거절했습니다")
        pg.locator("[data-sttab=past]").click()
        assert "거절함" in pg.inner_text(".stv .stcard")
        pg.locator("[data-sttab=pending]").click()
        pg.screenshot(path="/tmp/ui_standing_admin.png")
        print("관리자: 모든 제안 결정 가능, 메모 없는 거절은 확인 뒤")

        # 7) 서버 쪽 새 제안이 들어오면 새로 고침으로 보인다(1분 주기는 기다리지 않는다)
        (inbox / "c.md").write_text("---\ntitle: 서버 에이전트 제안\nkind: improve\n---\n\n검사 규칙 개선\n", encoding="utf-8")
        for _ in range(60):
            if not list(inbox.glob("*.md")):
                break
            time.sleep(0.5)
        pg.click("#stRefresh")
        pg.wait_for_selector(".stcard:has-text('서버 에이전트 제안')", timeout=8000)
        print("서버 에이전트 제안이 새로 고침에 보임")

        # 8) 영어 화면: 보던 상시 과제로 돌아오고 문구가 영어
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector(".stv .stcard", timeout=10000)
        txt = pg.inner_text("#main")
        for w in ("Awaiting approval", "Backlog", "Decision log", "Raise a proposal", "Link projects on this PC", "Raised by"):
            assert w in txt, (w, txt[:400])
        assert "Standing projects" in pg.inner_text("aside")
        pg.screenshot(path="/tmp/ui_standing_en.png")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector(".stv .stcard", timeout=10000)
        assert not errors, errors
        print("영어 화면")

        # 9) 연결 끊기: 왼쪽 구역이 사라진다
        pg.click("#btnCreate")
        pg.locator("#optMenu .oi", has_text="상시 서버 연결 설정").click()
        pg.click("#stOff")
        pg.wait_for_function("()=>document.querySelector('#stSec').hidden", timeout=8000)
        assert not errors, errors
        print("연결 끊기")
        print("모든 시험 통과")
finally:
    srv.terminate()
    runner.terminate()
    srv.wait(timeout=10)
    runner.wait(timeout=10)
