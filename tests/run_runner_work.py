"""상시 서버의 일하는 부분: 관리 표 만들기, 제안에 실은 표 변경(미리 보기, 승인하면 반영, 실패), 승인 뒤 스크립트, 의견,
제안 거두기와 반영 표시, 호(단계, 고정), 정기 작업(스크립트, 원내 모델, 일정 계산, 일정에 따른 실행), 실행 기록, 최근 활동, HTTP API."""
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia_runner as R  # noqa: E402

root = Path(tempfile.mkdtemp(prefix="saia-work-"))
R.ROOT = root
k_lead = R.add_member("리드")
k_a = R.add_member("가람")
k_b = R.add_member("나래")
lead, a, b = R.member_by_key(k_lead), R.member_by_key(k_a), R.member_by_key(k_b)
R.new_project("demo", name="시험 과제", leads=["리드"])
R.save_settings("demo", lead, {"areas": {"소득": ["가람"], "돌봄": ["나래"]},
                               "issue_stages": [{"name": "진단", "area": "소득"}, {"name": "점검", "area": "돌봄"}, {"name": "종합", "area": ""}]})
d = root / "projects" / "demo"


def raises(fn, exc, word=""):
    try:
        fn()
    except exc as e:
        assert word in str(e), (word, str(e))
        return
    raise AssertionError(f"{exc.__name__} 없음")


# 1. 관리 표: 리드만 만들고, 열 설명과 키가 남는다
raises(lambda: R.create_table("demo", a, "ind", columns=["id"]), PermissionError)
raises(lambda: R.create_table("demo", lead, "ind", columns=[]), ValueError, "columns")
raises(lambda: R.create_table("demo", lead, "ind", columns=["x", "x"]), ValueError, "repeat")
raises(lambda: R.create_table("demo", lead, "ind", key="nope", columns=["x"]), ValueError, "key")
t = R.create_table("demo", lead, "ind", title="지표 표", key="지표", columns=["지표", "값", "기준"], area="소득",
                   description="반기 지표", notes={"값": "공표 값", "기준": "기준 시점"})
assert t["title"] == "지표 표" and t["key"] == "지표" and t["rows"] == 0 and t["area"] == "소득"
assert [c["note"] for c in t["columns"]] == ["", "공표 값", "기준 시점"], t["columns"]
assert (d / "tables/ind.csv").read_bytes().startswith(b"\xef\xbb\xbf")   # 엑셀이 한글로 여는 BOM
raises(lambda: R.create_table("demo", lead, "ind", columns=["a"]), ValueError, "exists")
print("관리 표 만들기")

# 2. 표 변경을 실은 제안: 검사, 미리 보기, 승인하면 반영되고 반영함이 된다
raises(lambda: R.normalize_patch("demo", {"table": "none", "upsert": [{"지표": "x"}]}), ValueError, "no such table")
raises(lambda: R.normalize_patch("demo", {"table": "ind", "upsert": [{"값": "1"}]}), ValueError, "key column")
raises(lambda: R.normalize_patch("demo", {"table": "ind", "upsert": [{"지표": "A", "모름": "1"}]}), ValueError, "unknown columns")
raises(lambda: R.normalize_patch("demo", {"table": "ind"}), ValueError, "nothing")
p1 = R.create_proposal("demo", "지표 A, B 넣기", "처음 값", "update", "", "", "", "가람",
                       patch={"table": "ind", "upsert": [{"지표": "A", "값": "10.2", "기준": "2024"}, {"지표": "B", "값": "3.1", "기준": "2024"}]})
