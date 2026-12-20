"""상시 과제 연결(앱 쪽): 상시 서버 주소와 키 저장(확인 뒤에만), 승인 대기 수, 이 PC 과제 잇기, 이은 과제의 대화 도구
(propose_change, add_backlog)와 안내, 관할 밖 결정의 거절, 서버 오류 문구."""
import json
import socket
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402
import saia_runner as R  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="saia-standing-"))
R.ROOT = tmp / "server"
k_admin = R.add_member("관리자", admin=True)
k_a = R.add_member("가람")
k_b = R.add_member("나래")
R.new_project("demo", name="시험 과제", purpose="시험", leads=["관리자"])
pj = R.load_project("demo")
pj["areas"] = {"소득": ["가람"]}
R.save_project("demo", pj)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
srv = R.ThreadingHTTPServer(("127.0.0.1", port), R.Api)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{port}"

saia.STANDING_FILE = tmp / "app" / "runtime" / "standing.json"
saia.PROJECTS_FILE = tmp / "app" / "projects.json"
saia.PROJECTS_FILE.parent.mkdir(parents=True)
saia.save_projects([{"id": "p1", "name": "PC 과제", "path": str(tmp / "p1")}, {"id": "c1", "name": "대화", "path": str(tmp), "kind": "chats"}])

# 1. 연결 전: 목록이 비고, 도구가 없다
assert saia.standing_state(force=True) == {"configured": False, "url": "", "projects": []}
try:
    saia.standing_call("/api/whoami")
    raise AssertionError("연결 전인데 불림")
except ValueError as e:
    assert "연결하지 않았습니다" in str(e)

# 2. 주소와 키: 틀리면 저장하지 않는다
for bad_url, bad_key, word in ((url, "saia_wrong", "키를 다시"), ("ftp://x", k_a, "http"), ("http://127.0.0.1:1", k_a, "닿지 않습니다")):
    try:
        saia.standing_save(bad_url, bad_key)
        raise AssertionError(bad_url)
    except ValueError as e:
        assert word in str(e), (word, str(e))
assert not saia.STANDING_FILE.exists()
assert saia.standing_save(url + "/", k_a) == {"ok": True, "name": "가람"}
saved = json.loads(saia.STANDING_FILE.read_text(encoding="utf-8"))
assert saved == {"url": url, "key": k_a}
assert saia.standing_save(url, "")["name"] == "가람"   # 키를 비우면 이미 넣은 키를 그대로 쓴다
st = saia.standing_state(force=True)
assert st["configured"] and st["name"] == "가람" and not st["admin"] and st["projects"][0]["id"] == "demo", st
print("연결: 확인한 주소와 키만 저장")


# 3. 대화 도구: 잇기 전에는 없고, 이으면 생긴다(대화를 연 뒤에 이어도 과제 목록에서 새로 읽는다)
class FakeChat:
    def __init__(self, project):
        self.project, self.refs, self.role, self.agent_id = project, [], "worker", "claude"

    def name(self):
        return "분석 대화"


chat = FakeChat({"id": "p1", "name": "PC 과제", "path": str(tmp / "p1")})
names = lambda: [t["name"] for t in saia.chat_tools(chat)]
assert "propose_change" not in names() and "상시 과제" not in saia.chat_instructions(chat)
saia.standing_link("p1", "demo")
assert saia.project_by_id("p1")["standing"] == "demo"
assert {"propose_change", "add_backlog"} <= set(names()) and "propose_change로 제안" in saia.chat_instructions(chat)
for bad in ("../x", "A b"):
    try:
        saia.standing_link("p1", bad)
        raise AssertionError(bad)
    except ValueError:
        pass
print("잇기: 이은 과제의 대화에 제안과 필요 목록 도구")

# 4. 에이전트가 제안과 필요 항목을 올린다: 관할자가 붙고, 올린 이에 대화 이름이 남는다
r = saia.mcp_handle(chat, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "propose_change", "arguments": {
    "title": "지표 갱신", "kind": "update", "area": "소득", "target": "tables/indicators.csv", "body": "## 바꾸려는 것\n- 1 → 2"}}})
text = r["result"]["content"][0]["text"]
assert not r["result"]["isError"] and "승인을 기다립니다" in text and "관할: 가람" in text, text
pid = text.split()[1].rstrip("을")
r = saia.mcp_handle(chat, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "add_backlog", "arguments": {"title": "연령별 표", "why": "다음 점검"}}})
assert "필요 목록에" in r["result"]["content"][0]["text"]
board = saia.standing_call("/api/projects/demo")
prop = [x for x in board["proposals"] if x["id"] == pid][0]
assert prop["owners"] == "가람" and prop["sent_by"] == "가람" and "분석 대화" in prop["by"] and prop["status"] == "pending", prop
assert board["backlog"][0]["title"] == "연령별 표" and board["backlog"][0]["summary"] == "다음 점검"
assert saia.standing_state(force=True)["projects"][0]["counts"] == {"pending": 1, "approved": 0, "backlog": 1}
print("대화 도구: 제안", pid, "과 필요 항목")

# 5. 결정: 관할 밖이면 한국어 거절, 관할자는 승인, 두 번째 결정은 막힌다
saia.standing_save(url, k_b)
try:
    saia.standing_call(f"/api/projects/demo/proposals/{pid}/decide", {"decision": "approve"})
    raise AssertionError("관할 밖인데 승인됨")
except ValueError as e:
    assert "관할자만" in str(e) and "가람" in str(e), str(e)
saia.standing_save(url, k_a)
assert saia.standing_call(f"/api/projects/demo/proposals/{pid}/decide", {"decision": "approve", "note": "확인"})["status"] == "approved"
try:
    saia.standing_call(f"/api/projects/demo/proposals/{pid}/decide", {"decision": "reject"})
    raise AssertionError("두 번 결정됨")
except ValueError as e:
    assert str(e) == "이미 결정한 제안입니다", str(e)
try:
    saia.standing_call("/api/projects/none")
    raise AssertionError("없는 과제")
except ValueError as e:
    assert "찾지 못했습니다" in str(e)
for bad in ("../x", ""):
    try:
        saia.standing_id(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
for bad in ("P-1", "X-20261220-001", "../P-20261220-001"):
    try:
        saia.standing_rec(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
print("결정: 관할 밖 거절, 승인, 두 번째 결정 거절")

# 6. 잇기를 끊으면 도구가 사라지고, 연결을 끊으면 도구도 상태도 비운다
saia.standing_link("p1", "")
assert "standing" not in saia.project_by_id("p1") and "propose_change" not in names()
saia.standing_link("p1", "demo")
saia.standing_save("")
assert not json.loads(saia.STANDING_FILE.read_text(encoding="utf-8")) and "propose_change" not in names()
assert saia.standing_state(force=True)["configured"] is False
srv.shutdown()
print("모든 시험 통과")
