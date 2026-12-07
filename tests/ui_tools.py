"""내 도구 화면 시험: MCP 서버를 화면에서 추가하고(연결 확인 결과 표시), 쓰는 에이전트를 바꾸고, 제거한다(확인 창 포함).
영어 화면에서도 같은 흐름이 영어로 보이는지 본다. 사진은 /tmp/ui_tools_*.png."""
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
work = Path(tempfile.mkdtemp(prefix="saia-uitools-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", ".git"))
fake = str(SRC / "tests" / "fake_agent.py")
script = work / "stat_mcp.py"
script.write_text('''import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if m.get("id") is None:
        continue
    res = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "stat"}} if m["method"] == "initialize" else {"tools": [{"name": "a"}, {"name": "b"}]}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}) + "\\n")
    sys.stdout.flush()
''', encoding="utf-8")
(app / "saia.json").write_text(json.dumps({
    "port": 18923, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "agents": {"claude": {"cmd": [sys.executable, fake]}, "codex": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
base = "http://127.0.0.1:18923"
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))


def tools():
    with urllib.request.urlopen(base + "/api/tools", timeout=10) as r:
        return {t["name"]: t for t in json.loads(r.read().decode())["mine"]}


try:
    for _ in range(80):
        try:
            tools()
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1300, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/")
        pg.evaluate("I18N.set('ko')")   # 브라우저 언어와 관계없이 한국어 화면부터
        pg.wait_for_load_state()
        pg.wait_for_selector("#btnTools")
        pg.click("#btnTools")
        pg.wait_for_selector("#madd")
        pg.fill("#mtext", f'"{sys.executable}" "{script}"')
        pg.fill("#mextra", "KOSIS_API_KEY=abc-secret-123")
        pg.click("#madd")
        pg.wait_for_selector(".trow .ok", timeout=60000)
        row = pg.inner_text(".trow")
        assert "stat_mcp" in row and "MCP" in row and "도구 2개 확인" in row and "KOSIS_API_KEY" in row and "abc-secret-123" not in row, row
        assert pg.input_value("#mtext") == "" and pg.input_value("#mextra") == ""
        pg.screenshot(path="/tmp/ui_tools_ko.png")
        print("화면에서 추가:", row.splitlines()[0], "/", next(x for x in row.splitlines() if "확인" in x))
        pg.uncheck('.trow [data-mag="codex"]')
        pg.wait_for_timeout(800)
        assert "codex" not in tools()["stat_mcp"]["agents"] and "claude" in tools()["stat_mcp"]["agents"], tools()["stat_mcp"]
        print("쓰는 에이전트 바꾸기: Codex 뺌")
        pg.click('.trow [data-rechk="stat_mcp"]')
        pg.wait_for_timeout(1500)
        # 영어 화면(언어를 바꾸면 화면을 다시 읽는다)
        pg.evaluate("I18N.set('en')")
        pg.wait_for_load_state()
        pg.wait_for_selector("#btnTools")
        pg.click("#btnTools")
        pg.wait_for_selector(".trow .ok")
        en = pg.inner_text("#tdlg")
        assert "Add an MCP server" in en and "Used by" in en and "2 tools found" in en, en[:800]
        pg.screenshot(path="/tmp/ui_tools_en.png")
        print("영어 화면: MCP 칸과 확인 결과가 영어로 보임")
        pg.on("dialog", lambda d: d.accept())
        pg.click('.trow [data-rm="stat_mcp"]')
        pg.wait_for_timeout(800)
        assert "stat_mcp" not in tools()
        assert not errors, errors
        print("제거: 확인 창을 거쳐 지워짐, 화면 오류 없음")
        b.close()
    print("내 도구 화면 시험 통과")
finally:
    srv.terminate()