assert p1["table"] == "ind" and p1["area"] == "소득" and p1["owners"] == "가람" and p1["target"] == "tables/ind.csv", p1
full = R.read_proposal("demo", p1["id"])
assert "saia-patch" not in full["body"] and full["body"] == "처음 값" and full["patch"]["table"] == "ind"
ch = full["preview"]["changes"]
assert [c["op"] for c in ch] == ["add", "add"] and {"col": "값", "old": "", "new": "10.2"} in ch[0]["cells"], ch
assert R.read_table("demo", "ind")["pending"] == [p1["id"]]
m = R.decide("demo", p1["id"], a, "approve")
assert m["status"] == "done" and "2 added" in m["result"], m
tab = R.read_table("demo", "ind")
assert tab["data"] == [["A", "10.2", "2024"], ["B", "3.1", "2024"]] and tab["pending"] == []
# 고치기, 지우기, 열 더하기를 한 번에
p2 = R.create_proposal("demo", "A 갱신, B 빼기", "", "update", "", "", "", "가람",
                       patch={"table": "ind", "upsert": [{"지표": "A", "값": "10.5", "기준": "2025", "비고": "잠정"}], "delete": ["B"], "add_columns": ["비고"]})
pv = R.read_proposal("demo", p2["id"])["preview"]
assert pv["added_columns"] == ["비고"] and [c["op"] for c in pv["changes"]] == ["update", "delete"], pv
assert {"col": "값", "old": "10.2", "new": "10.5"} in pv["changes"][0]["cells"]
m = R.decide("demo", p2["id"], lead, "approve", "확인")
assert m["status"] == "done" and "1 updated" in m["result"] and "1 deleted" in m["result"] and "1 column" in m["result"], m
assert R.read_table("demo", "ind")["header"] == ["지표", "값", "기준", "비고"]
assert R.read_table("demo", "ind")["data"] == [["A", "10.5", "2025", "잠정"]]
# 표가 바뀌어 더는 맞지 않으면 승인해도 반영 실패로 남는다
p3 = R.create_proposal("demo", "새 열 값", "", "update", "", "", "", "가람", patch={"table": "ind", "upsert": [{"지표": "C", "비고": "x"}]})
(d / "tables/ind.csv").write_text("\ufeff지표,값\nA,1\n", encoding="utf-8")
m = R.decide("demo", p3["id"], a, "approve")
assert m["status"] == "failed" and "could not change" in m["result"], m
print("표 변경: 미리 보기, 승인하면 반영, 맞지 않으면 반영 실패")

# 3. 승인 뒤 스크립트(apply): 성공은 반영함, 실패는 반영 실패, 없는 스크립트는 올릴 때 거절
(d / "jobs/ok.py").write_text("import os\nprint('적용', os.environ['SAIA_PROPOSAL'])\n", encoding="utf-8")
(d / "jobs/bad.sh").write_text("echo 실패 >&2\nexit 3\n", encoding="utf-8")
raises(lambda: R.create_proposal("demo", "x", "", apply="none.py"), ValueError, "no such script")
raises(lambda: R.create_proposal("demo", "x", "", apply="../x"), ValueError, "bad apply")
p4 = R.create_proposal("demo", "스크립트 반영", "", "improve", "소득", apply="ok.py", sent_by="가람")
p5 = R.create_proposal("demo", "실패할 반영", "", "improve", "소득", apply="bad.sh", sent_by="가람")
assert R.decide("demo", p4["id"], a, "approve")["running"]
R.decide("demo", p5["id"], a, "approve")
for _ in range(50):
    s4, s5 = R.read_proposal("demo", p4["id"])["meta"], R.read_proposal("demo", p5["id"])["meta"]
    if s4["status"] != "approved" and s5["status"] != "approved":
        break
    time.sleep(0.1)
assert s4["status"] == "done" and p4["id"] in s4["result"] and "running" not in s4, s4
assert s5["status"] == "failed" and "실패" in s5["result"], s5
print("승인 뒤 스크립트: 반영함과 반영 실패")

