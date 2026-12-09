"""역할 화면 시험: 새 대화 화면의 역할 고르기, 메인이 맡긴 작업자 대화가 왼쪽 목록과 작업 현황에 보이는지 화면 사진으로 남긴다."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/saia-roles")
OUT.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="saia-uirole-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "보관"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18800, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": dict(local={"cmd": [sys.executable, fake, "--config"]}, claude={"cmd": [sys.executable, fake, "--config"]},
                   codex={"cmd": [sys.executable, fake, "--config"]})}), encoding="utf-8")
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.2)


ANSWER = """Object.values(S.chats).forEach(c=>{const done=new Set(c.events.filter(e=>e.kind==="permission_answer").map(e=>e.pid));
  c.events.filter(e=>e.kind==="permission"&&!done.has(e.pid)&&!(c._asked||(c._asked={}))[e.pid]).forEach(e=>{c._asked[e.pid]=1;api("/api/chat/permission",{id:c.id,pid:e.pid,option:"a1"}).catch(()=>{})})})"""


def answer_perms(pg):
    for _ in range(10):   # 시험용 에이전트의 파일 쓰기 허락은 사람이 허락한다고 친다(작업자 대화 것도)
        pg.evaluate(ANSWER)
        pg.wait_for_timeout(150)


try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1360, "height": 820})
        pg.add_init_script("localStorage.setItem('saia-lang','ko');" + ("localStorage.setItem('saia-lang-audit','1');" if os.environ.get("SAIA_I18N_AUDIT") else ""))   # 화면은 한국어로 시험한다
        pg.goto("http://127.0.0.1:18800/")
        pg.wait_for_timeout(1000)
        pg.evaluate("dlgNew()")
        pg.fill("#nname", "역할 나누기 시험")
        pg.click("[data-ok]")
        pg.wait_for_timeout(800)
        skill = work / "demo-skill"   # Claude에만 설치한 도구가 있으면 다른 역할 줄에 ⚠가 뜬다
        skill.mkdir()
        (skill / "SKILL.md").write_text("---\nname: demo-skill\ndescription: 시험용 스킬\n---\n본문\n", encoding="utf-8")
        ref = work / "참고자료"   # 참고 폴더
        ref.mkdir()
        (ref / "원자료.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        pg.evaluate("p=>api('/api/tools/add',{path:p,agents:['claude']}).then(loadTools)", str(skill))
        pg.wait_for_timeout(800)
        warns = pg.locator(".nteam .warn")
        assert warns.count() == 2 and "demo-skill" in warns.first.get_attribute("title"), warns.count()
        assert pg.input_value("select[data-nrole=main]") == "claude" and pg.input_value("select[data-nrole=review]") == "codex"
        assert pg.locator("select[data-nopt]").count() == 0   # 아직 열어 본 모델이 없으면 설정 칸 대신 '-'
        pg.evaluate("p=>{S.setup[S.cur].refs.push(p);renderHome(curProject())}", str(ref))   # 폴더 고르기 창 대신 바로 넣는다
        pg.fill("#ncTitle", "시도별 1인가구 발표자료")
        pg.screenshot(path=str(OUT / "1_newchat.png"))
        pg.click("#ncOpen")
        pg.wait_for_selector("#view textarea", timeout=8000)
        pg.wait_for_timeout(1500)
        assert pg.locator(".tab[data-main] .tn").first.inner_text() == "시도별 1인가구 발표자료"
        # 사람이 메인에게 묻고, 메인이 내부 작업과 검토를 맡긴다
        for i, q in enumerate(("내부 작업 역할 맡겨", "검토 역할 맡겨")):
            pg.wait_for_function("!document.querySelector('#send').disabled", timeout=15000)
            pg.fill("#view textarea", q)
            pg.keyboard.press("Enter")
            t0 = time.time()
            while time.time() - t0 < 30:
                answer_perms(pg)
                if pg.locator("#col .end").count() >= i + 1:
                    break
            pg.wait_for_timeout(600)
        # 맡긴 대화는 왼쪽 목록에 개수만, 탭에는 보이지 않는다
        assert pg.locator(".citem.kid").count() == 0 and pg.inner_text(".citem .kc") == "+2"
        assert pg.locator(".tab.sub").count() == 0, pg.locator(".tab.sub").count()
        assert "시도별 1인가구 발표자료" in pg.inner_text(".citem.live")
        pg.screenshot(path=str(OUT / "2_main_after.png"))
        pg.click(".citem .kc")
        pg.wait_for_timeout(300)
        kids = pg.locator(".citem.kid")
        assert kids.count() == 2, kids.count()
        print("왼쪽 목록 작업자(펼침):", [kids.nth(i).inner_text().replace("\n", " ") for i in range(kids.count())])
        # 작업 현황
        pg.click(".tab[data-arttoggle]")
        pg.wait_for_timeout(700)
        pg.screenshot(path=str(OUT / "3_board.png"))
        assert pg.locator("#art .bkid").count() == 2
        print("출력 칸:", pg.locator("#art .bsec").nth(2).inner_text().replace("\n", " ")[:120])
        pg.click(".tab[data-arttoggle]")
        # 맡김 줄에서 작업자 대화 열기: 그 탭만 나타나고, 작업 과정은 한 줄로 접혀 있다
        pg.locator("#col .sys a[data-go]").first.click()
        pg.wait_for_timeout(600)
        assert "내부 작업" in pg.locator(".tab.on[data-tab]").inner_text() and pg.locator(".tab.sub").count() == 1
        proc = pg.locator("#col .proc")
        assert proc.count() >= 1 and "작업 과정" in proc.first.inner_text(), proc.count()
        hidden_tools = pg.locator("#col .tool").count()
        print("작업 과정:", proc.first.inner_text(), "| 보이는 도구 줄:", hidden_tools)
        pg.screenshot(path=str(OUT / "4_worker_folded.png"))
        proc.first.click()
        pg.wait_for_timeout(300)
        assert pg.locator("#col .tool").count() > hidden_tools
        pg.screenshot(path=str(OUT / "4b_worker_open.png"))
        # 작업자 탭 닫기는 숨기기만 한다
        pg.locator(".tab.on[data-tab] [data-hide]").click()
        pg.wait_for_timeout(300)
        assert pg.locator(".tab.sub").count() == 0
        # 가운데 탭의 +N: 누르면 맡긴 대화 탭이 모두 펴지고, 다시 누르면(−) 접힌다(왼쪽 목록의 +N과 같게)
        kc = pg.locator(".tab[data-main] .kc").first
        assert kc.inner_text() == "+2", kc.inner_text()
        kc.click()
        pg.wait_for_timeout(300)
        assert pg.locator(".tab.sub").count() == 2 and pg.locator(".tab[data-main] .kc").first.inner_text() == "−"
        pg.locator(".tab[data-main] .kc").first.click()
        pg.wait_for_timeout(300)
        assert pg.locator(".tab.sub").count() == 0 and pg.locator(".tab[data-main] .kc").first.inner_text() == "+2"
        print("가운데 탭의 +2를 누르면 맡긴 대화 탭 2개가 펴지고, −를 누르면 접힘")
        # 제목 바꾸기(탭 제목을 두 번 누름)
        pg.locator(".tab[data-main] .tn").first.dblclick()
        pg.fill("#rnTitle", "1인가구 발표자료 2쪽")
        pg.click("[data-ok]")
        pg.wait_for_timeout(500)
        assert pg.locator(".tab[data-main] .tn").first.inner_text() == "1인가구 발표자료 2쪽"
        assert "1인가구 발표자료 2쪽" in pg.inner_text(".citem.live")
        # 연결이 끊겼다 돌아와도 쓰던 글과 붙인 파일, 펼쳐 둔 작업 과정이 남는다
        pg.fill("#view textarea", "길게 쓰던 질문")
        pg.evaluate("(()=>{const c=S.chats[S.tab[S.cur]];c._atts=[{name:'원자료.csv',path:'results/원자료.csv'}];c._open={pc0:1};renderAtts(c)})()")
        pg.evaluate("resync()")
        pg.wait_for_timeout(1500)
        assert pg.input_value("#view textarea") == "길게 쓰던 질문"
        assert pg.evaluate("(()=>{const c=S.chats[S.tab[S.cur]];return [(c._atts||[]).length,!!(c._open||{}).pc0,c.events.length>0]})()") == [1, True, True]
        print("다시 연결: 쓰던 글과 붙인 파일 유지")
        # 붙일 수 있는 파일 수를 넘으면 알리고 넘는 것은 붙이지 않는다
        pg.evaluate("(()=>{const c=S.chats[S.tab[S.cur]];addFiles(c,Array.from({length:12},(_,i)=>new File(['a'],'f'+i+'.txt')))})()")
        pg.wait_for_selector(".toast:has-text('10개까지')", timeout=3000)
        print("파일 한도:", pg.locator(".toast:has-text('10개까지')").first.inner_text())
        pg.wait_for_timeout(1500)
        assert pg.evaluate("S.chats[S.tab[S.cur]]._atts.length") == 10
        pg.evaluate("(()=>{const c=S.chats[S.tab[S.cur]];c._atts=[];renderAtts(c)})()")
        pg.fill("#view textarea", "")
        # 표 미리보기: 따옴표 안의 쉼표와 줄바꿈
        assert pg.evaluate("""JSON.stringify(parseCsv('지역,값\\n"서울, 부산",7\\n"줄\\n바꿈",1\\n',100))""") == '[["지역","값"],["서울, 부산","7"],["줄\\n바꿈","1"]]'
        # 새 대화 창: 마지막 설정을 가져오고, 열어 본 모델은 모델·추론 수준·모드를 고를 수 있다
        pg.click(".tab[data-tab=home]")
        pg.wait_for_timeout(500)
        assert pg.locator("select[data-nopt^='main|']").count() == 3, pg.locator("select[data-nopt]").count()
        assert pg.locator(".nrefs .rf").count() == 1
        pg.select_option("select[data-nopt='review|effort']", "high")
        pg.screenshot(path=str(OUT / "5_newchat_again.png"))
        pg.click("#ncOpen")
        pg.wait_for_timeout(1500)
        ro = pg.evaluate("S.projects.find(p=>p.kind!=='chats').role_opts")
        assert ro["review"]["values"]["effort"] == "high", ro
        names = lambda: [t.strip() for t in pg.locator(".tab[data-main] .tn").all_inner_texts()]
        assert names() == ["1인가구 발표자료 2쪽", "Claude"], names()
        print("메인 탭:", names(), "| 역할 설정:", ro["review"])
        # 메인 탭을 끌어 순서 바꾸기, 새로 고쳐도 순서와 제목 유지
        pg.locator(".tab[data-main]").nth(1).drag_to(pg.locator(".tab[data-main]").nth(0), target_position={"x": 4, "y": 10})
        pg.wait_for_timeout(400)
        assert names()[0] == "Claude", names()
        pg.reload()
        pg.wait_for_function("()=>typeof S!=='undefined'&&S.booting===false", timeout=10000)   # 켜면 새 대화 화면에서 시작하므로 과제를 다시 고른다
        pg.evaluate("()=>{S.cur=S.projects.find(p=>p.kind!=='chats').id;render()}")
        pg.wait_for_timeout(800)
        assert names() == ["Claude", "1인가구 발표자료 2쪽"], names()
        print("끌어 옮긴 뒤(새로 고침 후):", names())
        pg.screenshot(path=str(OUT / "6_dragged.png"))
        pg.evaluate("document.documentElement.dataset.theme='dark'")
        pg.locator(".tab[data-main]").nth(1).click()
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / "7_dark.png"))
        if os.environ.get("SAIA_I18N_AUDIT"):   # 번역이 빠진 화면 글을 모은다
            Path(os.environ["SAIA_I18N_AUDIT"]).write_text(pg.evaluate("localStorage.getItem('saia-lang-miss')||'[]'"), encoding="utf-8")
        b.close()
    print("화면 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
