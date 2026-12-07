"""SAIA.exe 점검(Windows 빌드 환경에서 실행): 화면 서버, 묶인 파일, 과제 만들기, exe 안의 다리.
  python tests/exe_smoke.py dist/SAIA.exe
SAIA 위에 만든 다른 앱(예: KIRA.exe)도 같은 시험을 쓴다. 앱 이름은 exe 파일 이름에서 읽는다.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")   # Windows 빌드 환경의 콘솔은 cp1252라 한국어를 쓰지 못한다
exe = Path(sys.argv[1]).resolve()
NAME = exe.stem   # SAIA, KIRA 등
work = Path(tempfile.mkdtemp(prefix="saia-exe-"))
app = work / "app"
app.mkdir()
shutil.copy(exe, app / exe.name)
port = 18999
(app / f"{NAME.lower()}.json").write_text(json.dumps({"port": port, "work_root": str(work / "projects")}), encoding="utf-8")
base = f"http://127.0.0.1:{port}"


def get(path):
    with urllib.request.urlopen(base + path, timeout=10) as r:
        return r.status, r.read()


def post(path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


r = subprocess.run([str(app / exe.name), "--version"], capture_output=True, timeout=120)
print("--version:", r.returncode, r.stdout.decode("utf-8", "replace").strip() or "(창 프로그램이라 출력 없음)")

# 꺼지는 앱이 남긴 PyInstaller 환경 변수를 받은 채 켜지는 경우(업데이트 뒤 다시 켜기). 흉내 낸 값으로 문제를 재현하고,
# PYINSTALLER_RESET_ENVIRONMENT=1이면 새로 풀어 정상으로 켜지는지 본다.
stale = dict(__import__("os").environ, _PYI_APPLICATION_HOME_DIR=str(work / "_MEI_gone"), _PYI_ARCHIVE_FILE=str(app / exe.name),
             _PYI_PARENT_PROCESS_LEVEL="1")


def version_with(env):
    pr = subprocess.Popen([str(app / exe.name), "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    try:
        out = pr.communicate(timeout=40)[0].decode("utf-8", "replace").strip()
        return pr.returncode, out
    except subprocess.TimeoutExpired:   # 실패하면 오류 창을 띄운 채 멈춘다
        subprocess.run(["taskkill", "/PID", str(pr.pid), "/T", "/F"], capture_output=True)
        return None, ""


rc, out = version_with(stale)
print("옛 환경 변수를 받은 채 켜기:", "재현됨(켜지지 않음)" if not out.startswith(NAME) else "재현 안 됨(그대로 켜짐)")
rc, out = version_with(dict(stale, PYINSTALLER_RESET_ENVIRONMENT="1"))
assert rc == 0 and out.startswith(NAME), (rc, out)
print("PYINSTALLER_RESET_ENVIRONMENT=1이면 새로 풀어 켜짐:", out)

r = subprocess.run([str(app / exe.name), "--pick-folder", "", "t"], capture_output=True, timeout=120,
                   env=dict(__import__("os").environ, SAIA_TK_CHECK="1"))
assert r.stdout.decode().startswith("tk "), (r.returncode, r.stdout, r.stderr)   # 폴더 고르기 창(tkinter)이 함께 묶였다
print("폴더 고르기 창:", r.stdout.decode().strip())

b = None
srv = subprocess.Popen([str(app / exe.name), "--no-browser"])
try:
    for _ in range(120):   # 한 파일 exe는 처음에 풀어 놓는 데 시간이 걸린다
        try:
            st = json.loads(get("/api/state")[1])
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    else:
        raise SystemExit("화면 서버가 켜지지 않았습니다")
    assert st["brand"]["name"] == NAME, st["brand"]
    code, page = get("/")
    assert code == 200 and f"<title>{NAME}</title>".encode() in page, page[:200]
    assert get("/saia-icon-32.png")[0] == 200 and get("/i18n-en.js")[0] == 200   # 묶인 web 파일
    p = post("/api/project/create", {"name": "Smoke", "grade": "공개", "purpose": "check", "location": "", "lang": "en"})
    folder = Path(p["path"])
    names = {x.name for x in folder.iterdir()}
    assert {"purpose.md", "worklog.md", "results", "CLAUDE.md", "AGENTS.md"} <= names, names   # 묶인 templates
    assert (app / "projects.json").is_file(), "기록이 exe 옆에 남지 않음"
    print("화면 서버, 묶인 파일, 과제 만들기: 통과")

    # exe 안의 다리: 창 프로그램이어도 표준 입출력으로 MCP 요청을 넘긴다
    b = subprocess.Popen([str(app / exe.name), "--bridge", base + "/mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=dict(__import__("os").environ, SAIA_BRIDGE_AUTH="Bearer wrong"))
    b.stdin.write((json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                               "params": {"protocolVersion": "2025-06-18", "capabilities": {}}}) + "\n").encode())
    b.stdin.flush()
    line = b.stdout.readline()
    msg = json.loads(line)
    assert msg.get("id") == 0 and ("error" in msg or "result" in msg), msg
    print("다리:", json.dumps(msg, ensure_ascii=False)[:160])
finally:
    # 파일 하나짜리 exe는 풀어 놓은 파이썬을 자식 프로세스로 띄우므로, 자식까지 함께 끈다
    for proc in (x for x in (srv, b) if x):
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    srv.wait(30)
print(f"{exe.name} 점검 통과")
