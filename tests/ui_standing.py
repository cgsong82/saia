"""상시 과제 화면 시험(0.8.0): 상시 서버 연결, 왼쪽 「상시 과제」와 내가 결정할 수, 개요(호와 단계, 내가 결정할 제안, 최근 활동),
제안(관할에 따른 결정 단추, 표 변경 미리 보기, 의견, 승인하면 표에 반영, 거절), 관리 표(찾기, 정렬, 행 고치기 제안, 엑셀 내보내기),
필요 목록, 정기 작업(지금 실행과 실행 기록), 과제 설정(관할), 호 고정과 고정본, 이 PC 과제와 잇기, 영어 화면, 연결 끊기.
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
sys.path.insert(0, str(SRC))
import saia_runner as R  # noqa: E402

work = Path(tempfile.mkdtemp(prefix="saia-uist-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18943, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18943"

# 상시 서버: 관리자(리드), 가람(소득 관할), 나래(돌봄 관할)
R.ROOT = work / "server"
k_admin, k_a, k_b = R.add_member("관리자", admin=True), R.add_member("가람"), R.add_member("나래")
admin = R.member_by_key(k_admin)
R.new_project("demo", name="시험 상시 과제", purpose="점검 시험", leads=["관리자"])
R.save_settings("demo", admin, {"areas": {"소득": ["가람"], "돌봄": ["나래"]},
                                "issue_stages": [{"name": "진단", "area": "소득"}, {"name": "점검", "area": "돌봄"}, {"name": "종합", "area": ""}]})
R.create_table("demo", admin, "ind", title="지표 표", key="지표", columns=["지표", "값", "기준"], area="소득", notes={"값": "공표 값"})
d = R.ROOT / "projects" / "demo"
(d / "tables/ind.csv").write_text("\ufeff지표,값,기준\n지표 A,10.2,2024\n지표 B,3.1,2024\n지표 C,7,2024\n", encoding="utf-8")
R.create_issue("demo", admin, "2027-1", "2027년 1호(봄호)", "2027-03-05", "2027-04-15")
(d / "jobs/watch.py").write_text("print('새 공표 없음')\n", encoding="utf-8")
(d / "jobs/watch.md").write_text("---\ntitle: 공표 확인\nevery: weekly mon 07:00\nkind: script\nrun: watch.py\narea: 소득\n---\n\n공표를 확인한다.\n", encoding="utf-8")
inbox = d / "inbox/proposals"
(inbox / "a.md").write_text("---\ntitle: 지표 A 2025 갱신\nkind: update\nby: 공표 확인 작업\n---\n\n## 근거\n- 공표 표 확인\n\n```saia-patch\n"
                            '{"table": "ind", "upsert": [{"지표": "지표 A", "값": "10.5", "기준": "2025"}]}\n```\n', encoding="utf-8")
(inbox / "b.md").write_text("---\ntitle: 지표 B 정의 바꾸기\nkind: change\narea: 돌봄\nby: 정의 점검\n---\n\n본문\n", encoding="utf-8")
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    rport = s.getsockname()[1]
runner = subprocess.Popen([sys.executable, str(SRC / "saia_runner.py"), "--root", str(R.ROOT), "serve", "--port", str(rport), "--inbox-every", "1"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    for _ in range(60):
        if not list(inbox.glob("*.md")):
            break
        time.sleep(0.5)
    assert not list(inbox.glob("*.md")), "inbox를 비우지 못함"
    req = urllib.request.Request(base + "/api/project/create", data=json.dumps({"name": "PC 분석", "grade": "공개", "location": str(work / "projects")}).encode(),
                                 headers={"Content-Type": "application/json", "Origin": base})
    pcid = json.loads(urllib.request.urlopen(req, timeout=10).read())["id"]

    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_context(viewport={"width": 1360, "height": 900}).new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#gq", timeout=10000)
        pg.evaluate("() => { window.__toasts = []; const t0 = window.toast; window.toast = t => { window.__toasts.push(t); t0(t); }; }")
        assert pg.locator("#stSec").is_hidden()

        def wait_toast(word, timeout=8000):   # 알림은 사라지므로 화면의 toast 함수가 받은 글을 모아 본다
            end = time.time() + timeout / 1000
            while time.time() < end:
                got = pg.evaluate("() => window.__toasts || []")
                if any(word in t for t in got):
                    pg.evaluate("() => { window.__toasts = []; }")
                    return
                pg.wait_for_timeout(100)
            raise AssertionError(f"알림 없음: {word} / 받은 알림: {got}")

        def connect(key):
            pg.click("#btnCreate")
            pg.locator("#optMenu .oi", has_text="상시 서버").click()
            pg.wait_for_function("() => document.activeElement && document.activeElement.id === 'stUrl'")   # 대화상자가 첫 칸에 초점을 준 뒤에 쓴다
            pg.fill("#stUrl", rurl)
            pg.fill("#stKey", key)
            pg.locator(".dlg [data-ok]").click()

        def tab(name):
            pg.click(f"[data-sttab={name}]")
            pg.wait_for_selector(f".stlist[data-tab={name}]", timeout=8000)

        # 1) 연결: 틀린 키는 거절, 맞는 키는 저장하고 왼쪽에 내가 결정할 수
        connect("saia_wrong")
        wait_toast("키를 다시 넣어 주세요")
        pg.locator(".dlg [data-cancel]").click()
        connect(k_a)
        wait_toast("가람 이름으로 연결했습니다")
        pg.wait_for_selector("#stlist .stitem", timeout=8000)
        assert pg.inner_text("#stlist .stitem .stb.mine") == "1"   # 승인 대기 2건 중 가람이 결정할 것 1건
        assert k_a not in pg.content() and k_a not in json.dumps(pg.evaluate("S.st.conf"))
        print("연결: 틀린 키 거절, 왼쪽에 내가 결정할 수")

        # 2) 개요: 타일, 이번 호와 단계(관할자만 바꿈), 내가 결정할 제안, 최근 활동
        pg.locator("#stlist .stitem").click()
        pg.wait_for_selector(".sttiles", timeout=8000)
        tiles = pg.inner_text(".sttiles")
        assert "2\n승인 대기" in tiles and "내가 결정할 것 1" in tiles and "관리 표" in tiles, tiles
        assert "2027년 1호(봄호)" in pg.inner_text(".stissbig") and "D-" in pg.inner_text(".stv .sthead")
        assert pg.locator(".ststage").count() == 3 and pg.locator("[data-iss=freeze]").count() == 0   # 리드가 아니면 호 고정 없음
        pg.locator(".ststage").nth(0).click()
        pg.locator("#optMenu .oi", has_text="진행 중").click()
        pg.wait_for_selector(".ststage.s-doing", timeout=8000)
        pg.locator(".ststage").nth(1).click()   # 돌봄 단계는 나래만
        wait_toast("이 단계의 관할자나 리드만 바꿀 수 있습니다")
        assert pg.locator(".strowx").count() == 1 and "지표 A 2025 갱신" in pg.inner_text(".strowx")
        assert "제안함" in pg.inner_text(".sthome") and "호 열림" in pg.inner_text(".sthome")
        pg.screenshot(path="/tmp/ui_standing_home.png")
        print("개요: 이번 호 단계 관할, 내가 결정할 제안, 최근 활동")

        # 3) 제안: 표 변경 미리 보기, 의견, 승인하면 표에 반영
        pg.locator(".strowx").click()
        pg.wait_for_selector(".stcard.open .stdiff", timeout=8000)
        diff = pg.inner_text(".stcard.open .stdiff")
        assert "지표 A" in diff and "10.2" in diff and "10.5" in diff and "고침" in diff, diff
        other = pg.locator(".stcard", has_text="지표 B 정의 바꾸기")
        assert other.locator("[data-dec]").count() == 0 and "관할자의 결정을 기다립니다" in other.inner_text() and "나래" in other.inner_text()
        mine = pg.locator(".stcard.open")
        mine.locator("[data-comment]").fill("출처 표 번호도 적어 주세요")
        mine.locator("[data-csend]").click()
        pg.wait_for_selector(".stcard.open .stcomm .cm", timeout=8000)
        assert "출처 표 번호도 적어 주세요" in pg.inner_text(".stcard.open .stcomm")
        pg.screenshot(path="/tmp/ui_standing_proposal.png")
        pg.locator(".stcard.open [data-note]").fill("공표 표와 대조함")
        pg.locator(".stcard.open [data-dec=approve]").click()
        wait_toast("승인하고 표에 반영했습니다")
        assert R.read_table("demo", "ind")["data"][0] == ["지표 A", "10.5", "2025"]
        pg.click("[data-fs=past]")
        pg.wait_for_selector(".stcard .stst.s-done", timeout=8000)
        assert "table ind: 1 updated" in pg.inner_text(".stcard") and "공표 표와 대조함" in pg.inner_text(".stcard")
        print("제안: 표 변경 미리 보기, 의견, 승인하면 표에 반영")

        # 4) 관리 표: 찾기, 정렬, 행을 눌러 고치기 제안
        tab("tables")
        pg.wait_for_selector(".stgrid tbody tr", timeout=8000)
        assert pg.locator(".stgrid tbody tr").count() == 3 and "10.5" in pg.inner_text(".stgrid")
        pg.fill("#stTq", "지표 B")
        pg.wait_for_function("() => document.querySelectorAll('.stgrid tbody tr').length === 1")
        pg.fill("#stTq", "")
        pg.wait_for_function("() => document.querySelectorAll('.stgrid tbody tr').length === 3")
        pg.locator(".stgrid th", has_text="값").click()
        pg.wait_for_function("() => document.querySelector('.stgrid tbody tr td').textContent === '지표 B'")   # 3.1 < 7 < 10.5
        pg.locator(".stgrid tbody tr", has_text="지표 C").click()
        pg.wait_for_selector(".strowf")
        pg.locator(".strowf input[data-col='1']").fill("7.4")
        assert "1칸이 바뀝니다" in pg.inner_text("#srSum")
        pg.fill("#srBody", "새 공표")
        pg.locator(".dlg [data-ok]").click()
        wait_toast("을 올렸습니다")
        pg.wait_for_selector(".sttab b.pend", timeout=8000)
        pg.screenshot(path="/tmp/ui_standing_tables.png")
        print("관리 표: 찾기, 정렬, 행 고치기 제안")

        # 5) 이 PC 과제와 잇기, 엑셀 내보내기는 이은 과제의 results 폴더로
        pg.click("#stMore")
        pg.locator("#optMenu .oi", has_text="이 PC 과제와 잇기").click()
        pg.locator(".dlg .stlinks input").check()
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_function("()=>S.projects.some(p=>p.standing==='demo')", timeout=8000)
        assert json.loads((app / "projects.json").read_text(encoding="utf-8"))[0]["standing"] == "demo"
        tab("tables")
        pg.wait_for_selector("#stTXlsx")
        pg.click("#stTXlsx")
        wait_toast("에 저장했습니다")
        xl = list((work / "projects").rglob("results/지표 표_*.xlsx"))
        assert xl, list((work / "projects").rglob("*"))
        import openpyxl
        ws = openpyxl.load_workbook(xl[0])["지표 표"]
        assert ws["A2"].value == "지표 A" and ws["B2"].value == 10.5
        print("잇기와 엑셀 내보내기:", pcid, xl[0].name)
        pg.locator(".pitem", has_text="PC 분석").click()   # 이은 PC 과제의 머리에 상시 과제가 보이고, 누르면 그리로 간다
        pg.wait_for_selector("#pStand", timeout=8000)
        assert "시험 상시 과제" in pg.inner_text("#pStand")
        pg.click("#pStand")
        pg.wait_for_selector(".stv .tabs", timeout=8000)
        print("PC 과제 머리의 상시 과제 표시")

        # 6) 필요 목록
        tab("backlog")
        pg.fill("#stBTitle", "연령별 자료 표")
        pg.fill("#stBWhy", "다음 점검에 씀")
        pg.select_option("#stBArea", "소득")
        pg.click("#stBAdd")
        pg.wait_for_selector(".stv .strow[data-bid]", timeout=8000)
        assert "연령별 자료 표" in pg.inner_text(".stv .strow") and "소득" in pg.inner_text(".stv .strow")
        pg.locator(".strow [data-bst=done]").click()
        pg.wait_for_selector(".stv .tsec", timeout=8000)
        assert "열린 항목이 없습니다" in pg.inner_text(".stlist") and "해결함" in pg.inner_text(".stlist")
        print("필요 목록: 보태기와 해결")

        # 7) 정기 작업: 지금 실행하면 실행 기록에 남는다
        tab("jobs")
        job = pg.locator(".stjob", has_text="공표 확인")
        assert "매주 월요일 07:00" in job.inner_text() and "아직 실행하지 않음" in job.inner_text()
        job.locator("[data-jrun]").click()
        wait_toast("작업을 시작했습니다")
        pg.wait_for_function("() => (document.querySelector('.stjob .stmeta')||{}).textContent.includes('성공')", timeout=15000)
        pg.locator(".stjob [data-rtog]").last.click()
        pg.wait_for_selector(".strun", timeout=8000)
        pg.locator(".strun summary").first.click()
        assert "새 공표 없음" in pg.inner_text(".strun") and "가람" in pg.inner_text(".strun summary")
        pg.screenshot(path="/tmp/ui_standing_jobs.png")
        print("정기 작업: 지금 실행과 실행 기록")

        # 8) 리드(관리자)로: 과제 설정에서 관할 바꾸기, 호 고정, 새 호, 고정본 보기
        connect(k_admin)
        wait_toast("관리자 이름으로 연결했습니다")
        tab("home")
        pg.click("[data-set]")
        pg.wait_for_selector(".starea")
        row = pg.locator(".starea").filter(has=pg.locator("input[value='돌봄']"))
        row.locator("[data-aown][value='가람']").check()
        pg.locator(".dlg [data-ok]").click()
        wait_toast("과제 설정을 저장했습니다")
        assert R.load_project("demo")["areas"]["돌봄"] == ["가람", "나래"]
        pg.click("[data-iss=freeze]")
        assert "승인 대기" in pg.inner_text(".dlg")   # 표를 바꾸는 제안이 대기 중이라는 안내
        pg.locator(".dlg [data-ok]").click()
        wait_toast("호를 고정했습니다")
        pg.wait_for_selector("[data-iss=new]", timeout=8000)   # 열린 호가 없어 새 호 열기
        pg.click("[data-iss=new]")
        pg.fill("#siId", "2027-2")
        pg.fill("#siName", "2027년 2호(가을호)")
        pg.fill("#siDead", "2027-09-25")
        pg.locator(".dlg [data-ok]").click()
        wait_toast("새 호를 열었습니다")
        pg.wait_for_function("() => document.querySelector('.stissbig') && document.querySelector('.stissbig').textContent.includes('가을호')")
        tab("log")
        pg.locator("[data-snap]").click()
        pg.wait_for_selector("#stSnap", timeout=8000)
        assert pg.eval_on_selector("#stSnap", "e => e.value") == "2027-1" and pg.locator("#stTAdd").count() == 0
        pg.wait_for_selector(".stgrid tbody tr", timeout=8000)
        print("리드: 관할 바꾸기, 호 고정과 새 호, 고정본 보기")

        # 9) 리드는 모든 제안을 결정한다: 메모 없이 거절하면 확인을 묻는다
        tab("props")
        pg.click("[data-fs=pending]")
        pg.wait_for_function("() => document.querySelectorAll('.stv .stcard [data-dec=reject]').length === 2", timeout=8000)
        pg.once("dialog", lambda dlg: dlg.accept())
        pg.locator(".stcard", has_text="지표 B 정의 바꾸기").locator("[data-dec=reject]").click()
        wait_toast("거절했습니다")
        print("리드: 모든 제안 결정, 메모 없는 거절은 확인 뒤")

        # 10) 영어 화면: 보던 상시 과제로 돌아오고 문구가 영어
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector(".stv .tabs", timeout=10000)
        tab("home")
        txt = pg.inner_text("#main")
        for w in ("Overview", "Proposals", "Managed tables", "Backlog", "Scheduled jobs", "Decision log", "Current issue", "Recent activity", "Raise a proposal"):
            assert w in txt, (w, txt[:500])
        assert "Standing projects" in pg.inner_text("aside")
        pg.screenshot(path="/tmp/ui_standing_en.png")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector(".stv .tabs", timeout=10000)
        assert not errors, errors
        print("영어 화면")

        # 11) 연결 끊기: 왼쪽 구역이 사라진다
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
