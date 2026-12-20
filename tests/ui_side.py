"""왼쪽 사이드바 시험: 새로 만들기, 검색, 과제, 최근 대화.
- 맨 위에 '새로 만들기'(새 대화, 새 과제)와 '검색' 줄이 아이콘과 함께 있다.
- '새로 만들기 → 새 대화'는 과제 목록에 없는 대화 공간에서 대화를 연다. '최근 대화'에는 이 일반 대화만 최근 것부터 이름만 보이고,
  과제의 대화는 과제 아래에만 있다. 닫은 일반 대화를 누르면 이전 대화를 이어서 연다.
- 검색(Ctrl+K)은 모든 과제의 대화 제목, 질문, 답에서 찾고, 찾은 낱말을 굵게 보이며, Enter나 누르면 그 대화를 연다.
- 일반 대화는 탭 줄 없는 화면에서 시작 화면(입력 칸과 모델)으로 열고(Ctrl+N), '과제로 옮기기'로 대화와 만든 파일을 과제로 옮긴다.
- 과제와 최근 대화 구역은 머리를 눌러 접고 편다.
화면 사진을 남긴다(인자로 폴더를 주면 그곳에)."""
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
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/saia-side")
OUT.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="saia-side-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18818, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]},
               "slow": {"name": "느린 에이전트", "cmd": [sys.executable, fake, "--slowinit"]},
               "many": {"name": "설정 많은 에이전트", "external": True, "cmd": [sys.executable, fake, "--config", "--manyopts"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18818"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_NO_UPDATE="1", SAIA_NO_PROBE="1"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    pa = call("/api/project/create", {"name": "인구 과제", "grade": "공개", "purpose": "", "location": ""})
    pb = call("/api/project/create", {"name": "예산 과제", "grade": "공개", "purpose": "", "location": ""})
    # 0.4.4~0.4.5에서 과제 규칙으로 만든 일반 대화 폴더(업데이트 뒤 일반 대화 규칙으로 고쳐 까는지 본다)
    old = call("/api/project/create", {"name": "대화", "grade": "공개", "location": "",
                                       "purpose": "왼쪽 '새로 만들기'에서 연 일반 대화가 쓰는 폴더다. 에이전트가 만든 파일은 이 폴더의 결과 폴더에 둔다."})
    pj = app / "projects.json"
    items = json.loads(pj.read_text(encoding="utf-8"))
    for x in items:
        if x["id"] == old["id"]:
            x["kind"] = "chats"
    pj.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    assert (Path(old["path"]) / "purpose.md").is_file() and "과제 공간" in (Path(old["path"]) / "CLAUDE.md").read_text(encoding="utf-8")
    ca = call("/api/chat/open", {"project": pa["id"], "agent": "claude"})
    cb = call("/api/chat/open", {"project": pb["id"], "agent": "claude"})
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        pg.add_init_script("if(!localStorage.getItem('saia-lang'))localStorage.setItem('saia-lang','ko')")
        pg.goto(base + "/")
        pg.wait_for_function("()=>typeof S!=='undefined'&&Object.keys(S.chats).length>=2", timeout=10000)
        for c in (ca, cb):
            pg.wait_for_function("cid=>S.chats[cid].status==='idle'", arg=c["id"], timeout=15000)

        # 0) 앱을 켜면 새 대화 화면에서 시작한다
        pg.wait_for_selector("#gq", timeout=8000)
        assert pg.evaluate("()=>curProject().kind") == "chats" and pg.locator("#main .tabs").count() == 0
        print("앱을 켜면 새 대화 시작 화면")

        # 1) 맨 위 줄과 구역 머리, 버전 번호가 붙은 번역 사전(업데이트 뒤 옛 사본을 쓰지 않게)
        assert pg.locator("#btnCreate svg").count() == 1 and pg.locator("#btnSearch svg").count() == 1
        heads = pg.locator("aside .ssec:not([hidden])").all_inner_texts()   # 상시 과제 구역은 연결 전에는 숨는다
        assert heads[0].startswith("과제") and "최근 대화" in heads[1] and pg.locator("#btnNew").count() == 0, heads
        assert pg.evaluate("()=>!!document.querySelector('script[src^=\"/i18n-en.js?v=\"]')")
        assert "아직 대화가 없습니다" in pg.locator("#rlist").inner_text()
        print("맨 위에 새로 만들기·검색, 아래에 과제·최근 대화 구역(아이콘 있음, 과제 옆 ＋ 없음)")

        # 2) 과제의 대화는 최근 대화에 넣지 않는다
        def ask(cid, text):
            n = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='turn_end').length", cid)
            pg.evaluate("([cid,t])=>api('/api/chat/prompt',{id:cid,text:t})", [cid, text])
            pg.wait_for_function("([cid,n])=>S.chats[cid].events.filter(e=>e.kind==='turn_end').length>n&&S.chats[cid].status==='idle'", arg=[cid, n], timeout=20000)
        ask(ca["id"], "화면 보여 줘")
        ask(cb["id"], "파일 알려줘")
        pg.wait_for_timeout(2000)
        assert pg.locator("#rlist .rci").count() == 0, pg.locator("#rlist").inner_text()
        print("과제의 대화는 과제 아래에만 있고 최근 대화에는 없음")

        # 3) 새로 만들기 → 새 대화: 과제 목록에 없는 대화 공간의 시작 화면(입력 칸과 모델만)에서 첫 글을 보내면 바로 시작한다
        def settle(cid, n):   # 차례가 끝날 때까지 기다리며, 시험용 에이전트가 파일 쓰기 허락을 물으면 허락한다
            pg.wait_for_function("""([cid,n])=>{const c=S.chats[cid];if(!c)return false;const done=new Set(c.events.filter(e=>e.kind==='permission_answer').map(e=>e.pid));
                c.events.filter(e=>e.kind==='permission'&&!done.has(e.pid)).forEach(e=>api('/api/chat/permission',{id:cid,pid:e.pid,option:'a1'}).catch(()=>{}));
                return c.events.filter(e=>e.kind==='turn_end').length>n&&c.status==='idle'}""", arg=[cid, n], timeout=30000)

        def start(text, agent=None):   # 시작 화면에서 첫 글을 보내고, 새 대화의 id를 돌려준다
            pg.wait_for_selector("#gq", timeout=8000)
            assert pg.locator("#main .tabs").count() == 0 and pg.locator("#gagent").count() == 1
            if agent:
                pg.select_option("#gagent", agent)
            pg.fill("#gq", text)
            pg.keyboard.press("Enter")
            pg.wait_for_function("()=>{const p=curProject();const t=p&&S.tab[p.id];return t&&t!=='home'&&S.chats[t]}", timeout=10000)
            cid = pg.evaluate("()=>S.tab[curProject().id]")
            settle(cid, 0)
            return cid

        pg.locator("#btnCreate").click()
        items = pg.locator("#optMenu .oi").all_inner_texts()
        assert items[0].startswith("새 대화") and "Ctrl+N" in items[0] and items[1] == "새 과제", items
        pg.locator("#optMenu [data-i='0']").click()
        pg.wait_for_function("()=>{const p=curProject();return p&&p.kind==='chats'&&S.tab[p.id]==='home'}", timeout=8000)
        home = pg.evaluate("()=>curProject()")
        assert home["name"] == "대화" and home["name"] not in pg.locator("#plist").inner_text(), home
        rules = (Path(home["path"]) / "CLAUDE.md").read_text(encoding="utf-8")
        assert home["path"] == old["path"] and "일반 대화" in rules and "purpose.md" not in rules and "과제 공간" not in rules, rules[:200]
        assert not (Path(home["path"]) / "purpose.md").exists() and not (Path(home["path"]) / "worklog.md").exists()
        assert "purpose.md" not in (Path(home["path"]) / "AGENTS.md").read_text(encoding="utf-8")
        pg.screenshot(path=str(OUT / "side_start.png"))
        pg.locator("#gq").press("Enter")   # 빈 글은 보내지 않는다
        cg = start("파일 알려줘", agent="slow")   # 켜는 데 4초 걸리는 에이전트: 첫 글은 켜지기 전에 먼저 보인다
        order = pg.evaluate("cid=>S.chats[cid].events.filter(e=>['user','ready'].includes(e.kind)).map(e=>e.kind)", cg)
        assert order[:2] == ["user", "ready"], order
        assert pg.locator(".pbar.gen .title").inner_text() == "파일 알려줘" and pg.locator("#btnMove").count() == 1 and pg.locator("#main .tabs").count() == 0
        pg.locator("#gArt").click()   # 일반 대화에서도 오른쪽 작업 현황을 연다
        pg.wait_for_selector("#art .board", timeout=5000)
        assert "대화 폴더 파일" in pg.locator("#art .ahead").inner_text()
        pg.locator("#gArt").click()
        pg.wait_for_function("()=>document.querySelectorAll('#rlist .rci').length===1", timeout=8000)
        pg.screenshot(path=str(OUT / "side_general.png"))
        pg.keyboard.press("Control+n")   # 단축키로 새 대화
        pg.wait_for_function("pid=>S.cur===pid&&S.tab[pid]==='home'", arg=home["id"], timeout=8000)
        cg2 = start("그림 그려 줘")
        pg.wait_for_function("()=>document.querySelectorAll('#rlist .rci').length===2", timeout=8000)
        assert len([p for p in pg.evaluate("()=>S.projects") if p.get("kind") == "chats"]) == 1
        print("새 대화(메뉴와 Ctrl+N): 첫 글이 에이전트가 켜지기 전에 먼저 보임, 작업 현황 열림, 최근 대화에 쌓임, 대화 공간은 하나, 규칙은 일반 대화용(과제 목적·작업기록 없음)")

        # 4) 닫은 일반 대화도 최근 대화에 남고, 누르면 이전 대화를 이어서 연다
        pg.evaluate("cid=>closeChat(cid)", cg)
        pg.wait_for_function("cid=>S.chats[cid].status==='closed'", arg=cg, timeout=10000)
        pg.wait_for_timeout(2500)   # 최근 대화는 조금 뒤에 새로 받는다
        pg.locator("#btnCreate").click()
        pg.locator("#optMenu [data-i='1']").click()   # 새 과제 창이 열리는지만 보고 닫는다
        assert pg.locator(".dlg h4").first.inner_text() == "새 과제"
        pg.locator(".dlg [data-cancel]").first.click()
        pg.evaluate("pid=>{S.cur=pid;render()}", pa["id"])
        pg.locator("#rlist .rci", has_text="파일 알려줘").click()
        pg.wait_for_function("pid=>{const t=S.tab[pid];return S.cur===pid&&t&&S.chats[t]&&S.chats[t].status!=='closed'&&S.chats[t].events.some(e=>e.kind==='user')}", arg=home["id"], timeout=20000)
        print("닫은 일반 대화를 최근 대화에서 누르면 이어서 엶, 새 과제 창도 열림")

        # 4b) 과제로 옮기기: 대화 기록과 그 대화에서 만든 파일이 과제로 가고, 과제 아래에서 이어서 열린다
        pg.locator("#rlist .rci", has_text="그림 그려 줘").click()
        pg.wait_for_function("cid=>S.tab[S.cur]===cid", arg=cg2, timeout=10000)
        made = sorted(x.name for x in (Path(home["path"]) / "results").glob("*"))
        assert "chart.html" in made, made
        pg.locator("#btnMove").click()
        pg.locator(".dlg input[name=mvp][value='%s']" % pa["id"]).check()
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_function("([pid,cid])=>S.cur===pid&&S.tab[pid]===cid&&S.chats[cid]&&S.chats[cid].status!=='closed'", arg=[pa["id"], cg2], timeout=20000)
        assert (Path(pa["path"]) / "results" / "chart.html").is_file() and not (Path(home["path"]) / "results" / "chart.html").exists()
        assert "그림 그려 줘" in pg.locator("#plist").inner_text()
        pg.wait_for_function("()=>document.querySelectorAll('#rlist .rci').length===1", timeout=8000)
        ask(cg2, "파일 알려줘")   # 옮긴 대화에서 이어서 묻는다
        print("과제로 옮기기: 기록과 만든 파일(chart.html)이 인구 과제로 가고, 과제 아래에서 이어서 물을 수 있음")

        # 5) 검색은 과제의 대화와 일반 대화를 모두 찾는다
        pg.keyboard.press("Control+k")
        pg.wait_for_selector("#sq", timeout=3000)
        pg.fill("#sq", "만들어 둔")
        pg.wait_for_function("()=>document.querySelectorAll('#sres .r').length===3", timeout=8000)
        where = pg.locator("#sres .r .wh").all_inner_texts()
        assert any("예산 과제" in w for w in where) and any("대화" in w for w in where) and pg.locator("#sres mark").count() >= 2, where
        pg.screenshot(path=str(OUT / "side_search.png"))
        pg.keyboard.press("Escape")
        pg.locator("#btnSearch").click()
        pg.fill("#sq", "시험용 숫자")   # 두 낱말이 모두 들어 있는 대화
        pg.wait_for_selector("#sres .r", timeout=8000)
        assert pg.locator("#sres .r").count() == 1 and "화면 보여 줘" in pg.locator("#sres .r").inner_text()
        pg.keyboard.press("Enter")
        pg.wait_for_function("pid=>S.cur===pid", arg=pa["id"], timeout=10000)
        print("검색: 과제의 대화와 일반 대화를 함께 찾고, Enter로 그 대화를 엶")

        # 5b) 최근 대화의 ✕: 대화를 지우고(지운 대화로 옮김), '지운 대화'에서 되살린다
        n0 = pg.locator("#rlist .rci").count()
        pg.locator("#rlist .rci").first.hover()
        pg.locator("#rlist .rci").first.locator("[data-rdel]").click()
        assert pg.locator(".dlg h4").first.inner_text() == "대화 지우기"
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_function("n=>document.querySelectorAll('#rlist .rci').length===n-1", arg=n0, timeout=8000)
        pg.wait_for_selector("#rlist [data-rtrash]", timeout=8000)
        assert "지운 대화 1개" in pg.locator("#rlist [data-rtrash]").inner_text()
        pg.locator("#rlist [data-rtrash]").click()
        pg.locator(".dlg [data-restore]").first.click()
        pg.wait_for_function("n=>document.querySelectorAll('#rlist .rci').length===n", arg=n0, timeout=8000)
        pg.keyboard.press("Escape")
        print("최근 대화의 ✕로 지우고, '지운 대화'에서 되살림")

        # 5c) 머리에는 경로 대신 폴더 아이콘(올려 두면 경로), 알릴 것 없는 '연결됨'은 보이지 않음
        pg.locator("#rlist .rci").first.click()
        pg.wait_for_selector(".pbar.gen #ppath svg", timeout=8000)
        assert "대화 폴더 열기" in pg.locator("#ppath").get_attribute("title") and pg.locator(".pbar .path").count() == 0
        pg.wait_for_selector("#col .u", timeout=10000)
        assert "연결됨" not in pg.locator("#col").inner_text()
        print("머리에 폴더 아이콘, '연결됨' 없음")
        # 입력 칸: 한 줄이면 스크롤 막대가 없고, 최대 높이를 넘을 때만 생긴다
        ta = pg.locator(".composer textarea")
        ta.fill("한 줄")
        ta.dispatch_event("input")
        one = pg.evaluate("()=>{const t=document.querySelector('.composer textarea');return [getComputedStyle(t).overflowY,t.scrollHeight<=t.clientHeight]}")
        ta.fill("\n".join(["줄"] * 15))
        ta.dispatch_event("input")
        many = pg.evaluate("()=>{const t=document.querySelector('.composer textarea');return [getComputedStyle(t).overflowY,t.offsetHeight]}")
        assert one == ["hidden", True] and many[0] == "auto" and many[1] <= 200, (one, many)
        ta.fill("")
        ta.dispatch_event("input")
        print("입력 칸 스크롤 막대: 한 줄", one, "/ 15줄", many)

        # 5d) 시작 화면: 로고와 인사, ＋로 파일 붙이기, 아래 폴더 단추로 과제를 골라 그 과제의 대화로 시작한다
        pg.keyboard.press("Control+n")
        pg.wait_for_selector("#gq", timeout=8000)
        assert pg.locator(".ghello img.logo").count() == 2 and pg.locator("#gtarget").inner_text().strip().startswith("과제 없이")
        up = work / "붙일자료.txt"
        up.write_text("가구 수 메모", encoding="utf-8")
        pg.set_input_files("#gfile", str(up))
        pg.wait_for_selector("#gatts .att", timeout=5000)
        pg.locator("#gtarget").click()
        menu = pg.locator("#optMenu .oi").all_inner_texts()
        assert any("예산 과제" in x for x in menu) and any("이미 있는 폴더 쓰기" in x for x in menu), menu
        pg.locator("#optMenu .oi", has_text="예산 과제").click()
        assert "예산 과제" in pg.locator("#gtarget").inner_text() and "과제의 대화로 시작합니다" in pg.locator(".ghint").inner_text()
        assert pg.locator("#gatts .att").count() == 1   # 시작할 곳을 바꾸어도 붙인 파일은 남는다
        pg.screenshot(path=str(OUT / "side_start_project.png"))
        pg.evaluate("()=>{document.documentElement.dataset.theme='dark'}")
        pg.wait_for_timeout(200)
        pg.screenshot(path=str(OUT / "side_start_dark.png"))
        pg.evaluate("()=>{document.documentElement.dataset.theme='light'}")
        pg.fill("#gq", "붙인 자료 봐 줘")
        pg.keyboard.press("Enter")
        # 과제에 앞서 열어 둔 대화 탭이 있을 수 있으므로, 방금 보낸 글이 들어 있는 대화가 열릴 때까지 기다린다
        pg.wait_for_function("id=>{const c=S.chats[S.tab[id]];return S.cur===id&&c&&c.events.some(e=>e.kind==='user'&&e.text==='붙인 자료 봐 줘')}", arg=pb["id"], timeout=10000)
        cp = pg.evaluate("id=>S.tab[id]", pb["id"])
        settle(cp, 0)
        fl = pg.evaluate("cid=>(S.chats[cid].events.find(e=>e.kind==='user').meta||{}).files", cp)
        assert fl and (Path(pb["path"]) / fl[0]).read_text(encoding="utf-8") == "가구 수 메모", pg.evaluate("cid=>S.chats[cid].events.map(e=>[e.kind,e.text&&e.text.slice(0,30),e.meta])", cp)
        assert pg.locator("#main .tabs").count() == 1 and "예산 과제" in pg.locator(".pbar .title, .pbar b").first.inner_text()
        print("시작 화면에서 파일을 붙이고 예산 과제를 골라 시작: 과제 대화로 열리고 파일은 과제 폴더에", fl)
        # 5e) 시작 화면의 설정 단추: 에이전트를 고르면 대화 안에서처럼 모델·추론 수준·울트라코드·모드를 고른다
        pg.keyboard.press("Control+n")
        pg.wait_for_selector("#gq", timeout=8000)
        pg.select_option("#gagent", "many")
        assert pg.locator(".gnoopt").count() == 1   # 설정 목록을 아직 모르면 기본 설정으로 켠다
        cm = start("설정 목록 받아 줘", agent="many")
        pg.keyboard.press("Control+n")
        pg.wait_for_selector("#gopt", timeout=8000)
        assert pg.input_value("#gagent") == "many"
        pg.locator("#gopt").click()
        heads = pg.locator("#optMenu .oh").all_inner_texts()
        assert heads == ["모델", "추론 수준", "울트라코드 ⓘ", "모드"], heads
        pg.screenshot(path=str(OUT / "side_start_opts.png"))
        for cfg, val in (("ultracode", "off"), ("effort", "high"), ("mode", "plan")):
            if not pg.locator("#optMenu").count():
                pg.locator("#gopt").click()
            pg.locator(f"#optMenu [data-cfg='{cfg}'][data-val='{val}']").click()
        head = pg.locator("#gopt").inner_text()
        assert "High" in head and "Plan" in head and "울트라코드" not in head, head
        cm2 = start("고른 설정으로 시작", agent=None)
        got = pg.evaluate("cid=>{const ev=[...S.chats[cid].events].reverse().find(e=>e.kind==='options');return Object.fromEntries(ev.options.map(o=>[o.id,o.value]))}", cm2)
        assert got["effort"] == "high" and got["ultracode"] == "off" and got["mode"] == "plan", got
        assert "울트라코드" not in pg.locator("#optBtn").inner_text() and "High" in pg.locator("#optBtn").inner_text()
        print("시작 화면 설정 단추: 모델·추론 수준·울트라코드·모드를 고르면 새 대화가 그 값으로 켜짐", got)

        pg.locator("#rlist .rci").first.click()   # 다음 시험을 위해 일반 대화로 돌아간다
        pg.wait_for_selector("#gTitle", timeout=8000)

        # 6) 구역 접기
        nr = pg.locator("#rlist .rci").count()
        pg.locator("aside .ssec[data-sec=recent]").click()
        assert pg.locator("#rlist .rci").count() == 0
        pg.locator("aside .ssec[data-sec=recent]").click()
        assert pg.locator("#rlist .rci").count() == nr >= 1
        print("최근 대화 구역을 접고 폄")

        # 7) 영어 화면: 한/EN을 바꾸어도 보던 대화와 입력 중인 글이 그대로 남는다
        title0 = pg.inner_text("#gTitle")
        pg.locator(".composer textarea").fill("쓰던 글")
        pg.evaluate("()=>I18N.set('en')")
        pg.wait_for_timeout(1500)
        assert pg.inner_text("#gTitle") == title0 and pg.input_value(".composer textarea") == "쓰던 글", (pg.inner_text("#gTitle"), title0)
        pg.locator(".composer textarea").fill("")
        print("한/EN을 바꾸어도 보던 대화와 쓰던 글이 남음:", title0)
        side = pg.inner_text("aside")
        assert all(w in side for w in ("New", "Search", "Projects", "Recent chats")) and "새로 만들기" not in side, side[:200]
        pg.screenshot(path=str(OUT / "side_en.png"))
        pg.evaluate("()=>I18N.set('ko')")
        pg.wait_for_timeout(1500)
        print("영어로 바꾸면 사이드바 글도 바뀜")

        pg.screenshot(path=str(OUT / "side_light.png"))
        pg.evaluate("()=>{document.documentElement.dataset.theme='dark'}")
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(OUT / "side_dark.png"))
        pg.evaluate("()=>{document.documentElement.dataset.theme='light'}")

        # 8) 지운 대화를 완전히 지우기: 확인 창을 거쳐 기록을 지우고, '지운 대화'에서도 사라진다
        pg.locator("#rlist .rci").first.hover()
        pg.locator("#rlist .rci").first.locator("[data-rdel]").click()
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_selector("#rlist [data-rtrash]", timeout=8000)
        pg.locator("#rlist [data-rtrash]").click()
        pg.locator(".dlg [data-purge]").first.click()
        assert pg.locator(".dim:last-child .dlg h4").inner_text() == "완전히 지우기"
        pg.screenshot(path=str(OUT / "side_purge.png"))
        pg.locator(".dim:last-child [data-ok]").click()
        pg.wait_for_function("()=>!document.querySelector('#rlist [data-rtrash]')", timeout=8000)
        home = next(x for x in call("/api/state")["projects"] if x.get("kind") == "chats")
        assert call("/api/project/trash?id=" + home["id"]) == [] and pg.locator(".dim").count() == 0
        print("지운 대화를 완전히 지움(확인 창, 기록 삭제, 지운 대화 목록에서도 사라짐)")

        # 8b) 여러 개를 골라 한꺼번에 되살리기와 완전히 지우기: 줄을 누르면 고르고, Shift로 범위를 고르며, 모두 선택도 된다
        def drop_two():
            n0 = pg.locator("#rlist .rci").count()
            assert n0 >= 2, n0
            for k in range(2):
                pg.locator("#rlist .rci").first.hover()
                pg.locator("#rlist .rci").first.locator("[data-rdel]").click()
                pg.locator(".dlg [data-ok]").click()
                pg.wait_for_function("n=>document.querySelectorAll('#rlist .rci').length===n", arg=n0 - k - 1, timeout=8000)
            pg.wait_for_function("()=>(document.querySelector('#rlist [data-rtrash]')||{}).textContent==='지운 대화 2개'", timeout=8000)
            pg.locator("#rlist [data-rtrash]").click()
            pg.wait_for_selector(".dlg .tbar", timeout=5000)
            return n0
        n0 = drop_two()
        rows, cnt = pg.locator(".dlg .mrow[data-tfile]"), pg.locator(".dlg [data-tcnt]")
        assert rows.count() == 2 and pg.locator(".dlg [data-brestore]").is_disabled() and pg.locator(".dlg [data-bpurge]").is_disabled()
        rows.nth(0).locator(".sub").click()
        assert cnt.inner_text() == "1개 선택" and not pg.locator(".dlg [data-brestore]").is_disabled()
        pg.locator(".dlg [data-tall]").check()
        assert cnt.inner_text() == "2개 선택"
        pg.locator(".dlg [data-tall]").uncheck()
        assert cnt.inner_text() == "" and pg.locator(".dlg [data-bpurge]").is_disabled()
        rows.nth(0).locator(".sub").click()
        rows.nth(1).locator(".sub").click(modifiers=["Shift"])
        assert cnt.inner_text() == "2개 선택" and pg.locator(".dlg [data-tall]").is_checked()
        pg.screenshot(path=str(OUT / "side_trash_pick.png"))
        pg.locator(".dlg [data-brestore]").click()
        pg.wait_for_function("n=>document.querySelectorAll('#rlist .rci').length===n&&!document.querySelector('#rlist [data-rtrash]')&&!document.querySelector('.dim')", arg=n0, timeout=8000)
        print("여러 개를 골라 되살림(줄 누르기, Shift 범위, 모두 선택)")
        n0 = drop_two()
        pg.locator(".dlg [data-tall]").check()
        pg.locator(".dlg [data-bpurge]").click()
        assert "선택한 대화 2개의 기록을 완전히 지웁니다" in pg.locator(".dim:last-child .dlg").inner_text()
        pg.locator(".dim:last-child [data-ok]").click()
        pg.wait_for_function("()=>!document.querySelector('#rlist [data-rtrash]')&&!document.querySelector('.dim')", timeout=8000)
        assert call("/api/project/trash?id=" + home["id"]) == [] and pg.locator("#rlist .rci").count() == n0 - 2
        print("여러 개를 골라 완전히 지움(확인 창 한 번)")
        b.close()
    print("사이드바 시험 통과")
finally:
    srv.terminate()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
