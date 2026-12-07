"""Check the Windows installer on a CI runner: silent install, version, shortcut, uninstall entry, then silent uninstall.

Usage: python tests/setup_smoke.py dist/SAIA-Setup-<version>.exe <version> [app id]
An app built on SAIA passes its own setup file and app id (the app name comes from the setup file name).
"""
import json
import os
import subprocess
import urllib.request
import sys
import tempfile
import time
import winreg
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
setup, version = Path(sys.argv[1]).resolve(), sys.argv[2]
APPID = sys.argv[3] if len(sys.argv) > 3 else "{7D4B2C1E-5A3F-4E8B-9C6D-2F1A0B3E4D5C}"
PORT = int(sys.argv[4]) if len(sys.argv) > 4 else 8791   # 설치된 앱이 켜지는 포트(설정 묶음의 port)
NAME = setup.name.split("-Setup-")[0]
EXE = NAME + ".exe"
app = Path(tempfile.mkdtemp(prefix="saia-setup-")) / NAME
KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APPID}_is1"
menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"


def uninstall_entry():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return {n: winreg.QueryValueEx(k, n)[0] for n in ("DisplayName", "DisplayVersion", "Publisher", "InstallLocation")}
    except OSError:
        return None


left = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE}", "/NH"], capture_output=True, text=True).stdout
assert EXE not in left, f"앞 단계의 {EXE}가 아직 켜져 있음:\n" + left
r = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", f"/DIR={app}",
                    "/LOG=" + str(app.parent / "install.log")], timeout=300)
assert r.returncode == 0, ("install", r.returncode, (app.parent / "install.log").read_text(errors="replace")[-2000:])
exe = app / EXE
assert exe.is_file() and (app / "LICENSE.txt").is_file() and (app / "unins000.exe").is_file(), sorted(x.name for x in app.iterdir())
out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120).stdout.strip()
assert out == f"{NAME} {version}", out
entry = uninstall_entry()
assert entry and entry["DisplayName"] == NAME and entry["DisplayVersion"] == version and entry["Publisher"] == "cgsong82", entry
assert Path(entry["InstallLocation"].rstrip("\\")) == app, entry
assert menu.is_file(), menu
print("설치:", entry["DisplayName"], entry["DisplayVersion"], "/ 시작 메뉴 바로가기 있음 /", out)

# 업데이트 단추와 같은 방식(/SILENT /SAIARESTART=1)으로 다시 설치하면 끝난 뒤 앱이 다시 켜진다.
# 업데이트 단추는 꺼지는 앱에서 설치를 시작하므로, 그 앱의 PyInstaller 환경 변수(_PYI_...)가 넘어온 상황을 흉내 낸다.
# 다시 켜진 앱이 화면 서버까지 켜야 성공이다(부품을 못 찾으면 오류 창만 띄운 채 프로세스는 남는다).
stale = dict(os.environ, _PYI_APPLICATION_HOME_DIR=str(app.parent / "_MEI_gone"), _PYI_ARCHIVE_FILE=str(app / EXE), _PYI_PARENT_PROCESS_LEVEL="1")
r = subprocess.run([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SAIARESTART=1", f"/DIR={app}"], timeout=300, env=stale)
assert r.returncode == 0, ("update install", r.returncode)
started = False
for _ in range(90):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/state", timeout=2) as resp:
            started = json.loads(resp.read().decode())["brand"]["name"] == NAME
            break
    except Exception:  # noqa: BLE001
        time.sleep(1)
assert started, f"업데이트 설치 뒤 {NAME}가 다시 켜지지 않음(화면 서버가 응답하지 않음)"
subprocess.run(["taskkill", "/IM", EXE, "/T", "/F"], capture_output=True)
subprocess.run(["taskkill", "/IM", "msedge.exe", "/T", "/F"], capture_output=True)   # 앱 창
time.sleep(3)
assert uninstall_entry()["DisplayVersion"] == version
print(f"업데이트처럼 다시 설치: 끝난 뒤 {NAME}가 다시 켜짐")

# 앱이 쓰는 파일(설정, 로그인)이 있어도 조용한 제거는 설치한 파일만 지운다
(app / "runtime").mkdir(exist_ok=True)
(app / "runtime" / "keep.txt").write_text("x", encoding="utf-8")
r = subprocess.run([str(app / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=300)
assert r.returncode == 0, ("uninstall", r.returncode)
for _ in range(60):   # 제거 프로그램은 임시 사본으로 다시 실행되므로 끝날 때까지 기다린다
    if not exe.exists() and uninstall_entry() is None:
        break
    time.sleep(1)
assert not exe.exists() and uninstall_entry() is None and not menu.exists(), (exe.exists(), uninstall_entry(), menu.exists())
assert (app / "runtime" / "keep.txt").is_file()
print("제거: 프로그램과 바로가기, 제거 항목이 지워지고 사용자 자료는 남음")
print("설치 프로그램 점검 통과")
