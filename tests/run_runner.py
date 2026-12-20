"""상시 서버(saia_runner.py): 과제 만들기, 사람별 키, 제안과 승인(관할), 결정 기록, 필요 목록, 서버 에이전트의 inbox 파일, 표 읽기, HTTP API, git 기록."""
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia_runner as R  # noqa: E402

root = Path(tempfile.mkdtemp(prefix="saia-runner-"))
R.ROOT = root

# 1. 사람과 키: 키는 한 번만 보이고 서버에는 해시만 남는다
k_song = R.add_member("Song", admin=True)
k_ryu = R.add_member("박서연")
k_lee = R.add_member("김하늘")
saved = (root / "members.json").read_text(encoding="utf-8")
assert k_song not in saved and R.key_hash(k_song) in saved
assert R.member_by_key(k_ryu)["name"] == "박서연" and R.member_by_key("saia_wrong") is None and R.member_by_key("") is None
print("사람별 키: 해시만 저장")

# 2. 과제: 폴더 구조와 설정
P = R.new_project("demo", name="시험 과제", purpose="시험", leads=["Song"])
d = root / "projects" / "demo"
for sub in ("proposals", "decisions", "backlog", "tables", "inbox/proposals", "inbox/backlog"):
    assert (d / sub).is_dir(), sub
