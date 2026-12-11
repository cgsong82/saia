"""내 규칙 화면 시험: 왼쪽 아래 단추로 창을 열어 시작 틀을 고쳐 저장하고(고른 에이전트의 지시 파일에만 적힘),
대화의 내 글과 답에서 고른 문장을 '내 규칙에 더하기'로 남긴다. 영어 화면에서도 같은 창이 영어로 보이는지 본다.
사진은 /tmp/ui_rules_*.png."""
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
work = Path(tempfile.mkdtemp(prefix="saia-uirules-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", "node_modules", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18931, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
    "agents": {"claude": {"cmd": [sys.executable, fake]}, "codex": {"cmd": [sys.executable, fake]}, "local": {"cmd": [sys.executable, fake]}}}),
    encoding="utf-8")
base = "http://127.0.0.1:18931"
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))
CL, CX = app / "runtime" / "claude-home" / "CLAUDE.md", app / "runtime" / "codex-home" / "AGENTS.md"
MINE = app / "runtime" / "my-rules.md"


def get(path):
    with urllib.request.urlopen(base + path, timeout=10) as r:
        return json.loads(r.read().decode())


try:
    for _ in range(80):
        try:
            get("/api/rules")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1300, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#btnRules")
        pg.wait_for_function("()=>document.querySelector('#ruleSum').textContent==='비어 있음'", timeout=8000)

        # 1) 창을 열면 시작 틀(제목만)과 세 에이전트가 보이고, 제목만 저장하면 아무 파일도 만들지 않는다
        pg.click("#btnRules")
        pg.wait_for_selector("#rtext")
        assert pg.input_value("#rtext").startswith("## 내 소개\n\n## 답하는 방식"), pg.input_value("#rtext")
        assert pg.locator("#ragents [data-rag]").count() == 3 and pg.locator("#ragents [data-rag]:checked").count() == 3
        assert pg.inner_text("#rcount") == "0자"
        pg.fill("#rtext", "## 답하는 방식\n대답은 한국어로 한다.\n\n## 용어와 표기\n통계청은 「국가데이터처」로 쓴다.\n")
        assert pg.inner_text("#rcount") == f"{len('대답은 한국어로 한다.') + 1 + len('통계청은 「국가데이터처」로 쓴다.')}자", pg.inner_text("#rcount")
        pg.locator("#ragents [data-rag='codex']").uncheck()
        pg.screenshot(path="/tmp/ui_rules_dialog.png")
        pg.locator("#rdlg [data-ok]").click()
        pg.wait_for_selector("#rdlg", state="detached")
        assert "국가데이터처" in CL.read_text(encoding="utf-8") and not CX.exists()
        pg.wait_for_function("()=>/자$/.test(document.querySelector('#ruleSum').textContent)", timeout=8000)
        assert pg.inner_text("#ruleSum") == f"{len('대답은 한국어로 한다.') + 1 + len('통계청은 「국가데이터처」로 쓴다.')}자", "창과 왼쪽 아래의 글자 수가 같다"
        print("내 규칙 창: 시작 틀, 글자 수, 고른 에이전트의 지시 파일에만 적힘, 왼쪽 아래에 글자 수")

        # 2) 대화의 내 글을 '내 규칙에 더하기'로 남긴다(창에서 고쳐 쓸 수 있다)
        pg.locator("#btnCreate").click()
        pg.locator("#optMenu [data-i='0']").click()
        pg.wait_for_selector("#gq", timeout=8000)
        pg.fill("#gq", "표 제목에는 번호를 붙여 줘")
        pg.keyboard.press("Enter")
        pg.wait_for_function("()=>{const p=curProject();const t=p&&S.tab[p.id];return t&&t!=='home'&&S.chats[t]}", timeout=10000)
        cid = pg.evaluate("()=>S.tab[curProject().id]")
        pg.wait_for_function("""cid=>{const c=S.chats[cid];const done=new Set(c.events.filter(e=>e.kind==='permission_answer').map(e=>e.pid));
            c.events.filter(e=>e.kind==='permission'&&!done.has(e.pid)).forEach(e=>api('/api/chat/permission',{id:cid,pid:e.pid,option:'a1'}).catch(()=>{}));
            return c.events.some(e=>e.kind==='turn_end')&&c.status==='idle'}""", arg=cid, timeout=30000)
        pg.wait_for_selector("#col [data-urule]")
        pg.locator("#col .uw").first.hover()
        pg.locator("#col [data-urule]").first.click()
        pg.wait_for_selector("#artext")
        assert pg.input_value("#artext") == "표 제목에는 번호를 붙여 줘"
        pg.fill("#artext", "표 제목에는 <표 1>처럼 번호를 붙인다.")
        pg.screenshot(path="/tmp/ui_rules_add.png")
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_selector("#artext", state="detached")
        assert MINE.read_text(encoding="utf-8").rstrip().endswith("- 표 제목에는 <표 1>처럼 번호를 붙인다."), MINE.read_text(encoding="utf-8")
        assert "<표 1>처럼 번호를 붙인다." in CL.read_text(encoding="utf-8")
        print("내 글을 '내 규칙에 더하기'로 남기면 내 규칙 끝과 지시 파일에 들어감")

        # 3) 답의 단추는 고른 문장이 있어야 쓴다. 고르지 않으면 안내만 하고, 고르면 그 문장이 창에 들어간다
        pg.locator("#col [data-arule]").last.click()
        pg.wait_for_selector(".toast:has-text('끌어서 고른 뒤')", timeout=5000)
        assert pg.locator("#artext").count() == 0
        pg.evaluate("""()=>{const el=[...document.querySelectorAll('#col .a.md')].pop();const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
            let n;while((n=w.nextNode())&&!n.textContent.includes('받은 질문'));const r=document.createRange();r.setStart(n,0);r.setEnd(n,n.textContent.length);
            const s=getSelection();s.removeAllRanges();s.addRange(r)}""")
        pg.locator("#col [data-arule]").last.click()
        pg.wait_for_selector("#artext")
        assert pg.input_value("#artext").startswith("받은 질문"), pg.input_value("#artext")
        pg.locator(".dlg [data-cancel]").click()
        print("답에서는 고른 문장만 창에 들어가고, 고르지 않으면 안내")

        # 4) 영어 화면: 같은 창이 영어로 보이고 시작 틀도 영어다(저장한 내용은 그대로)
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#btnRules")
        assert "My rules" in pg.inner_text("#btnRules") and pg.inner_text("#ruleSum").endswith("characters"), pg.inner_text("#btnRules")
        pg.click("#btnRules")
        pg.wait_for_selector("#rtext")
        dlg = pg.locator("#rdlg .dlg").inner_text()
        assert "My rules" in dlg and "Agents to apply to" in dlg and "project's rules win" in dlg, dlg
        assert "국가데이터처" in pg.input_value("#rtext"), "저장한 글은 번역하지 않는다"
        assert pg.inner_text("#rcount").endswith("characters")
        pg.screenshot(path="/tmp/ui_rules_en.png")
        assert not errors, errors
        print("영어 화면: 창과 글자 수가 영어, 저장한 글은 그대로")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