# 4. 의견, 거두기, 손으로 반영 표시
c = R.add_comment("demo", p4["id"], b, "  근거 자료도 붙여 주세요  ")
assert c["text"] == "근거 자료도 붙여 주세요" and c["by"] == "나래"
raises(lambda: R.add_comment("demo", p4["id"], b, " "), ValueError)
assert R.read_proposal("demo", p4["id"])["comments"][0]["by"] == "나래"
assert [x for x in R.list_records(d, "proposals") if x["id"] == p4["id"]][0]["comments"] == 1
p6 = R.create_proposal("demo", "거둘 제안", "", sent_by="가람")
raises(lambda: R.mark_proposal("demo", p6["id"], b, "withdrawn"), PermissionError)
assert R.mark_proposal("demo", p6["id"], a, "withdrawn")["status"] == "withdrawn"
p7 = R.create_proposal("demo", "손으로 할 일", "", "improve", "돌봄", sent_by="가람")
raises(lambda: R.mark_proposal("demo", p7["id"], b, "done"), ValueError, "approved")
R.decide("demo", p7["id"], b, "approve")
assert R.read_proposal("demo", p7["id"])["meta"]["status"] == "approved"
raises(lambda: R.mark_proposal("demo", p7["id"], a, "done"), PermissionError)
m = R.mark_proposal("demo", p7["id"], b, "done", "회의에서 반영")
assert m["status"] == "done" and m["finished_by"] == "나래" and m["result"] == "회의에서 반영"
print("의견, 거두기, 반영 표시")

# 5. 호: 리드가 열고, 단계는 그 영역 관할자가 고치며, 고정하면 표 사본이 남는다
raises(lambda: R.create_issue("demo", a, "2027-1", "봄호"), PermissionError)
raises(lambda: R.create_issue("demo", lead, "2027-1", "봄호", "2027/02/28"), ValueError, "YYYY")
iss = R.create_issue("demo", lead, "2027-1", "2027년 1호(봄호)", "2027-02-28", "2027-04-15")
assert [s["name"] for s in iss["stages"]] == ["진단", "점검", "종합"] and iss["status"] == "open"
R.create_issue("demo", lead, "2027-2", "2027년 2호(가을호)", "2027-09-25", "2027-10-20")
assert R.current_issue(R.list_issues("demo"))["id"] == "2027-1"
raises(lambda: R.update_issue("demo", b, "2027-1", {"stage": 0, "status": "doing"}), PermissionError)
assert R.update_issue("demo", a, "2027-1", {"stage": 0, "status": "done", "due": "2027-03-07"})["stages"][0]["status"] == "done"
raises(lambda: R.update_issue("demo", a, "2027-1", {"stage": 2, "status": "doing"}), PermissionError)   # 영역 없는 단계는 리드만
assert R.update_issue("demo", lead, "2027-1", {"stage": 2, "status": "doing"})["stages"][2]["status"] == "doing"
raises(lambda: R.update_issue("demo", a, "2027-1", {"publish": "2027-04-20"}), PermissionError)
raises(lambda: R.freeze_issue("demo", a, "2027-1"), PermissionError)
fz = R.freeze_issue("demo", lead, "2027-1")
assert fz["status"] == "frozen" and fz["tables"][0]["name"] == "ind" and (d / "issues/2027-1/ind.csv").is_file()
raises(lambda: R.freeze_issue("demo", lead, "2027-1"), ValueError, "already")
assert R.current_issue(R.list_issues("demo"))["id"] == "2027-2"
assert R.read_issue_table("demo", "2027-1", "ind")["data"] == [["A", "1"]]
if shutil.which("git"):
    assert "issue-2027-1" in subprocess.run(["git", "tag"], cwd=d, capture_output=True, text=True).stdout
print("호: 단계 관할, 고정과 표 사본")

