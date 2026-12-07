"""README 예시 화면 사진: 가상 자료와 예시 에이전트(demo_agent.py)로 과제를 꾸며 한국어·영어 화면을 찍는다.
  python tests/readme_shots.py docs/screenshots
답과 그래프의 수치는 모두 가상의 예시 값이다."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

SRC = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/saia-readme-shots")
OUT.mkdir(parents=True, exist_ok=True)
PORT, LM_PORT = 18960, 18961
class Models(BaseHTTPRequestHandler):   # 로컬 모델 서버 흉내(모델 목록만)
    def do_GET(self):
        body = json.dumps({"data": [{"id": "qwen3-32b", "object": "model"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


lm = ThreadingHTTPServer(("127.0.0.1", LM_PORT), Models)
threading.Thread(target=lm.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{PORT}"


def post(path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def save(pg, name):
    raw = OUT / f"_{name}.png"
    pg.screenshot(path=str(raw))
    im = Image.open(raw).convert("RGB")
    im.resize((1600, round(im.height * 1600 / im.width)), Image.LANCZOS).save(OUT / f"{name}.png", optimize=True)
    raw.unlink()


def winpath(pg, path, name):
    """화면에 보이는 과제 경로를 Windows 예시 경로로 바꾼다(사진은 Linux에서 찍으므로)."""
    pg.evaluate("""([a, b]) => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n; (n = w.nextNode());) if (n.nodeValue.includes(a)) n.nodeValue = n.nodeValue.split(a).join(b); }""",
                [path, "C:\\Users\\me\\saia-work\\" + name])


SCENES = {
    "ko": {"name": "1인가구 소득 분석", "purpose": "연령대별 1인가구의 소득 분포를 정리한다", "data": "자료/1인가구_예시.csv",
           "ask": "연령대별 1인가구의 소득 분위 분포를 정리해 줘. 직업 응답 분류는 내부 작업에 맡기고, 그래프도 만들어 줘."},
    "en": {"name": "One-person household income", "purpose": "Summarize the income of one-person households by age group",
           "data": "data/one_person_households_sample.csv",
           "ask": "Summarize the income quintile distribution of one-person households by age group. Hand the occupation coding to the worker and make a chart."},
}

def make_app():
    work = Path(tempfile.mkdtemp(prefix="saia-demo-"))
    app = work / "app"
    shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "kira.json", "profile", ".git"))
    demo = str(SRC / "tests" / "demo_agent.py")
    (app / "saia.json").write_text(json.dumps({
        "port": PORT, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "project_venv": False,
        "local_model": {"name": "Qwen", "note": "", "base_url": f"http://127.0.0.1:{LM_PORT}/v1", "model": "qwen3-32b", "internal": True},
        "agents": {"claude": {"cmd": [sys.executable, demo, "--role", "main"]}, "codex": {"cmd": [sys.executable, demo, "--role", "review"]},
                   "local": {"cmd": [sys.executable, demo, "--role", "worker"]}}}), encoding="utf-8")
    for home, name in (("claude-home", ".credentials.json"), ("codex-home", "auth.json")):   # 두 계정에 로그인한 것처럼
        (app / "runtime" / home).mkdir(parents=True, exist_ok=True)
        (app / "runtime" / home / name).write_text("{}", encoding="utf-8")
    day = app / "runtime" / "codex-home" / "sessions" / "2026" / "12" / "07"   # Codex 사용량 기록
    day.mkdir(parents=True)
    (day / "rollout-a.jsonl").write_text(json.dumps({"payload": {"rate_limits": {
        "primary": {"used_percent": 22.0, "window_minutes": 10080, "resets_at": int(time.time()) + 5 * 86400},
        "secondary": {"used_percent": 9.0, "window_minutes": 300, "resets_at": int(time.time()) + 2 * 3600}}}}) + "\n", encoding="utf-8")
    return app


def shoot(lang, sc):
    app = make_app()
    srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
    try:
        run(lang, sc)
    finally:
        srv.terminate()
        srv.wait(10)


def run(lang, sc):
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/state", timeout=2)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    p = post("/api/project/create", {"name": sc["name"], "grade": "공개", "purpose": sc["purpose"], "location": "", "lang": lang})
    data = Path(p["path"]) / sc["data"]
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text("id,age,income,occupation\n" + "".join(f"{i},{30 + i % 50},{1000 + i * 3},answer {i}\n" for i in range(1, 1205)), encoding="utf-8")
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1360, "height": 850}, device_scale_factor=2)
        pg = ctx.new_page()
        pg.add_init_script(f"localStorage.setItem('saia-lang','{lang}');localStorage.setItem('saia-theme','light')")
        pg.goto(base + "/")
        pg.wait_for_function("!document.querySelector('#btnModels .dot.busy')", timeout=20000)
        pg.evaluate(f"S.cur='{p['id']}';S.open['{p['id']}']=true;render()")
        pg.wait_for_selector("select[data-nrole=main]", timeout=10000)
        pg.select_option("select[data-nrole=main]", "claude")
        pg.click("#ncOpen")
        pg.wait_for_selector("#view textarea", timeout=10000)
        pg.wait_for_timeout(1200)
        pg.fill("#view textarea", sc["ask"])
        pg.keyboard.press("Enter")
        pg.wait_for_selector("#col [data-fwd]", timeout=120000)
        pg.wait_for_timeout(800)
        pg.click("#col a[data-artlink]")
        pg.wait_for_timeout(1500)
        winpath(pg, p["path"], sc["name"])
        save(pg, f"main-{lang}")
        pg.click("#btnModels")
        pg.wait_for_selector("#mdlg .mrow", timeout=10000)
        pg.wait_for_timeout(600)
        save(pg, f"models-{lang}")
        pg.click("#mdlg [data-cancel]")
        pg.click(".tab[data-tab=home]")
        pg.wait_for_selector("select[data-nrole=main]", timeout=10000)
        pg.wait_for_timeout(500)
        winpath(pg, p["path"], sc["name"])
        save(pg, f"new-chat-{lang}")
        b.close()


try:
    for lang, sc in SCENES.items():
        shoot(lang, sc)
finally:
    lm.shutdown()
print("사진:", sorted(x.name for x in OUT.glob("*.png")))
