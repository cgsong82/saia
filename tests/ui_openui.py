"""답 안의 화면(openui-lang 블록) 시험.
- 에이전트가 블록을 조금씩 흘려보내는 동안 채팅이 같은 창(iframe) 하나로 이어 그린다(글이 들어올 때마다 창을 다시 만들지 않는다).
- 다 받으면 차트와 표가 그려지고, 저장 단추와 코드 복사 단추가 나온다.
- 화면의 단추(이어 할 일)를 누르면 그 글이 채팅의 다음 글로 간다.
- 결과 폴더에 저장하면 인터넷 없이 열리는 HTML 파일이 생기고 오른쪽 판에 열린다.
- 그리지 못한 블록은 까닭과 코드 보기, 고쳐 달라고 하기 단추를 보인다.
- 에이전트용 도구 chat_view_guide가 문법 안내를 돌려준다.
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
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/saia-openui")
OUT.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="saia-openui-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18814, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18814"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def idle(pg, cid):
    """채팅이 쉬는 상태가 될 때까지 기다린다. 시험용 에이전트가 파일 쓰기 허락을 물으면 허락한다."""
    for _ in range(150):
        st = pg.evaluate("""cid=>{const c=S.chats[cid],done=new Set(c.events.filter(e=>e.kind==='permission_answer').map(e=>e.pid));
            c.events.filter(e=>e.kind==='permission'&&!done.has(e.pid)).forEach(e=>api('/api/chat/permission',{id:cid,pid:e.pid,option:'a1'}).catch(()=>{}));
            return c.status}""", cid)
        if st == "idle":
            return
        pg.wait_for_timeout(200)
    raise AssertionError("채팅이 쉬는 상태가 되지 않음")


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_NO_UPDATE="1", SAIA_NO_PROBE="1"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    p = call("/api/project/create", {"name": "화면 시험", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    with sync_playwright() as pw:
        exe = "/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None
        b = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else pw.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        pg = ctx.new_page()
        pg.add_init_script("localStorage.setItem('saia-lang','ko')")
        pg.goto(base + "/")
        pg.wait_for_function("()=>typeof S!=='undefined'&&S.chats&&Object.keys(S.chats).length>0", timeout=10000)
        pg.evaluate("([pid,cid])=>{S.cur=pid;S.tab[pid]=cid;renderMain();renderSide()}", [p["id"], c["id"]])
        pg.wait_for_function("cid=>S.chats[cid].status==='idle'", arg=c["id"], timeout=15000)

        # 1) 흘려보내는 동안 창 하나로 이어 그린다
        pg.evaluate("""()=>{window._loads=0;new MutationObserver(ms=>ms.forEach(m=>m.addedNodes.forEach(n=>{
            if(n.nodeType===1)n.querySelectorAll&&n.querySelectorAll('iframe').forEach(()=>window._loads++)}))).observe(document.getElementById('col'),{childList:true,subtree:true})}""")
        pg.evaluate("cid=>api('/api/chat/prompt',{id:cid,text:'화면 보여 줘'})", c["id"])
        pg.wait_for_selector(".oui iframe", timeout=10000)
        frame = pg.frame_locator(".oui iframe").first
        pg.wait_for_selector(".oui.done", timeout=15000)
        frame.locator("table").wait_for(timeout=10000)
        rows = frame.locator("tr").count()
        svg = frame.locator("svg path").count()
        loads = pg.evaluate("()=>window._loads")
        assert rows == 4 and svg > 0, (rows, svg)
        assert loads == 1, f"흘려보내는 동안 화면 창을 {loads}번 만들었음"
        h = pg.evaluate("()=>document.querySelector('.oui iframe').getBoundingClientRect().height")
        assert h > 300, h
        assert pg.locator(".oui .ouibar.has-table").count() == 1 and pg.locator(".oui .ouibar .ib:visible").count() == 4
        ticks = frame.locator("svg text").evaluate_all("els=>els.map(e=>e.textContent)")
        assert not [t for t in ticks if t.endswith("K")], ticks   # 한국어 화면의 눈금은 천·만으로
        cells = frame.locator("td").all_inner_texts()
        assert "5,168" in cells and "2025" in cells, cells       # 네 자리 이상 숫자에 쉼표, 연도는 그대로
        align = frame.locator("td.saia-num").first.evaluate("e=>getComputedStyle(e).textAlign")
        assert align == "right", align
        assert "숫자는 시험용입니다" in pg.locator("#col").inner_text()
        pg.screenshot(path=str(OUT / "openui_chat.png"))
        print(f"흘려보내는 동안 창 하나로 그림(창 {loads}개), 표 {rows - 1}줄, 그림 높이 {int(h)}px, 저장·복사 단추 있음")

        # 2) 어두운 화면으로 바꾸면 그린 화면도 따라 바뀐다
        pg.evaluate("()=>{document.documentElement.dataset.theme='dark'}")
        pg.wait_for_timeout(400)
        theme = frame.locator("html").get_attribute("data-openui-theme")
        assert theme == "dark", theme
        pg.screenshot(path=str(OUT / "openui_chat_dark.png"))
        pg.evaluate("()=>{document.documentElement.dataset.theme=''}")
        print("어두운 화면으로 바꾸면 그린 화면도 어둡게 바뀜")

        # 3) 이어 할 일 단추를 누르면 채팅의 다음 글로 간다
        n_user = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='user').length", c["id"])
        frame.get_by_text("시도별로도 보여 줘").click()
        pg.wait_for_function("([cid,n])=>S.chats[cid].events.filter(e=>e.kind==='user').length>n", arg=[c["id"], n_user], timeout=10000)
        last = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='user').pop().text", c["id"])
        assert last == "시도별로도 보여 줘", last
        idle(pg, c["id"])
        print("화면의 단추를 누르면 그 글이 다음 질문으로 감:", last)

        # 4) 표 복사와 그림 복사(붙여 넣기용)
        pg.locator(".oui .ouibar [data-k=table]").first.click()
        pg.wait_for_timeout(600)
        clip = pg.evaluate("navigator.clipboard.readText()")
        assert clip.splitlines()[0] == "연도\t총인구" and "2025\t5,168" in clip, clip
        pg.locator(".oui .ouibar [data-k=image]").first.click()
        pg.wait_for_timeout(2500)
        kinds = pg.evaluate("navigator.clipboard.read().then(items=>items.flatMap(i=>i.types))")
        assert "image/png" in kinds, kinds
        print("표 복사(탭으로 나눈 글과 HTML), 그림 복사(PNG) 됨")

        # 5) 오른쪽 판에서 크게 보기
        pg.locator(".oui .ouibar [data-k=expand]").first.click()
        pg.frame_locator("#abody.view iframe").locator("table").wait_for(timeout=10000)
        assert "총인구 추이" in pg.locator("#art .ahead").inner_text()
        pg.screenshot(path=str(OUT / "openui_panel.png"))
        print("오른쪽 판에서 크게 보기 됨")

        # 6) 결과 폴더에 그림(PNG)과 HTML로 저장
        def save_as(kind):
            pg.locator(".oui .ouibar [data-k=save]").first.click()
            pg.locator(f"#optMenu [data-k={kind}]").click()
            pg.wait_for_timeout(2500 if kind == "png" else 800)
        save_as("png")
        pngs = sorted((Path(p["path"]) / "results").glob("*.png"))
        assert len(pngs) == 1 and pngs[0].read_bytes()[:4] == b"\x89PNG" and pngs[0].stat().st_size > 20000, pngs
        shutil.copy(pngs[0], OUT / "openui_saved.png")
        print("그림으로 저장:", pngs[0].name, f"({pngs[0].stat().st_size // 1024} KB)")
        save_as("html")
        saved = sorted((Path(p["path"]) / "results").glob("*.html"))
        assert len(saved) == 1 and "총인구_추이" in saved[0].name, saved
        page = saved[0].read_text(encoding="utf-8")
        assert "https://cdn" not in page and "src=\"http" not in page, "저장한 파일이 인터넷에서 무엇을 받으려 함"
        p2 = b.new_page()
        reqs = []
        p2.on("request", lambda r: reqs.append(r.url))
        p2.goto(saved[0].as_uri())
        p2.locator("table").wait_for(timeout=10000)
        assert p2.locator("tr").count() == 4 and not [u for u in reqs if not u.startswith("file:")], reqs
        p2.wait_for_timeout(300)
        assert "5,168" in p2.locator("td").all_inner_texts(), "저장한 HTML도 채팅과 같은 모양으로 다듬지 않음"
        p2.screenshot(path=str(OUT / "openui_saved_html.png"), full_page=True)
        p2.close()
        print("결과 폴더에 저장:", saved[0].name, f"({saved[0].stat().st_size // 1024} KB), 인터넷 없이 열림")

        # 7) 그리지 못한 블록
        pg.evaluate("cid=>api('/api/chat/prompt',{id:cid,text:'깨진 화면'})", c["id"])
        pg.wait_for_selector(".oui.bad", timeout=15000)
        msg = pg.locator(".oui.bad .ouimsg").inner_text()
        assert "화면을 그리지 못했습니다" in msg and "FancyWidget" in msg, msg
        pg.locator(".oui.bad [data-ouicode]").click()
        assert "FancyWidget" in pg.locator(".oui.bad pre").inner_text()
        pg.screenshot(path=str(OUT / "openui_bad.png"))
        n_user = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='user').length", c["id"])
        idle(pg, c["id"])
        pg.locator(".oui.bad [data-ouifix]").click()
        pg.wait_for_function("([cid,n])=>S.chats[cid].events.filter(e=>e.kind==='user').length>n", arg=[c["id"], n_user], timeout=10000)
        last = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='user').pop().text", c["id"])
        assert last.startswith("방금 답의 openui-lang 블록을 화면으로 그리지 못했습니다") and "FancyWidget" in last, last
        print("그리지 못한 블록: 까닭과 코드를 보이고, 고쳐 달라는 글을 보냄")

        # 8) 지난 채팅으로 다시 열어도 화면이 다시 그려진다
        pg.reload()
        pg.wait_for_function("()=>typeof S!=='undefined'&&S.chats&&Object.keys(S.chats).length>0", timeout=10000)
        pg.evaluate("([pid,cid])=>{S.cur=pid;S.tab[pid]=cid;renderMain();renderSide()}", [p["id"], c["id"]])
        pg.frame_locator(".oui iframe").first.locator("table").wait_for(timeout=10000)
        print("다시 열어도 화면이 다시 그려짐")
        b.close()

    # 9) 에이전트용 문법 안내
    sys.path.insert(0, str(app))
    os.chdir(app)
    import saia  # noqa: E402
    guide = saia.view_guide()
    assert guide.startswith("You are answering in a chat") and "openui-lang" in guide and "Table(columns: Col[])" in guide, guide[:200]
    assert any(t["name"] == "chat_view_guide" for t in saia.CHAT_TOOLS)
    print("에이전트용 문법 안내:", len(guide), "자")
    print("화면 시험 통과")
finally:
    srv.terminate()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
