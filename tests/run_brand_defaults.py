"""기관용 앱(설정 묶음으로 이름을 바꾼 앱)의 기본값 시험.
- 새 과제의 기본 위치는 도구 이름 앞부분을 따른다(SAIA는 saia-work, KIRA는 kira-work).
- 개인 설정 파일 이름과 포트 안내 문구는 앱 이름을 따른다(kira.json).
- 업데이트 주소를 비운 앱은 새 버전을 묻지 않고 안내만 한다.
- 업데이트 주소가 SAIA 릴리스를 가리켜도 다른 이름의 앱은 SAIA 설치 파일을 받지 않는다."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-brand-"))

PROBE = r'''
import io, json, sys, urllib.request
sys.argv = ["saia.py"]
import saia
out = {"work_root": saia.CFG["work_root"], "config": saia.USER_CONFIG.name, "app": saia.APP}
out["no_url"] = saia.check_update(force=True).get("error", "")
rel = {"tag_name": "v9.9.9", "html_url": "", "body": "", "assets": [
    {"name": "SAIA-Setup-9.9.9.exe", "browser_download_url": "https://example.invalid/s", "size": 1},
    {"name": "SAIA.exe", "browser_download_url": "https://example.invalid/e", "size": 1}]}
class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
urllib.request.urlopen = lambda *a, **k: R(json.dumps(rel).encode())
saia.CFG["update_url"] = "https://example.invalid/releases/latest"
u = saia.check_update(force=True)
out["setup"], out["exe"] = u.get("setup"), u.get("exe")
print("RESULT" + json.dumps(out, ensure_ascii=False))
'''


def probe(name, profile=None):
    app = work / name
    shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "*.json", "profile", ".git"))
    env = dict(os.environ, HOME=str(work / "home"), USERPROFILE=str(work / "home"), SAIA_NO_UPDATE="1")
    env.pop("SAIA_PROFILE", None)
    if profile is not None:
        (app / "profile").mkdir()
        (app / "profile" / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=app, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    line = next((x for x in r.stdout.splitlines() if x.startswith("RESULT")), None)
    assert line, (r.stdout[-2000:], r.stderr[-2000:])
    return json.loads(line[len("RESULT"):])


home = work / "home"
saia = probe("saia")
assert saia["app"] == "SAIA" and saia["config"] == "saia.json", saia
assert Path(saia["work_root"]) == home / "saia-work", saia["work_root"]
assert saia["setup"] and saia["setup"]["name"] == "SAIA-Setup-9.9.9.exe", saia   # SAIA는 그대로 SAIA 설치 파일을 찾는다
print("SAIA: 기본 과제 위치 saia-work, 설정 파일 saia.json, SAIA 설치 파일을 찾음")

kira = probe("kira", {"brand": {"name": "KIRA"}, "tool_prefix": "kira", "state_dir": ".kira", "port": 18794,
                      "update_check": False, "update_url": ""})
assert kira["app"] == "KIRA" and kira["config"] == "kira.json", kira
assert Path(kira["work_root"]) == home / "kira-work", kira["work_root"]
assert kira["no_url"].startswith("새 버전을 확인할 주소가 없습니다") and "배포하는 곳" in kira["no_url"], kira["no_url"]
assert kira["setup"] is None and kira["exe"] is None, kira   # SAIA 릴리스를 보더라도 SAIA 설치 파일을 고르지 않는다
print("KIRA: 기본 과제 위치 kira-work, 설정 파일 kira.json, 업데이트 주소가 없으면 안내만 하고 SAIA 설치 파일은 고르지 않음")

text = (SRC / "saia.py").read_text(encoding="utf-8")
assert "설정 파일(saia.json)" not in text and "SAIA를 다시 켜고" not in text
print("기관용 앱 기본값 시험 통과")
shutil.rmtree(work, ignore_errors=True)
