"""과제 파일 이름 시험: 화면 언어와 관계없이 과제 안의 파일과 폴더는 영어 이름(purpose.md, worklog.md, results, attachments,
.saia/conversation-log.md)을 쓴다. 규칙 파일과 기록의 내용은 과제를 만든 화면의 언어로 쓴다."""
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
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json", "profile", ".git"))
(app / "saia.json").write_text(json.dumps({
    "port": 18911, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "agents": {"claude": {"cmd": [sys.executable, str(SRC / "tests" / "fake_agent.py")]}}}), encoding="utf-8")
base = "http://127.0.0.1:18911"
NAMES = {"purpose.md", "worklog.md", "results", "CLAUDE.md", "AGENTS.md"}


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k", SAIA_NO_PROBE="1"))
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)

    for lang, name, rule in (("ko", "연금 분석", "`purpose.md`(과제 목적)"), ("en", "Pension study", "`purpose.md`")):
        p = call("/api/project/create", {"name": name, "grade": "공개", "purpose": "check", "location": "", "lang": lang})
        f = Path(p["path"])
        names = {x.name for x in f.iterdir()}
        assert NAMES <= names and not ({"목적.md", "작업기록.md", "결과"} & names), (lang, names)
        rules = (f / "CLAUDE.md").read_text(encoding="utf-8")
        assert rule in rules and "`results\\`" in rules and "`worklog.md`" in rules and "목적.md" not in rules, rules
        assert ("This folder is" in rules) == (lang == "en"), rules[:80]   # 내용은 화면 언어로
        assert "purpose.md" in (f / "worklog.md").read_text(encoding="utf-8")   # 처음 줄의 만든 파일 목록
        up = call("/api/project/upload", {"id": p["id"], "name": "chart.png", "data": base64.b64encode(b"x").decode()})
        assert up["path"].startswith("attachments/"), up
        (f / "results" / "20261207_table.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        arts = call("/api/project/artifacts?id=" + p["id"])
        assert [x["path"] for x in arts["results"]] == ["results/20261207_table.csv"], arts
        assert [x["path"] for x in arts["attachments"]] == [up["path"]], arts
        assert {x["path"] for x in arts["records"]} == {"worklog.md", "purpose.md"}, arts["records"]
        assert not arts["others"], arts["others"]

    # 이미 있는 폴더: 들어 있는 파일은 그대로 두고, 없는 규칙 파일과 기록 파일만 영어 이름으로 넣는다
    old = work / "old"
    old.mkdir()
    (old / "메모.txt").write_text("손대지 말 것", encoding="utf-8")
    (old / "CLAUDE.md").write_text("# 원래 규칙", encoding="utf-8")
    call("/api/project/add", {"name": "", "path": str(old), "grade": "공개", "lang": "ko"})
    assert (old / "CLAUDE.md").read_text(encoding="utf-8") == "# 원래 규칙" and (old / "purpose.md").exists() and (old / "results").is_dir()
    assert not (old / "목적.md").exists()
finally:
    srv.terminate()
    srv.wait(10)

# 대화기록과 작업기록 도구(서버 함수를 직접 부른다): 파일 이름은 영어, 머리글은 과제를 만든 화면의 언어
code = r'''
from pathlib import Path
import saia
ps = {p["name"]: p for p in saia.load_projects()}
class Caller:
    agent_id = "claude"
    def __init__(self, p): self.project = p
    def model_name(self): return ""
for name, head, done in (("Pension study", "# Conversation log", "Added one line"), ("연금 분석", "# 대화기록", "작업기록에 한 줄")):
    p = ps[name]
    saia.talk_log(p, "Codex → Claude", "hello")
    assert (Path(p["path"]) / saia.STATE / "conversation-log.md").read_text(encoding="utf-8").startswith(head)
    out = saia.tool_add_worklog(Caller(p), {"did": "made a table", "files": "results/a.csv"})
    assert out.startswith(done), out
    assert "made a table" in (Path(p["path"]) / "worklog.md").read_text(encoding="utf-8")
print("ok")
'''
r = subprocess.run([sys.executable, "-c", code], cwd=app, capture_output=True, text=True, env=dict(os.environ, SAIA_API_KEY="k"))
assert r.returncode == 0 and r.stdout.strip().endswith("ok"), (r.stdout, r.stderr)
shutil.rmtree(work, ignore_errors=True)
print("과제 파일 이름 시험 통과")