# 6. 일정: 사람이 읽는 규칙에서 다음 실행 시각을 계산한다
T = datetime(2026, 12, 20, 16, 30, tzinfo=R.KST)   # 일요일
assert R.next_run("manual", T) is None and R.next_run("", T) is None
assert R.next_run("hourly", T) == datetime(2026, 12, 20, 17, 0, tzinfo=R.KST)
assert R.next_run("daily 07:00", T) == datetime(2026, 12, 21, 7, 0, tzinfo=R.KST)
assert R.next_run("daily 18:00", T) == datetime(2026, 12, 20, 18, 0, tzinfo=R.KST)
assert R.next_run("weekly mon 07:00", T) == datetime(2026, 12, 21, 7, 0, tzinfo=R.KST)
assert R.next_run("매주 일 07:00", T) == datetime(2026, 12, 27, 7, 0, tzinfo=R.KST)
assert R.next_run("monthly 1 06:30", T) == datetime(2027, 1, 1, 6, 30, tzinfo=R.KST)
assert R.next_run("monthly 25 06:30", T) == datetime(2026, 12, 25, 6, 30, tzinfo=R.KST)
for bad in ("weekly xyz 07:00", "monthly 31 07:00", "every day"):
    raises(lambda: R.parse_every(bad), ValueError)
print("일정 계산")

# 7. 스크립트 작업: inbox에 둔 제안과 필요 항목이 실행 기록에 남는다
R.save_settings("demo", lead, {})
(d / "tables/ind.csv").write_text("\ufeff지표,값\nA,1\n", encoding="utf-8")
(d / "jobs/watch.py").write_text(
    "import os, pathlib\n"
    "p = pathlib.Path(os.environ['SAIA_INBOX_PROPOSALS'])\n"
    "p.joinpath('a.md').write_text('---\\ntitle: A 값 갱신\\nkind: update\\nby: 공표 확인\\n---\\n\\n근거\\n\\n```saia-patch\\n"
    "{\"table\": \"ind\", \"upsert\": [{\"지표\": \"A\", \"값\": \"2\"}]}\\n```\\n', encoding='utf-8')\n"
    "pathlib.Path(os.environ['SAIA_INBOX_BACKLOG']).joinpath('b.md').write_text('B 자료 필요\\n공표 전\\n', encoding='utf-8')\n"
    "print('확인 끝', os.environ['SAIA_JOB'])\n", encoding="utf-8")
(d / "jobs/watch.md").write_text("---\ntitle: 공표 확인\nevery: weekly mon 07:00\nkind: script\nrun: watch.py\narea: 소득\n---\n\n공표 표를 확인한다.\n", encoding="utf-8")
(d / "jobs/broken.md").write_text("---\ntitle: 잘못된 일정\nevery: sometimes\nrun: watch.py\n---\n", encoding="utf-8")
jobs = {j["id"]: j for j in R.list_jobs("demo")}
assert jobs["watch"]["every"] == "weekly mon 07:00" and jobs["watch"]["enabled"] and not jobs["watch"]["error"]
assert jobs["broken"]["error"]
raises(lambda: R.start_job("demo", "watch", b), PermissionError)
rec = R.run_job("demo", "watch", "가람")
assert rec["status"] == "ok" and "확인 끝 watch" in rec["log"] and len(rec["created"]) == 2, rec
newp = R.read_proposal("demo", [x for x in rec["created"] if x.startswith("P-")][0])
assert newp["meta"]["table"] == "ind" and newp["meta"]["by"] == "공표 확인" and newp["preview"]["changes"][0]["cells"] == [{"col": "값", "old": "1", "new": "2"}]
st = {j["id"]: j for j in R.list_jobs("demo")}["watch"]
assert st["last_status"] == "ok" and st["next"].endswith("07:00") and st["last_run"] == rec["id"]
assert R.list_runs("demo", "watch")[0]["id"] == rec["id"] and R.read_run("demo", rec["id"])["created"] == rec["created"]
(d / "jobs/fail.md").write_text("---\ntitle: 없는 스크립트\nrun: nothing.py\n---\n", encoding="utf-8")
assert R.run_job("demo", "fail")["status"] == "error"
print("스크립트 작업: 제안과 필요 항목, 실행 기록, 다음 실행")


