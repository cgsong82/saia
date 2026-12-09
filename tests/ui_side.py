"""왼쪽 사이드바 시험: 새로 만들기, 검색, 과제, 최근 대화.
- 맨 위에 '새로 만들기'(새 대화, 새 과제)와 '검색' 줄이 아이콘과 함께 있다.
- '새로 만들기 → 새 대화'는 과제 목록에 없는 대화 공간에서 채팅을 연다. '최근 대화'에는 이 일반 대화만 최근 것부터 이름만 보이고,
  과제의 채팅은 과제 아래에만 있다. 닫은 일반 대화를 누르면 이전 대화를 이어서 연다.
- 검색(Ctrl+K)은 모든 과제의 채팅 제목, 질문, 답에서 찾고, 찾은 낱말을 굵게 보이며, Enter나 누르면 그 채팅을 연다.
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
    "agents": {"claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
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

        # 1) 맨 위 줄과 구역 머리, 판 번호가 붙은 번역 사전(업데이트 뒤 옛 사본을 쓰지 않게)
        assert pg.locator("#btnCreate svg").count() == 1 and pg.locator("#btnSearch svg").count() == 1
        heads = pg.locator("aside .ssec").all_inner_texts()
        assert heads[0].startswith("과제") and "최근 대화" in heads[1] and pg.locator("#btnNew").count() == 0, heads
        assert pg.evaluate("()=>!!document.querySelector('script[src^=\"/i18n-en.js?v=\"]')")
        assert "아직 대화가 없습니다" in pg.locator("#rlist").inner_text()
        print("맨 위에 새로 만들기·검색, 아래에 과제·최근 대화 구역(아이콘 있음, 과제 옆 ＋ 없음)")

        # 2) 과제의 채팅은 최근 대화에 넣지 않는다
        def ask(cid, text):
            n = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='turn_end').length", cid)
            pg.evaluate("([cid,t])=>api('/api/chat/prompt',{id:cid,text:t})", [cid, text])
            pg.wait_for_function("([cid,n])=>S.chats[cid].events.filter(e=>e.kind==='turn_end').length>n&&S.chats[cid].status==='idle'", arg=[cid, n], timeout=20000)
        ask(ca["id"], "화면 보여 줘")
        ask(cb["id"], "파일 알려줘")
        pg.wait_for_timeout(2000)
        assert pg.locator("#rlist .rci").count() == 0, pg.locator("#rlist").inner_text()
        print("과제의 채팅은 과제 아래에만 있고 최근 대화에는 없음")

        # 3) 새로 만들기 → 새 대화: 과제 목록에 없는 대화 공간에서 새 채팅을 열고, 최근 대화에 쌓인다
        pg.locator("#btnCreate").click()
        items = pg.locator("#optMenu .oi").all_inner_texts()
        assert items == ["새 대화", "새 과제"], items
        pg.locator("#optMenu [data-i='0']").click()
        pg.wait_for_function("()=>{const p=curProject();return p&&p.kind==='chats'&&S.tab[p.id]==='home'}", timeout=8000)
        home = pg.evaluate("()=>curProject()")
        assert home["name"] == "대화" and home["name"] not in pg.locator("#plist").inner_text(), home
        pg.locator("#ncOpen").click()
        pg.wait_for_function("pid=>{const t=S.tab[pid];return t&&t!=='home'&&S.chats[t]&&S.chats[t].status==='idle'}", arg=home["id"], timeout=20000)
        cg = pg.evaluate("pid=>S.tab[pid]", home["id"])
        ask(cg, "파일 알려줘")
        pg.wait_for_function("()=>document.querySelectorAll('#rlist .rci').length===1", timeout=8000)
        assert pg.locator("#rlist .rci .ct").all_inner_texts() == ["파일 알려줘"]
        pg.locator("#btnCreate").click()
        pg.locator("#optMenu [data-i='0']").click()   # 두 번째 새 대화도 같은 대화 공간을 쓴다
        pg.wait_for_function("pid=>S.cur===pid&&S.tab[pid]==='home'", arg=home["id"], timeout=8000)
        assert len([p for p in pg.evaluate("()=>S.projects") if p.get("kind") == "chats"]) == 1
        print("새 대화: 대화 공간(과제 목록에 없음)에서 열리고 최근 대화에 쌓임")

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

        # 5) 검색은 과제의 채팅과 일반 대화를 모두 찾는다
        pg.keyboard.press("Control+k")
        pg.wait_for_selector("#sq", timeout=3000)
        pg.fill("#sq", "만들어 둔")
        pg.wait_for_function("()=>document.querySelectorAll('#sres .r').length===2", timeout=8000)
        where = pg.locator("#sres .r .wh").all_inner_texts()
        assert any("예산 과제" in w for w in where) and any("대화" in w for w in where) and pg.locator("#sres mark").count() >= 2, where
        pg.screenshot(path=str(OUT / "side_search.png"))
        pg.keyboard.press("Escape")
        pg.locator("#btnSearch").click()
        pg.fill("#sq", "시험용 숫자")   # 두 낱말이 모두 들어 있는 대화
        pg.wait_for_selector("#sres .r", timeout=8000)
        assert pg.locator("#sres .r").count() == 1 and "인구 과제" in pg.locator("#sres .r").inner_text()
        pg.keyboard.press("Enter")
        pg.wait_for_function("pid=>S.cur===pid", arg=pa["id"], timeout=10000)
        print("검색: 과제의 채팅과 일반 대화를 함께 찾고, Enter로 그 채팅을 엶")

        # 6) 구역 접기
        pg.locator("aside .ssec[data-sec=recent]").click()
        assert pg.locator("#rlist .rci").count() == 0
        pg.locator("aside .ssec[data-sec=recent]").click()
        assert pg.locator("#rlist .rci").count() == 1
        print("최근 대화 구역을 접고 폄")

        # 7) 영어 화면
        pg.evaluate("()=>I18N.set('en')")
        pg.wait_for_timeout(1500)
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
        b.close()
    print("사이드바 시험 통과")
finally:
    srv.terminate()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
