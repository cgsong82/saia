"""영어 화면 시험: 언어 단추로 영어로 바꾸고, 과제 만들기, 새 대화, 역할 맡기기, 모델 상태, 로컬 모델 설정, 내 도구 화면을 사진으로 남긴다.
화면에 번역이 빠진 한국어 글이 남으면 목록으로 알려 준다. 영어 화면에서 만든 과제는 영어 규칙 틀을 쓴다."""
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
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/saia-en")
OUT.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="saia-uien-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", ".git", "projects.json", "runtime", "__pycache__", "saia.json", "profile"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18805, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "Qwen", "note": "lab server", "base_url": "http://127.0.0.1:9/v1", "model": "qwen3"},
    "gate_url": "http://127.0.0.1:9", "gates": ["stats", "docs"],
    "agents": dict(local={"cmd": [sys.executable, fake, "--config"]}, claude={"cmd": [sys.executable, fake, "--config"]},
                   codex={"cmd": [sys.executable, fake, "--config"]})}), encoding="utf-8")
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.2)
ANSWER = """Object.values(S.chats).forEach(c=>{const done=new Set(c.events.filter(e=>e.kind==="permission_answer").map(e=>e.pid));
  c.events.filter(e=>e.kind==="permission"&&!done.has(e.pid)&&!(c._asked||(c._asked={}))[e.pid]).forEach(e=>{c._asked[e.pid]=1;api("/api/chat/permission",{id:c.id,pid:e.pid,option:"a1"}).catch(()=>{})})})"""
missing = set()


def collect(pg):
    missing.update(pg.evaluate("I18N.missing()"))


try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1360, "height": 840})
        pg.add_init_script("if(!localStorage.getItem('saia-lang'))localStorage.setItem('saia-lang','ko')")
        pg.goto("http://127.0.0.1:18805/")
        pg.wait_for_timeout(900)
        assert "새로 만들기" in pg.inner_text("aside") and "최근 대화" in pg.inner_text("aside")
        pg.click("#btnLang")   # 영어로 바꾸면 새로 그린다
        pg.wait_for_timeout(1200)
        assert pg.evaluate("I18N.lang") == "en" and "Recent chats" in pg.inner_text("aside") and "Search" in pg.inner_text("aside"), pg.inner_text("aside")
        ph = pg.get_attribute("#gq", "placeholder")   # 새 대화 칸의 안내 글도 영어(칸 안의 글은 바꾸지 않는다)
        assert ph.startswith("Ask anything"), ph
        pg.screenshot(path=str(OUT / "1_empty.png"))
        pg.evaluate("dlgNew()")
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(OUT / "2_newproject.png"))
        collect(pg)
        pg.fill("#nname", "Pension study")
        pg.click("[data-ok]")
        pg.wait_for_timeout(900)
        folder = work / "projects" / "Pension study"
        rules = (folder / "CLAUDE.md").read_text(encoding="utf-8")
        assert "This folder is a SAIA project workspace" in rules and "saia-stats" in rules and "Write in English" in rules, rules[:300]
        assert "External models allowed" in (folder / "purpose.md").read_text(encoding="utf-8") and (folder / "results").is_dir()
        pg.screenshot(path=str(OUT / "3_home.png"))
        collect(pg)
        pg.fill("#ncTitle", "Regional households")
        pg.click("#ncOpen")
        pg.wait_for_selector("#view textarea", timeout=8000)
        pg.wait_for_timeout(1200)
        for q in ("내부 작업 역할 맡겨", "검토 역할 맡겨"):
            pg.wait_for_function("!document.querySelector('#send').disabled", timeout=15000)
            pg.fill("#view textarea", q)
            pg.keyboard.press("Enter")
            t0 = time.time()
            n = pg.locator("#col .end").count()
            while time.time() - t0 < 30 and pg.locator("#col .end").count() <= n:
                pg.evaluate(ANSWER)
                pg.wait_for_timeout(200)
            pg.wait_for_timeout(600)
        pg.click("[data-arttoggle]")
        pg.wait_for_timeout(600)
        pg.screenshot(path=str(OUT / "4_chat.png"))
        collect(pg)
        pg.click("#btnModels")
        pg.wait_for_function("!document.querySelector('#mdlg .dot.busy')", timeout=15000)
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / "5_models.png"))
        collect(pg)
        if not pg.locator("#mdlg [data-lset]").count():
            pg.click("#mdlg [data-msec=off]")
        pg.click("#mdlg [data-lset]")
        pg.wait_for_selector("#lmName", timeout=5000)
        pg.click("#lmTest")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=str(OUT / "6_local.png"))
        collect(pg)
        pg.click(".dim:last-child [data-cancel]")
        pg.click("#mdlg [data-cancel]") if pg.locator("#mdlg [data-cancel]").count() else pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        pg.evaluate("document.querySelectorAll('.dim').forEach(d=>d.remove())")
        pg.click("#btnTools")
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(OUT / "7_tools.png"))
        collect(pg)
        pg.evaluate("document.querySelectorAll('.dim').forEach(d=>d.remove())")
        pg.click("#btnLang")   # 한국어로 돌아간다
        pg.wait_for_timeout(1200)
        assert pg.evaluate("I18N.lang") == "ko" and "새로 만들기" in pg.inner_text("aside")
        b.close()
    junk = {x for x in missing if x.startswith(("/", "results/", "attachments/", "Open the chat folder: /", "Open folder: /")) or x in ("Pension study", "Regional households")}
    left = sorted(missing - junk)
    print("번역이 빠진 화면 글:", len(left))
    for x in left:
        print("  ", repr(x)[:150])
    print("사진:", sorted(p.name for p in OUT.glob("*.png")))
    print("영어 화면 시험 끝")
finally:
    srv.terminate()