# 8. 원내 모델 작업: 표와 열린 항목을 함께 보내고, 답의 JSON으로 제안과 필요 항목을 올린다
class FakeLLM(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *x):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeLLM.seen.append((self.headers.get("Authorization"), body))
        ans = {"proposals": [{"title": "A를 3으로", "kind": "update", "body": "보도자료 확인",
                              "patch": {"table": "ind", "upsert": [{"지표": "A", "값": "3"}]}},
                             {"title": "모르는 열", "patch": {"table": "ind", "upsert": [{"지표": "A", "없음": "1"}]}}],
               "backlog": [{"title": "C 지표 정의 필요", "why": "봄호 전"}], "note": "표 A를 확인함"}
        data = json.dumps({"choices": [{"message": {"content": "```json\n" + json.dumps(ans, ensure_ascii=False) + "\n```"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


lp = free_port()
llm = ThreadingHTTPServer(("127.0.0.1", lp), FakeLLM)
threading.Thread(target=llm.serve_forever, daemon=True).start()
(d / "jobs/model.md").write_text("---\ntitle: 원내 모델 점검\nevery: daily 07:00\nkind: llm\ntables: ind\narea: 소득\n---\n\n지표 표를 보고 갱신할 값을 제안하라.\n", encoding="utf-8")
assert R.run_job("demo", "model")["status"] == "error"   # 모델 주소가 없으면 기록만 남긴다
(root / "runner.json").write_text(json.dumps({"llm": {"base_url": f"http://127.0.0.1:{lp}/v1", "model": "local-model", "api_key_env": "T_KEY"}}), encoding="utf-8")
import os  # noqa: E402
os.environ["T_KEY"] = "secret"
rec = R.run_job("demo", "model", "리드")
assert rec["status"] == "ok" and len(rec["created"]) == 2 and "모르는 열" in rec["log"] and "표 A를 확인함" in rec["log"], rec
auth, sent = FakeLLM.seen[-1]
user = sent["messages"][1]["content"]
assert auth == "Bearer secret" and sent["model"] == "local-model" and "지표 표를 보고" in user and "A,1" in user and "A 값 갱신" in user, user[:500]
mp = R.read_proposal("demo", [x for x in rec["created"] if x.startswith("P-")][0])
assert mp["meta"]["sent_by"] == "job:model" and mp["meta"]["by"] == "원내 모델 점검" and mp["meta"]["area"] == "소득"
print("원내 모델 작업: 표와 열린 항목을 보내고 답으로 제안과 필요 항목")

# 9. 일정에 따른 실행: 처음 본 작업은 다음 시각만 정하고, 때가 되면 실행한다
for f in ("model.md", "broken.md", "fail.md"):
    (d / "jobs" / f).unlink()
state = R.load_state(d)
state.pop("watch", None)
R.save_state(d, state)
assert R.schedule_tick(datetime(2026, 12, 20, 16, 30, tzinfo=R.KST)) == []
assert R.load_state(d)["watch"]["next"] == "2026-12-21 07:00"
assert R.schedule_tick(datetime(2026, 12, 21, 6, 59, tzinfo=R.KST)) == []
assert R.schedule_tick(datetime(2026, 12, 21, 7, 1, tzinfo=R.KST)) == [("demo", "watch")]
for _ in range(100):
    if ("demo", "watch") not in R.RUNNING and R.list_runs("demo", "watch")[0]["by"] == "schedule":
        break
    time.sleep(0.1)
assert R.list_runs("demo", "watch")[0]["by"] == "schedule"
(d / "jobs/watch.md").write_text((d / "jobs/watch.md").read_text(encoding="utf-8").replace("area: 소득", "area: 소득\nenabled: no"), encoding="utf-8")
R.schedule_tick()
assert R.load_state(d)["watch"]["next"] == ""
print("일정에 따른 실행과 끄기")

# 10. 최근 활동과 HTTP API
kinds = {e["kind"] for e in R.activity("demo", 200)}
assert {"proposed", "approved", "done", "failed", "withdrawn", "backlog", "issue_opened", "issue_frozen", "job_ok"} <= kinds, kinds
sp = free_port()
srv = R.ThreadingHTTPServer(("127.0.0.1", sp), R.Api)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def call(path, key, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{sp}{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


code, bd = call("/api/projects/demo", k_a)
assert code == 200 and bd["issue"]["id"] == "2027-2" and bd["tables"][0]["name"] == "ind" and bd["jobs"][0]["id"] == "watch"
assert {m["name"] for m in bd["members"]} == {"리드", "가람", "나래"} and "key_sha256" not in json.dumps(bd)
assert bd["activity"] and bd["version"] == R.VERSION
code, pj = call("/api/projects", k_a)
assert pj["projects"][0]["mine"] >= 1 and pj["projects"][0]["counts"]["pending"] >= 1, pj
assert call("/api/members", k_b)[1]["members"][0]["name"] == "리드"
code, pv = call("/api/projects/demo/tables/ind/preview", k_b, {"upsert": [{"지표": "A", "값": "9"}]})
assert code == 200 and pv["changes"][0]["cells"] == [{"col": "값", "old": "1", "new": "9"}], pv
assert call("/api/projects/demo/tables/ind/preview", k_b, {"upsert": [{"없음": "9"}]})[0] == 400
code, np_ = call("/api/projects/demo/proposals", k_b, {"title": "A를 9로", "patch": {"table": "ind", "upsert": [{"지표": "A", "값": "9"}]}})
assert code == 200 and np_["table"] == "ind" and np_["owners"] == "가람" and np_["area"] == "소득", np_   # 표의 영역과 관할자가 붙는다
assert call(f"/api/projects/demo/proposals/{np_['id']}/comments", k_a, {"text": "출처는?"})[1]["by"] == "가람"
code, full = call(f"/api/projects/demo/proposals/{np_['id']}", k_a)
assert full["comments"][0]["text"] == "출처는?" and full["preview"]["changes"][0]["op"] == "update"
assert call(f"/api/projects/demo/proposals/{np_['id']}/status", k_b, {"status": "withdrawn"})[1]["status"] == "withdrawn"
assert call("/api/projects/demo/tables", k_a, {"name": "t2", "columns": ["k"]})[0] == 403
code, t2 = call("/api/projects/demo/tables", k_lead, {"name": "t2", "title": "둘째 표", "columns": ["k", "v"]})
assert code == 200 and t2["key"] == "k"
assert call("/api/projects/demo/issues", k_lead, {"id": "2028-1", "name": "다음 봄호", "deadline": "2028-02-28"})[0] == 200
assert call("/api/projects/demo/issues/2027-2", k_a, {"stage": 0, "status": "doing"})[1]["stages"][0]["status"] == "doing"
assert call("/api/projects/demo/issues/2027-1/tables/ind", k_b)[1]["data"] == [["A", "1"]]
code, jl = call("/api/projects/demo/jobs", k_a)
assert jl["jobs"][0]["id"] == "watch" and jl["llm"] is True
assert call("/api/projects/demo/jobs/watch/run", k_b, {})[0] == 403
assert call("/api/projects/demo/jobs/watch/run", k_a, {})[1]["ok"]
for _ in range(100):
    if ("demo", "watch") not in R.RUNNING:
        break
    time.sleep(0.1)
code, runs = call("/api/projects/demo/runs?job=watch", k_a)
assert runs["runs"][0]["by"] == "가람", runs["runs"][0]
assert call(f"/api/projects/demo/runs/{runs['runs'][0]['id']}", k_a)[1]["job"] == "watch"
assert call("/api/projects/demo/runs/../x", k_a)[0] in (400, 404)
assert call("/api/projects/demo/activity", k_a)[1]["activity"]
assert call("/api/projects/demo/settings", k_lead, {"leads": ["가람"]})[0] == 400   # 자기를 리드에서 빼지 못한다
srv.shutdown()
llm.shutdown()
shutil.rmtree(root, ignore_errors=True)
print("최근 활동과 HTTP API")
print("모든 시험 통과")
