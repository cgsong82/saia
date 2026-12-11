"""지침과 기억 화면 시험: 왼쪽 아래 '지침과 기억' 창에서 지침을 쓰고 md 파일을 붙여 저장하면 고른 에이전트의 지시 파일에만 실리고,
대화에서 에이전트가 기억을 남기면 알림이 뜨며(되돌리기, 지침으로 옮기기), 내 글과 답의 문장을 지침에 더하고,
대화 머리의 '지침'으로 오른쪽 판에서 지침을 보고 고치는지 본다. 영어 화면도 본다. 사진은 /tmp/ui_rules_*.png."""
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
guide = work / "문체 지침.md"
guide.write_text("# 문체 지침\n문장은 서술어로 맺는다.\n", encoding="utf-8")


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
        pg = b.new_page(viewport={"width": 1300, "height": 950})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#btnRules")
        assert "지침과 기억" in pg.inner_text("#btnRules")
        pg.wait_for_function("()=>document.querySelector('#ruleSum').textContent==='비어 있음'", timeout=8000)

        # 1) 창: 지침 칸 하나(비어 있고 예시는 흐린 글씨), 세 에이전트, 기억 쓰기 켜짐, 기억 없음
        pg.click("#btnRules")
        pg.wait_for_selector("#rtext")
        assert pg.input_value("#rtext") == "" and pg.get_attribute("#rtext", "placeholder").startswith("예: 대답은 한국어로")
        assert pg.locator("#ragents [data-rag]").count() == 3 and pg.locator("#ragents [data-rag]:checked").count() == 3
        assert pg.is_checked("#memon") and "아직 기억이 없습니다" in pg.inner_text("#mlist") and pg.inner_text("#musage") == "0 / 4,000자"
        pg.fill("#rtext", "대답은 한국어로 한다.\n통계청은 「국가데이터처」로 쓴다.")
        assert pg.inner_text("#rcount") == f"{len('대답은 한국어로 한다.') + 1 + len('통계청은 「국가데이터처」로 쓴다.')}자"
        pg.locator("#ragents [data-rag='codex']").uncheck()
        # md 파일을 붙이면 목록에 나오고 글자 수에 더해진다
        pg.set_input_files("#rfileIn", str(guide))
        pg.wait_for_selector("#rfiles .rfi", timeout=8000)
        assert "문체 지침.md" in pg.inner_text("#rfiles")
        pg.screenshot(path="/tmp/ui_rules_dialog.png")
        pg.locator("#rdlg [data-ok]").click()
        pg.wait_for_selector("#rdlg", state="detached")
        c = CL.read_text(encoding="utf-8")
        assert "국가데이터처" in c and "## 지침 파일: 문체 지침.md" in c and "문장은 서술어로 맺는다." in c and not CX.exists(), c
        pg.wait_for_function("()=>document.querySelector('#ruleSum').textContent==='지침 있음'", timeout=8000)
        print("창: 지침 한 칸과 예시, md 파일 붙이기, 고른 에이전트의 지시 파일에만 실림")

        # 2) 대화에서 에이전트가 기억을 남기면 알림이 뜨고, 되돌리기로 지운다
        pg.locator("#btnCreate").click()
        pg.locator("#optMenu [data-i='0']").click()
        pg.wait_for_selector("#gq", timeout=8000)
        pg.fill("#gq", "기억해: 표 제목에는 <표 1>처럼 번호를 붙인다.")
        pg.keyboard.press("Enter")
        pg.wait_for_selector("#col .memn [data-mundo]", timeout=30000)
        assert "기억에 남겼습니다: 「표 제목에는 <표 1>처럼 번호를 붙인다.」" in pg.inner_text("#col .memn")
        assert "- [m1] 표 제목에는 <표 1>처럼 번호를 붙인다." in CL.read_text(encoding="utf-8")
        pg.wait_for_function("()=>document.querySelector('#ruleSum').textContent==='지침 · 기억 1'", timeout=8000)
        pg.screenshot(path="/tmp/ui_rules_notice.png")
        pg.locator("#col [data-mundo]").click()
        pg.wait_for_function("()=>!document.querySelector('#col [data-mundo]')", timeout=8000)
        assert "[m1]" not in CL.read_text(encoding="utf-8") and pg.inner_text("#ruleSum") == "지침 있음"
        print("기억: 대화에 알림, 지시 파일에 실림, 되돌리기로 지움")

        # 3) 다시 남긴 기억을 '지침으로 옮기기'로 옮긴다
        def ask(text, n):
            pg.fill(".composer textarea", text)
            pg.keyboard.press("Enter")
            pg.wait_for_function("n=>{const c=S.chats[S.tab[curProject().id]];return c.events.filter(e=>e.kind==='turn_end').length>=n&&c.status==='idle'}", arg=n, timeout=30000)
            assert pg.input_value(".composer textarea") == "", "보낸 글이 입력 칸에 남으면 안 된다: " + pg.input_value(".composer textarea")
        ask("기억해: 그림은 Pretendard 글꼴로 만든다.", 2)
        pg.wait_for_selector("#col [data-mtorule]", timeout=8000)
        pg.locator("#col [data-mtorule]").click()
        pg.wait_for_function("()=>!document.querySelector('#col [data-mtorule]')", timeout=8000)
        assert MINE.read_text(encoding="utf-8").rstrip().endswith("- 그림은 Pretendard 글꼴로 만든다."), MINE.read_text(encoding="utf-8")
        assert get("/api/rules")["memory"]["items"] == []
        print("기억을 지침으로 옮김")

        # 4) 내 글을 '지침에 더하기'로 남기고, 답의 단추는 고른 문장이 있어야 쓴다
        pg.locator("#col .uw").first.hover()
        pg.locator("#col [data-urule]").first.click()
        pg.wait_for_selector("#artext")
        assert pg.input_value("#artext").startswith("기억해: 표 제목에는")
        pg.fill("#artext", "표 제목에는 <표 1>처럼 번호를 붙인다.")
        pg.locator(".dlg [data-ok]").click()
        pg.wait_for_selector("#artext", state="detached")
        assert MINE.read_text(encoding="utf-8").rstrip().endswith("- 표 제목에는 <표 1>처럼 번호를 붙인다.")
        pg.locator("#col [data-arule]").last.click()
        pg.wait_for_selector(".toast:has-text('끌어서 고른 뒤')", timeout=5000)
        pg.evaluate("""()=>{const el=[...document.querySelectorAll('#col .a.md')].pop();const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
            const n=w.nextNode();const r=document.createRange();r.setStart(n,0);r.setEnd(n,n.textContent.length);const s=getSelection();s.removeAllRanges();s.addRange(r)}""")
        pg.locator("#col [data-arule]").last.click()
        pg.wait_for_selector("#artext")
        assert pg.input_value("#artext").startswith("기억했습니다"), pg.input_value("#artext")
        pg.locator(".dlg [data-cancel]").click()
        print("내 글과 답에서 고른 문장을 지침에 더함")

        # 5) 대화 머리의 '지침': 오른쪽 판에서 보고, 고쳐 저장한다
        pg.locator("[data-rulesart]").click()
        pg.wait_for_selector("#art .rview", timeout=8000)
        v = pg.inner_text("#art .rview")
        assert "국가데이터처" in v and "지침 파일: 문체 지침.md" in v and "서술어로 맺는다" in v, v
        assert "on" in pg.get_attribute("[data-rulesart]", "class") and "on" not in (pg.get_attribute("#gArt", "class") or "")
        pg.screenshot(path="/tmp/ui_rules_panel.png")
        pg.click("#rEdit")
        pg.wait_for_selector("#rpane")
        pg.fill("#rpane", pg.input_value("#rpane") + "- 판에서 더한 줄\n")
        pg.click("#rSave")
        pg.wait_for_selector("#art .rview", timeout=8000)
        assert "판에서 더한 줄" in pg.inner_text("#art .rview") and "판에서 더한 줄" in MINE.read_text(encoding="utf-8")
        pg.click("#gArt")   # 작업 현황으로 바꾸면 '지침' 표시는 꺼진다
        pg.wait_for_function("()=>!document.querySelector('[data-rulesart]').classList.contains('on')", timeout=5000)
        print("대화 머리의 '지침': 오른쪽 판에서 보고 고쳐 저장")

        # 6) 창에서 기억을 직접 더하고, 고치고, 기억 쓰기를 끄면 지시 파일에서 빠지고, 지운다
        pg.click("#btnRules")
        pg.wait_for_selector("#mnew")
        pg.fill("#mnew", "숫자에는 천 단위 쉼표를 넣는다.")
        pg.keyboard.press("Enter")
        pg.wait_for_selector("#mlist .mi", timeout=8000)
        assert "직접 더함" in pg.inner_text("#mlist") and "[m3] 숫자에는 천 단위 쉼표를 넣는다." in CL.read_text(encoding="utf-8")
        pg.locator("#mlist [data-medit]").click()
        pg.fill("#mlist .medin", "숫자에는 천 단위마다 쉼표를 넣는다.")
        pg.locator("#mlist [data-msave]").click()
        pg.wait_for_function("()=>document.querySelector('#mlist').innerText.includes('천 단위마다')", timeout=8000)
        pg.uncheck("#memon")
        pg.wait_for_selector(".toast:has-text('기억 쓰기를 껐습니다')", timeout=5000)
        assert "[m3]" not in CL.read_text(encoding="utf-8") and len(get("/api/rules")["memory"]["items"]) == 1
        pg.check("#memon")
        pg.wait_for_selector(".toast:has-text('기억 쓰기를 켰습니다')", timeout=5000)
        assert "[m3]" in CL.read_text(encoding="utf-8")
        pg.screenshot(path="/tmp/ui_rules_memory.png")
        pg.locator("#mlist [data-mdel]").click()
        pg.wait_for_function("()=>document.querySelector('#mlist').innerText.includes('아직 기억이 없습니다')", timeout=8000)
        pg.locator("#rdlg [data-cancel]").click()
        print("창에서 기억 더하기·고치기·끄기·켜기·지우기")

        # 7) 영어 화면
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#btnRules")
        pg.wait_for_function("()=>document.querySelector('#ruleSum').textContent==='Set'", timeout=8000)
        assert "My instructions" in pg.inner_text("#btnRules"), pg.evaluate("document.querySelector('#btnRules').outerHTML")
        pg.click("#btnRules")
        pg.wait_for_selector("#rtext")
        dlg = pg.locator("#rdlg .dlg").inner_text()
        for w in ("Instructions and memory", "Add md file", "Open in default app", "Agents to apply to", "Use memory", "No memory yet"):
            assert w in dlg, (w, dlg)
        assert "국가데이터처" in pg.input_value("#rtext"), "저장한 글은 번역하지 않는다"
        assert pg.inner_text("#musage") == "0 / 4,000 characters"
        pg.screenshot(path="/tmp/ui_rules_en.png")
        assert not errors, errors
        print("영어 화면: 창이 영어, 저장한 글은 그대로")
        print("모든 시험 통과")
finally:
    srv.terminate()
    srv.wait(timeout=10)
