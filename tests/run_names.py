"""과제 파일 이름 시험: 영어 화면에서 만든 과제는 영어 이름(purpose.md, worklog.md, results, attachments, conversation-log.md)을,
한국어 화면에서 만든 과제와 한글 이름 파일이 있는 폴더는 한글 이름을 쓴다."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-names-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "kira.json", "profile"))
(app / "saia.json").write_text(json.dumps({
    "port": 18911, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "agents": {"claude": {"cmd": [sys.executable, str(SRC / "tests" / "fake_agent.py")]}}}), encoding="utf-8")
base = "http://127.0.0.1:18911"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)

    # 1) 영어 화면에서 만든 과제
    en = call("/api/project/create", {"name": "Pension study", "grade": "공개", "purpose": "Check", "location": "", "lang": "en"})
    ef = Path(en["path"])
    names = {p.name for p in ef.iterdir()}
    assert {"purpose.md", "worklog.md", "results", "CLAUDE.md", "AGENTS.md"} <= names, names
    assert not ({"목적.md", "작업기록.md", "결과"} & names), names
    assert en.get("lang") == "en", en
    rules = (ef / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`purpose.md`" in rules and "`results\\`" in rules and "`worklog.md`" in rules and "목적.md" not in rules, rules
    assert "purpose.md" in (ef / "worklog.md").read_text(encoding="utf-8")   # 처음 줄의 만든 파일 목록도 영어 이름
    up = call("/api/project/upload", {"id": en["id"], "name": "chart.png", "data": base64.b64encode(b"x").decode()})
    assert up["path"].startswith("attachments/"), up
    (ef / "results" / "20261207_table.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    arts = call("/api/project/artifacts?id=" + en["id"])
    assert [x["path"] for x in arts["results"]] == ["results/20261207_table.csv"], arts
    assert [x["path"] for x in arts["attachments"]] == [up["path"]], arts
    assert {x["path"] for x in arts["records"]} == {"worklog.md", "purpose.md"}, arts["records"]
    assert not arts["others"], arts["others"]

    # 2) 한국어 화면에서 만든 과제는 그대로 한글 이름
    ko = call("/api/project/create", {"name": "연금 분석", "grade": "공개", "purpose": "", "location": "", "lang": "ko"})
    kf = Path(ko["path"])
    names = {p.name for p in kf.iterdir()}
    assert {"목적.md", "작업기록.md", "결과"} <= names and not ({"purpose.md", "worklog.md", "results"} & names), names
    assert "lang" not in ko, ko
    up = call("/api/project/upload", {"id": ko["id"], "name": "표.csv", "data": base64.b64encode(b"x").decode()})
    assert up["path"].startswith("첨부/"), up

    # 3) 한글 이름 파일이 있는 폴더는 영어 화면에서 넣어도 한글 이름을 쓴다
    old = work / "old"
    old.mkdir()
    (old / "목적.md").write_text("# 목적\n\n이어서 한다\n", encoding="utf-8")
    op = call("/api/project/add", {"name": "", "path": str(old), "grade": "공개", "lang": "en"})
    assert "lang" not in op and not (old / "purpose.md").exists() and (old / "작업기록.md").exists() and (old / "결과").is_dir(), sorted(p.name for p in old.iterdir())
    assert "이어서" in (old / "목적.md").read_text(encoding="utf-8")

    # 4) 빈 폴더를 영어 화면에서 넣으면 영어 이름
    new = work / "new"
    new.mkdir()
    np_ = call("/api/project/add", {"name": "", "path": str(new), "grade": "공개", "lang": "en"})
    assert np_.get("lang") == "en" and (new / "purpose.md").exists() and (new / "results").is_dir() and not (new / "목적.md").exists()
finally:
    srv.terminate()
    srv.wait(10)

# 5) 대화기록과 작업기록 도구(서버 함수를 직접 부른다)
code = r'''
import json, sys
from pathlib import Path
import saia
ps = {p["name"]: p for p in saia.load_projects()}
class Caller:
    agent_id = "claude"
    def __init__(self, p): self.project = p
    def model_name(self): return ""
for name, talk, wl, head in (("Pension study", "conversation-log.md", "worklog.md", "Added one line"), ("연금 분석", "대화기록.md", "작업기록.md", "작업기록에 한 줄")):
    p = ps[name]
    saia.talk_log(p, "Codex → Claude", "hello")
    t = (Path(p["path"]) / saia.STATE / talk).read_text(encoding="utf-8")
    assert t.startswith("# Conversation log" if talk.startswith("conv") else "# 대화기록"), t
    out = saia.tool_add_worklog(Caller(p), {"did": "made a table", "files": "results/a.csv"})
    assert out.startswith(head), out
    assert "made a table" in (Path(p["path"]) / wl).read_text(encoding="utf-8")
print("ok")
'''
r = subprocess.run([sys.executable, "-c", code], cwd=app, capture_output=True, text=True, env=dict(os.environ, SAIA_API_KEY="k"))
assert r.returncode == 0 and r.stdout.strip().endswith("ok"), (r.stdout, r.stderr)
shutil.rmtree(work, ignore_errors=True)
print("과제 파일 이름 시험 통과")
