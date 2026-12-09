"""왼쪽 사이드바 시험: 새로 만들기, 검색, 과제, 최근 대화.
- 맨 위에 '새로 만들기'(새 채팅, 새 과제)와 '검색' 줄이 아이콘과 함께 있다.
- '최근 대화'에 모든 과제의 메인 채팅이 최근 것부터 이름만 보인다. 닫은 채팅을 누르면 이전 대화를 이어서 연다.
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
        pg.add_init_script("localStorage.setItem('saia-lang','ko')")
        pg.goto(base + "/")
        pg.wait_for_function("()=>typeof S!=='undefined'&&Object.keys(S.chats).length>=2", timeout=10000)
        for c in (ca, cb):
            pg.wait_for_function("cid=>S.chats[cid].status==='idle'", arg=c["id"], timeout=15000)

        # 1) 맨 위 줄과 구역 머리
        assert pg.locator("#btnCreate svg").count() == 1 and pg.locator("#btnSearch svg").count() == 1
        assert pg.locator("aside .ssec").all_inner_texts()[0].startswith("과제") and "최근 대화" in pg.locator("aside .ssec").all_inner_texts()[1]
        assert "아직 대화가 없습니다" in pg.locator("#rlist").inner_text()
        print("맨 위에 새로 만들기·검색, 아래에 과제·최근 대화 구역(아이콘 있음)")

        # 2) 두 과제에서 대화하면 최근 대화에 최근 것부터 쌓인다
        def ask(cid, text):
            n = pg.evaluate("cid=>S.chats[cid].events.filter(e=>e.kind==='turn_end').length", cid)
            pg.evaluate("([cid,t])=>api('/api/chat/prompt',{id:cid,text:t})", [cid, text])
            pg.wait_for_function("([cid,n])=>S.chats[cid].events.filter(e=>e.kind==='turn_end').length>n&&S.chats[cid].status==='idle'", arg=[cid, n], timeout=20000)
        ask(ca["id"], "화면 보여 줘")
        ask(cb["id"], "파일 알려줘")
        pg.wait_for_function("()=>document.querySelectorAll('#rlist .rci').length===2", timeout=8000)
        names = pg.locator("#rlist .rci .ct").all_inner_texts()
        assert names == ["파일 알려줘", "화면 보여 줘"], names
        print("최근 대화: 두 과제의 채팅이 최근 것부터 보임", names)

        # 3) 닫은 채팅도 최근 대화에 남고, 누르면 이전 대화를 이어서 연다
        pg.evaluate("cid=>{S.cur=S.chats[cid].project;render();return closeChat(cid)}", ca["id"])
        pg.wait_for_function("cid=>S.chats[cid].status==='closed'", arg=ca["id"], timeout=10000)
        pg.wait_for_timeout(2500)   # 최근 대화는 조금 뒤에 새로 받는다
        assert "화면 보여 줘" in pg.locator("#rlist").inner_text()
        pg.locator("#rlist .rci", has_text="화면 보여 줘").click()
        pg.wait_for_function("pid=>{const t=S.tab[pid];return t&&S.chats[t]&&S.chats[t].status!=='closed'&&S.chats[t].events.some(e=>e.kind==='user')}", arg=pa["id"], timeout=20000)
        assert pg.evaluate("()=>S.cur") == pa["id"]
        print("닫은 채팅을 최근 대화에서 누르면 그 과제로 가서 이어서 엶")

        # 4) 검색: Ctrl+K, 답에서 찾고 낱말을 굵게, Enter로 연다
        pg.keyboard.press("Control+k")
        pg.wait_for_selector("#sq", timeout=3000)
        pg.fill("#sq", "만들어 둔")
        pg.wait_for_selector("#sres .r", timeout=8000)
        first = pg.locator("#sres .r").first
        assert "파일 알려줘" in first.inner_text() and "예산 과제" in first.inner_text() and first.locator("mark").count() >= 1, first.inner_text()
        pg.screenshot(path=str(OUT / "side_search.png"))
        pg.keyboard.press("Enter")
        pg.wait_for_function("pid=>S.cur===pid&&S.tab[pid]", arg=pb["id"], timeout=10000)
        assert pg.locator("#sq").count() == 0
        pg.locator("#btnSearch").click()
        pg.fill("#sq", "시험용 숫자")   # 두 낱말이 모두 들어 있는 대화
        pg.wait_for_selector("#sres .r", timeout=8000)
        assert pg.locator("#sres .r").count() == 1 and "화면 보여 줘" in pg.locator("#sres .r").inner_text()
        pg.fill("#sq", "없는낱말")
        pg.wait_for_function("()=>document.getElementById('sres').innerText.includes('찾은 대화가 없습니다')", timeout=8000)
        pg.keyboard.press("Escape")
        print("검색: 답에서 찾고 굵게 보이며 Enter로 엶, 낱말 여럿은 모두 든 대화만, 없으면 알림")

        # 5) 새로 만들기 메뉴
        pg.locator("#btnCreate").click()
        items = pg.locator("#optMenu .oi").all_inner_texts()
        assert items[0].startswith("새 채팅") and items[1] == "새 과제", items
        pg.locator("#optMenu [data-i='0']").click()
        assert pg.evaluate("()=>S.tab[S.cur]") == "home"
        pg.locator("#btnCreate").click()
        pg.locator("#optMenu [data-i='1']").click()
        assert pg.locator(".dlg h4").first.inner_text() == "새 과제"
        pg.locator(".dlg [data-cancel]").first.click()
        print("새로 만들기: 새 채팅(지금 과제)과 새 과제")

        # 6) 구역 접기
        pg.locator("aside .ssec[data-sec=recent]").click()
        assert pg.locator("#rlist .rci").count() == 0
        pg.locator("aside .ssec[data-sec=recent]").click()
        assert pg.locator("#rlist .rci").count() == 2
        print("최근 대화 구역을 접고 폄")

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
