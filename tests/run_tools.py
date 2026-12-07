"""내 도구(개인 스킬) 설치·에이전트 고르기·빼기 시험. 폴더로 설치, 스킬 파일(.skill)로 설치, 함께 쓰는 폴더 보호, 경로 공격 거절."""
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-tools-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__"))
gem = work / "gemini-skills"
(app / "saia.json").write_text(json.dumps({
    "port": 18801, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"gemini": {"skills_dir": str(gem)}}}), encoding="utf-8")
base = "http://127.0.0.1:18801"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(json.loads(e.read().decode())["error"]) from None


def fails(path, body, word):
    try:
        call(path, body)
    except RuntimeError as e:
        assert word in str(e), e
        return str(e)
    raise AssertionError("거절되어야 함")


rt = app / "runtime"
claude, codex, ds = rt / "claude-home" / "skills", rt / "codex-home" / "skills", rt / "opencode-home" / "skills"
# 폴더로 된 스킬
src = work / "내스킬" / "hwpx-test"
(src / "scripts").mkdir(parents=True)
(src / "SKILL.md").write_text("---\r\nname: hwpx-test\r\ndescription: >\r\n  한글 문서를 만든다.\r\n  두 줄 설명.\r\n---\r\n# 본문\r\n", encoding="utf-8",
                             newline="")   # Windows에서도 줄바꿈을 그대로 쓴다(\r\r\n이 되지 않게)
(src / "scripts" / "a.py").write_text("print(1)", encoding="utf-8")
# 스킬 파일(.skill): 맨 위에 폴더 하나
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("pptx-test/SKILL.md", '---\nname: "pptx-test"\ndescription: "발표자료를 만든다"\n---\n본문')
    z.writestr("pptx-test/assets/t.pptx", b"x" * 10)
skill_file = "data:application/octet-stream;base64," + base64.b64encode(buf.getvalue()).decode()
bad = io.BytesIO()
with zipfile.ZipFile(bad, "w") as z:
    z.writestr("../../evil/SKILL.md", "---\nname: evil\n---")
(gem / "외부스킬").mkdir(parents=True)   # SAIA 밖에서 Antigravity에 깐 스킬
(gem / "외부스킬" / "SKILL.md").write_text("원래 것", encoding="utf-8")

r = subprocess.run([sys.executable, "-c", "import saia; print(saia.agent_env('local')['OPENCODE_CONFIG_DIR'])"], cwd=app, capture_output=True, text=True)
assert r.stdout.strip() == str(rt / "opencode-home"), r
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"))
try:
    for _ in range(60):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)
    st = call("/api/tools")
    assert [a["id"] for a in st["agents"]] == ["claude", "codex", "local", "gemini"] and st["agents"][3]["shared"], st["agents"]
    assert [c["name"] for c in st["common"]][0] == "saia-synthpop" and st["mine"] == []
    t = call("/api/tools/add", {"path": str(src), "agents": ["claude", "codex", "local"]})
    assert t["name"] == "hwpx-test" and t["description"] == "한글 문서를 만든다. 두 줄 설명.", t
    for d in (claude, codex, ds):
        assert (d / "hwpx-test" / "scripts" / "a.py").exists(), d
    assert not (gem / "hwpx-test").exists()
    print("폴더로 설치: Claude·Codex·DeepSeek 스킬 폴더에 깔림, 설명:", t["description"])
    t = call("/api/tools/add", {"file_name": "pptx-test.skill", "data": skill_file, "agents": ["local", "gemini"]})
    assert (gem / "pptx-test" / "assets" / "t.pptx").exists() and (ds / "pptx-test" / "SKILL.md").exists() and not (claude / "pptx-test").exists()
    print("스킬 파일로 설치: DeepSeek·Gemini에 깔림")
    zip2 = io.BytesIO()
    with zipfile.ZipFile(zip2, "w") as z:
        z.writestr("SKILL.md", "---\nname: 외부스킬\ndescription: 같은 이름\n---")
    print("함께 쓰는 폴더 보호:", fails("/api/tools/add", {"file_name": "x.skill", "data": base64.b64encode(zip2.getvalue()).decode(), "agents": ["gemini"]}, "덮어쓰지 않습니다"))
    assert (gem / "외부스킬" / "SKILL.md").read_text(encoding="utf-8") == "원래 것"
    print("경로 공격:", fails("/api/tools/add", {"file_name": "e.skill", "data": base64.b64encode(bad.getvalue()).decode(), "agents": ["claude"]}, "경로"))
    print("스킬 아님:", fails("/api/tools/add", {"path": str(work), "agents": ["claude"]}, "SKILL.md"))
    print("에이전트 없음:", fails("/api/tools/add", {"path": str(src), "agents": []}, "에이전트"))
    call("/api/tools/agents", {"name": "hwpx-test", "agents": ["claude"]})
    assert (claude / "hwpx-test").exists() and not (codex / "hwpx-test").exists() and not (ds / "hwpx-test").exists()
    shutil.rmtree(claude / "hwpx-test")
    mine = {x["name"]: x for x in call("/api/tools")["mine"]}
    assert mine["hwpx-test"]["missing"] == ["claude"], mine
    call("/api/tools/agents", {"name": "hwpx-test", "agents": ["claude"]})
    assert (claude / "hwpx-test" / "SKILL.md").exists()
    print("에이전트 바꾸기: Claude만 남김, 사라진 폴더 다시 깔기")
    call("/api/tools/remove", {"name": "pptx-test"})
    assert not (gem / "pptx-test").exists() and not (ds / "pptx-test").exists() and not (rt / "tools" / "pptx-test").exists()
    assert (gem / "외부스킬").exists() and [x["name"] for x in call("/api/tools")["mine"]] == ["hwpx-test"]
    print("빼기: 깔았던 폴더만 지움, SAIA 밖 스킬은 그대로")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