for bad in ("Outlook", "../x", "a b", ""):
    try:
        R.new_project(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
data = R.load_project("demo")
data["areas"] = {"영역1": ["박서연"], "영역2": ["김하늘"]}
R.save_project("demo", data)
print("과제 폴더와 관할 설정")

# 3. 제안: 영역의 관할자가 붙고, 관할자(와 리드·관리자)만 결정한다
p1 = R.create_proposal("demo", "지표 A 갱신", "## 바꾸려는 것\n- 10.2 → 10.5\n", "update", "영역1",
                       "tables/indicators.csv", "공표 확인(DeepSeek)", "server")
assert p1["id"].startswith("P-") and p1["owners"] == "박서연" and p1["status"] == "pending" and p1["kind"] == "update"
p2 = R.create_proposal("demo", "지표 B 정의 바꾸기", "본문", "change", "영역2", "", "", "Song")
p3 = R.create_proposal("demo", "판정 규칙 개선", "본문", "weird-kind", "", "", "", "Song")
assert p2["id"] != p1["id"] and p3["kind"] == "other" and p3["owners"] == ""
lee, ryu, song = R.member_by_key(k_lee), R.member_by_key(k_ryu), R.member_by_key(k_song)
try:
    R.decide("demo", p1["id"], lee, "approve")
    raise AssertionError("관할 밖인데 승인됨")
except PermissionError as e:
    assert "박서연" in str(e)
m = R.decide("demo", p1["id"], ryu, "approve", "확인함")
assert m["status"] == "approved" and m["decided_by"] == "박서연" and m["note"] == "확인함"
try:
    R.decide("demo", p1["id"], ryu, "reject")
    raise AssertionError("두 번 결정됨")
except ValueError:
    pass
try:
    R.decide("demo", p3["id"], ryu, "approve")   # 관할 없음 → 리드(Song)만
    raise AssertionError("리드가 아닌데 승인됨")
except PermissionError as e:
    assert "Song" in str(e)
R.decide("demo", p2["id"], song, "reject", "다음에")   # 관리자는 언제나
decs = R.list_records(d, "decisions")
assert [x["decision"] for x in decs] == ["approved", "rejected"] and decs[1]["by"] == "Song" and decs[0]["proposal"] == p1["id"]
assert R.read_one("demo", "decisions", decs[1]["id"])["body"].strip() == "다음에"
assert R.set_status("demo", p1["id"], "done", "표 갱신")["status"] == "done"
print("제안: 관할자·리드·관리자만 결정, 결정 기록이 쌓임")

# 4. 필요 목록과 상태
b1 = R.add_backlog("demo", "  자료 C 확보 ", "다음 점검에 필요", "영역2", "", "김하늘")
assert b1["title"] == "자료 C 확보" and b1["status"] == "open" and b1["by"] == "김하늘"
assert R.backlog_status("demo", b1["id"], "done", lee)["status"] == "done"
assert R.counts("demo") == {"pending": 1, "approved": 0, "backlog": 0}
print("필요 목록: 보태기와 상태")

# 5. 서버 에이전트가 inbox에 둔 파일: 번호를 받고 제자리로, 읽을 수 없는 파일은 rejected로
(d / "inbox/proposals/a.md").write_text("---\ntitle: 지표 D 갱신\nkind: update\narea: 영역1\nby: 공표 확인\n---\n\n## 근거\nKOSIS\n", encoding="utf-8")
(d / "inbox/proposals/b.md").write_text("제목 없음", encoding="utf-8")
(d / "inbox/backlog/c.md").write_text("유형별 표 E 필요\n다음 판정에 씀\n", encoding="utf-8")
made = R.ingest_inbox("demo")
assert len(made) == 2 and not list((d / "inbox/proposals").glob("*.md")), made
assert (d / "inbox/rejected/b.md").is_file() and "title" in (d / "inbox/rejected/b.md.why.txt").read_text()
bl = [x for x in R.list_records(d, "backlog") if x["id"] in made][0]
assert bl["title"] == "유형별 표 E 필요" and bl["summary"] == "다음 판정에 씀", bl
pr = [x for x in R.list_records(d, "proposals") if x["id"] in made][0]
assert pr["owners"] == "박서연" and pr["by"] == "공표 확인" and pr["sent_by"] == "server"
print("inbox: 서버 에이전트의 제안과 필요 항목이 번호를 받음")

# 6. 표
(d / "tables/indicators.csv").write_text("지표,값,관할\n지표 A,10.5,박서연\n", encoding="utf-8")
t = R.read_table("demo", "indicators")
assert "지표 A" in t["csv"] and R.board("demo")["tables"][0]["rows"] == 1
for bad in ("../members", "a/b"):
    try:
        R.read_table("demo", bad)
        raise AssertionError(bad)
    except ValueError:
        pass
print("관리 표 읽기")

# 7. HTTP API: 키 없으면 401, 관할 밖 결정은 403, 없는 것은 404
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
srv = R.ThreadingHTTPServer(("127.0.0.1", port), R.Api)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def call(path, key=None, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers=dict({"Content-Type": "application/json"}, **({"Authorization": f"Bearer {key}"} if key else {})))
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


assert call("/api/health")[1]["version"] == R.VERSION
assert call("/api/projects")[0] == 401 and call("/api/projects", "saia_bad")[0] == 401
code, j = call("/api/whoami", k_ryu)
assert code == 200 and j["name"] == "박서연" and not j["admin"]
code, j = call("/api/projects", k_ryu)
assert j["projects"][0]["id"] == "demo" and j["projects"][0]["counts"]["pending"] == 2, j
code, j = call("/api/projects/demo/proposals", k_lee, {"title": "지표 F 추가", "body": "x", "kind": "change", "area": "영역2", "by": "Codex (김하늘)"})
assert code == 200 and j["sent_by"] == "김하늘" and j["by"] == "Codex (김하늘)" and j["owners"] == "김하늘"
pid_new = j["id"]
assert call(f"/api/projects/demo/proposals/{pid_new}/decide", k_ryu, {"decision": "approve"})[0] == 403
code, j = call(f"/api/projects/demo/proposals/{pid_new}/decide", k_lee, {"decision": "approve", "note": "좋음"})
assert code == 200 and j["status"] == "approved"
assert call(f"/api/projects/demo/proposals/{pid_new}", k_ryu)[1]["body"].strip() == "x"
code, j = call("/api/projects/demo", k_ryu)
assert {x["id"] for x in j["proposals"]} >= {p1["id"], pid_new} and j["decisions"][0]["proposal"] == pid_new and j["project"]["areas"]["영역2"] == ["김하늘"]
assert call("/api/projects/nope", k_ryu)[0] == 404 and call("/api/projects/demo/proposals/P-1", k_ryu)[0] == 400
assert call("/api/projects/demo/settings", k_ryu, {"leads": ["박서연"]})[0] == 403
code, j = call("/api/projects/demo/settings", k_song, {"areas": {"영역1": ["박서연", "Song"], " ": ["x"]}})
assert code == 200 and j["areas"] == {"영역1": ["박서연", "Song"]}, j
code, j = call("/api/projects/demo/backlog", k_ryu, {"title": "연령별 자료 G", "why": "구간 확인"})
assert code == 200 and j["sent_by"] == "박서연"
assert call(f"/api/projects/demo/backlog/{j['id']}", k_ryu, {"status": "dropped"})[1]["status"] == "dropped"
assert call("/api/projects/demo/tables/indicators", k_ryu)[1]["csv"].startswith("지표")
srv.shutdown()
print("HTTP API: 키, 관할, 없는 것, 설정")

# 8. git 기록: 사람 이름으로 한 줄씩
if shutil.which("git"):
    lines = subprocess.run(["git", "log", "--format=%an|%s"], cwd=d, capture_output=True, text=True).stdout.splitlines()
    assert any(x.startswith("박서연|") and "approved" in x for x in lines), lines[:5]
    assert any("settings changed" in x for x in lines)
    print("git 기록:", len(lines), "건")

shutil.rmtree(root, ignore_errors=True)
print("모든 시험 통과")
