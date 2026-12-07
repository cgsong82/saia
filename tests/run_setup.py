"""새 채팅 창 시험: 채팅마다 제목·역할·설정·참고 폴더를 정해 열기, 마지막 설정을 과제 기본값으로 남기기,
참고 폴더는 읽기만(고치기 허락은 SAIA가 거절, 직접 고치면 알림), 작업자도 같은 참고 폴더, 제목 바꾸기, 다시 켜도 유지."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-setup-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "보관"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18801, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "datasets", "knpm", "fiscalkr"],
    "agents": {"local": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]},
               "codex": {"cmd": [sys.executable, fake, "--config"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18801"
events = []
ref = work / "참고자료"
ref.mkdir()
(ref / "원자료.csv").write_text("a,b\n1,2\n", encoding="utf-8")


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


def sse():
    with urllib.request.urlopen(base + "/api/events", timeout=300) as r:
        for raw in r:
            line = raw.decode().strip()
            if line.startswith("data: "):
                e = json.loads(line[6:])
                events.append(e)
                if e["kind"] == "permission":   # 사람에게 온 허락 요청은 허락한다
                    threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()


def wait_for(pred, t=40):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in list(events) if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


def ask(cid, text):
    n = len(events)
    r = call("/api/chat/prompt", {"id": cid, "text": text})
    assert r.get("ok"), r
    wait_for(lambda e: e in events[n:] and e["chat"] == cid and e["kind"] == "turn_end", 60)
    time.sleep(0.3)
    return "".join(e["update"]["content"]["text"] for e in events[n:] if e["chat"] == cid and e["kind"] == "update"
                   and e["update"].get("sessionUpdate") == "agent_message_chunk")


def start_server():
    srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_API_KEY="k"),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:
            time.sleep(0.1)
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    return srv


srv = start_server()
try:
    p = call("/api/project/create", {"name": "새 채팅 시험", "grade": "공개", "purpose": "", "location": ""})
    proj = lambda: next(x for x in call("/api/state")["projects"] if x["id"] == p["id"])

    # 1) 잘못된 설정은 거절한다
    bad = [({"refs": [str(work / "없는 폴더")]}, "찾지 못했습니다"), ({"refs": ["상대/경로"]}, "찾지 못했습니다"),
           ({"refs": [p["path"]]}, "과제 폴더 안")]
    for setup, msg in bad:
        r = call("/api/chat/open", {"project": p["id"], "agent": "claude", "setup": setup})
        assert msg in r.get("error", ""), r
    q = call("/api/project/create", {"name": "비공개 시험", "grade": "비공개", "purpose": "", "location": ""})
    r = call("/api/chat/open", {"project": q["id"], "agent": "local", "setup": {"roles": {"review": "codex"}}})
    assert "로컬 모델만" in r.get("error", ""), r
    assert not [c for c in call("/api/state")["chats"]], "거절된 설정으로 채팅이 열림"
    print("잘못된 참고 폴더와 비공개 과제의 바깥 모델은 거절")

    # 2) 제목·역할 설정·참고 폴더를 정해 연다
    setup = {"title": "  시도별   1인가구 ", "roles": {"main": "claude", "worker": "local", "review": "codex"},
             "role_opts": {"review": {"model": "m-b", "effort": "high", "mode": "plan"}}, "refs": [str(ref)]}
    a = call("/api/chat/open", {"project": p["id"], "agent": "claude", "setup": setup})
    assert a["title"] == "시도별 1인가구" and a["custom_title"] and a["refs"] == [str(ref)], a
    op = wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "opened")
    assert op["custom"] and op["refs"] == [str(ref)] and op["team"]["roles"]["review"] == "codex", op
    wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "ready")
    pp = proj()
    assert pp["last_refs"] == [str(ref)] and pp["role_opts"]["review"]["values"] == {"model": "m-b", "effort": "high", "mode": "plan"}, pp
    print("새 채팅:", a["title"], "| 과제 기본값으로 남김:", pp["role_opts"]["review"]["values"])

    # 3) MCP 안내문에 참고 폴더 규칙이 들어간다
    ins = ask(a["id"], "규칙 보여")
    assert "참고 폴더" in ins and str(ref) in ins and "고치거나 지우지 않는다" in ins, ins
    print("안내문:", next(l for l in ins.splitlines() if "참고 폴더" in l)[:80])

    # 4) 참고 폴더 파일은 읽을 수 있고, 고치기 허락은 SAIA가 거절하며, 직접 고치면 메인에 알린다
    target = str(ref / "원자료.csv")
    ans = ask(a["id"], "참고 확인 " + target)
    assert "a,b" in ans and "거절됨" in ans, ans
    assert wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "ref_block")["path"] == target
    assert wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "ref_touch")["path"] == target
    assert not any(e["kind"] == "permission" and e["chat"] == a["id"] for e in events), "참고 폴더 허락이 사람에게 감"
    assert (ref / "원자료.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"
    print("참고 폴더:", ans)
    other = work / "다른폴더"
    other.mkdir()
    (other / "x.txt").write_text("비밀", encoding="utf-8")
    ans = ask(a["id"], "참고 확인 " + str(other / "x.txt"))
    assert "읽기 실패" in ans, ans
    print("참고 폴더가 아닌 밖의 폴더는 읽기 거절")

    # 5) 작업자는 메인의 참고 폴더와 이 채팅에서 고른 검토 설정을 쓴다
    ask(a["id"], "검토 역할 맡겨")
    rv = wait_for(lambda e: e["kind"] == "opened" and e.get("parent") == a["id"] and e.get("role") == "review")
    assert rv["refs"] == [str(ref)] and rv["title"] == "Codex · 검토", rv
    vals = {o["id"]: o["value"] for o in [e for e in events if e["chat"] == rv["chat"] and e["kind"] == "options"][-1]["options"]}
    assert vals == {"model": "m-b", "effort": "high", "mode": "plan"}, vals
    print("검토 채팅: 참고 폴더 함께 씀, 고른 설정으로 켜짐", vals)

    # 6) 같은 모델로 제목 없이 하나 더 열면 이름에 번호를 붙이지 않는다(앞 채팅은 제목이 따로 있다)
    b = call("/api/chat/open", {"project": p["id"], "agent": "claude", "setup": {"roles": {"main": "claude"}}})
    assert b["title"] == "Claude" and not b["custom_title"] and b["refs"] == [], b
    assert proj()["last_refs"] == [], proj()
    assert proj()["role_opts"]["review"]["values"] == {"model": "m-b", "effort": "high", "mode": "plan"}   # 고르지 않은 역할 설정은 그대로
    wait_for(lambda e: e["chat"] == b["id"] and e["kind"] == "ready")

    # 7) 제목 바꾸기
    r = call("/api/chat/rename", {"id": b["id"], "title": "   "})
    assert "제목" in r.get("error", ""), r
    r = call("/api/chat/rename", {"id": b["id"], "title": "검토용 채팅"})
    assert r["title"] == "검토용 채팅" and r["custom_title"], r
    assert wait_for(lambda e: e["chat"] == b["id"] and e["kind"] == "renamed")["title"] == "검토용 채팅"
    ask(b["id"], "안녕")
    print("제목 바꾸기:", r["title"])

    # 8) 다시 켜도 제목·참고 폴더·역할 설정이 그대로
    srv.terminate()
    srv.wait(5)
    events.clear()
    srv = start_server()
    chats = {c["id"]: c for c in call("/api/state")["chats"]}
    assert chats[a["id"]]["title"] == "시도별 1인가구" and chats[a["id"]]["refs"] == [str(ref)], chats.get(a["id"])
    assert chats[b["id"]]["title"] == "검토용 채팅" and chats[b["id"]]["custom_title"], chats.get(b["id"])
    assert chats[rv["chat"]]["refs"] == [str(ref)]
    ans = ask(a["id"], "참고 확인 " + target)
    assert "a,b" in ans and "거절됨" in ans, ans
    print("다시 켠 뒤:", chats[a["id"]]["title"], "/", chats[b["id"]]["title"], "| 참고 폴더 유지")

    # 9) 닫은 채팅 목록에도 바꾼 제목이 나온다
    call("/api/chat/close", {"id": b["id"]})
    wait_for(lambda e: e["chat"] == b["id"] and e["kind"] == "status" and e["status"] == "closed")
    item = next(x for x in call(f"/api/project/chats?id={p['id']}") if x["id"] == b["id"])
    assert item["custom_title"] == "검토용 채팅", item
    print("지난 채팅 목록:", item["custom_title"])
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
