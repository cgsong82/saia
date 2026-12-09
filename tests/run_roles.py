"""과제 역할 시험: 메인이 ask_role로 작업자 대화를 열어 맡기기, 다시 쓰기, 검토는 새 세션, 횟수 상한,
작업자의 재위임 금지, 목록에서 작업자 빼기, 작업기록 도구, 같은 파일 알림, 닫기·지우기·되살리기, 다시 켜기, 비공개 과제."""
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
work = Path(tempfile.mkdtemp(prefix="saia-roles-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "보관"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18799, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"),
    "local_model": {"name": "DeepSeek", "base_url": "http://127.0.0.1:9/api", "model": "test-model"}, "gate_url": "http://127.0.0.1:9", "gates": ["stats", "data", "docs", "budget"],
    "agents": {"local": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]},
               "codex": {"cmd": [sys.executable, fake, "--config"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18799"
events = []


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
                if e["kind"] == "permission":   # 허락 요청은 사람이 허락했다고 친다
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
    p = call("/api/project/create", {"name": "역할 시험", "grade": "공개", "purpose": "", "location": ""})
    st = call("/api/state")
    roles = next(x for x in st["projects"] if x["id"] == p["id"])["roles"]
    assert roles == {"main": "claude", "worker": "local", "review": "codex"}, roles
    print("기본 역할:", roles)

    a = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    assert a["role"] == "main" and not a["parent"], a
    wait_for(lambda e: e["chat"] == a["id"] and e["kind"] == "ready")

    # 1) 내부 작업을 맡기면 SAIA가 작업자 대화를 열고 답을 돌려준다
    ans = ask(a["id"], "내부 작업 역할 맡겨")
    op = wait_for(lambda e: e["kind"] == "opened" and e.get("parent") == a["id"] and e.get("role") == "worker")
    w = op["chat"]
    assert op["title"] == "DeepSeek · 내부 작업" and op["agent"] == "local", op
    assert "DeepSeek · 내부 작업 대화의 답" in ans and "1,737,745" in ans, ans
    got = [e for e in events if e["chat"] == w and e["kind"] == "user"][-1]
    assert got["meta"]["by_agent"] and got["meta"]["role"] == "worker" and "[내부 작업 안내]" in got["text"], got
    sent = [e for e in events if e["chat"] == a["id"] and e["kind"] == "relay_sent"][-1]
    assert sent["to_id"] == w and sent["role"] == "worker", sent
    print("내부 작업 맡기기:", ans[:60], "…")

    # 2) 다시 맡기면 같은 작업자 대화를 다시 쓴다
    n_open = len([e for e in events if e["kind"] == "opened"])
    ans = ask(a["id"], "내부 작업 역할 맡겨")
    assert "대화의 답" in ans and len([e for e in events if e["kind"] == "opened"]) == n_open, ans
    print("같은 작업자 다시 쓰기: 새 대화를 열지 않음")

    # 2-1) 검토 역할의 모델·추론 수준·모드를 과제에서 고른다
    r = call("/api/project/roles", {"id": p["id"], "opts": {"review": {"model": "m-b", "effort": "high", "mode": "plan"}}})
    assert r["role_opts"]["review"] == {"agent": "codex", "values": {"model": "m-b", "effort": "high", "mode": "plan"}}, r
    last_opts = lambda cid: {o["id"]: o["value"] for o in [e for e in events if e["chat"] == cid and e["kind"] == "options"][-1]["options"]}

    # 3) 검토: 처음엔 새로 열고, 다음 검토는 같은 대화에서 새 세션으로 시작한다
    ans = ask(a["id"], "검토 역할 맡겨")
    rv = wait_for(lambda e: e["kind"] == "opened" and e.get("parent") == a["id"] and e.get("role") == "review")["chat"]
    assert "Codex · 검토 대화의 답" in ans, ans
    assert "[검토 안내]" in [e for e in events if e["chat"] == rv and e["kind"] == "user"][-1]["text"]
    ans = ask(a["id"], "검토 역할 맡겨")
    assert "대화의 답" in ans, ans
    assert any(e["chat"] == rv and e["kind"] == "ready" and "새 검토" in (e.get("note") or "") for e in events)
    print("검토: 두 번째 검토는 새 세션에서 시작")
    assert last_opts(rv) == {"model": "m-b", "effort": "high", "mode": "plan"}, last_opts(rv)
    print("검토 대화가 과제에서 고른 모델·추론 수준·모드로 켜지고, 새 세션에서도 유지됨")

    # 4) 사람 질문 하나에 검토는 한 번까지
    ans = ask(a["id"], "검토 역할 2번 맡겨")
    assert ans.count("대화의 답") == 1 and "횟수(1번)" in ans, ans
    print("검토 횟수 상한: 두 번째는 거절")

    # 5) 작업자 대화는 다른 작업자를 부를 수 없다
    ans = ask(w, "검토 역할 맡겨")
    assert "작업자 대화는 다른 작업자를 부를 수 없습니다" in ans, ans
    print("작업자의 재위임 금지")

    # 6) list_chats·send_to_chat에는 작업자 대화가 나오지 않는다
    b = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == b["id"] and e["kind"] == "ready")
    ans = ask(a["id"], "맡겨")
    assert "Claude 2 대화의 답" in ans, ans
    print("다른 메인에게만 send_to_chat")

    # 7) 같은 파일을 다른 메인이 고치면 두 대화에 알린다(자기 작업자와는 알리지 않는다)
    cf = wait_for(lambda e: e["kind"] == "conflict" and e["chat"] == a["id"])
    assert cf["path"] == "results/test.md" and cf["other_id"] == b["id"], cf
    assert cf["by"] in ("DeepSeek · 내부 작업", "Codex · 검토"), cf   # A의 작업자가 고친 파일을 B도 고쳤다
    assert not any(e["kind"] == "conflict" and e["chat"] == a["id"] and e.get("other_id") in (w, rv) for e in events)
    print("같은 파일 알림:", cf["path"], "←", cf["other"])

    # 8) 작업기록 도구: 두 대화가 동시에 남겨도 두 줄 모두 남는다
    th = [threading.Thread(target=ask, args=(x, "기록 남겨")) for x in (a["id"], b["id"])]
    [t.start() for t in th]
    [t.join() for t in th]
    log_text = (Path(p["path"]) / "worklog.md").read_text(encoding="utf-8")
    rows = [l for l in log_text.splitlines() if "시험 작업" in l]
    assert len(rows) == 2 and all(l.startswith("| 20") and "| Claude" in l and "results/test.md" in l for l in rows), log_text
    print("작업기록 두 줄:", rows[0][:50], "…")

    # 9) 역할 바꾸기, 비공개 과제
    r = call("/api/project/roles", {"id": p["id"], "roles": {"review": "claude"}})
    assert r["roles"]["review"] == "claude" and "review" not in r.get("role_opts", {}), r   # 맡은 에이전트가 바뀌면 고른 설정은 버린다
    q = call("/api/project/create", {"name": "비공개 시험", "grade": "비공개", "purpose": "", "location": ""})
    r = call("/api/project/roles", {"id": q["id"], "roles": {"review": "codex"}})
    assert "로컬 모델만" in r.get("error", ""), r
    sq = next(x for x in call("/api/state")["projects"] if x["id"] == q["id"])
    assert set(sq["roles"].values()) == {"local"}, sq
    print("역할 바꾸기와 비공개 과제 확인")

    # 10) 다시 켜면 작업자 대화의 역할과 메인이 그대로다
    srv.terminate()
    srv.wait(5)
    events.clear()
    srv = start_server()
    chats = {c["id"]: c for c in call("/api/state")["chats"]}
    assert chats[w]["role"] == "worker" and chats[w]["parent"] == a["id"], chats.get(w)
    assert chats[rv]["role"] == "review" and chats[rv]["parent"] == a["id"]
    print("다시 켠 뒤에도 작업자와 메인의 관계 유지")

    # 11) 메인을 닫으면 작업자도 닫히고, 지우면 함께 옮겨지고, 되살리면 함께 돌아온다
    call("/api/chat/close", {"id": a["id"]})
    wait_for(lambda e: e["chat"] == w and e["kind"] == "status" and e["status"] == "closed")
    wait_for(lambda e: e["chat"] == rv and e["kind"] == "status" and e["status"] == "closed")
    r = call("/api/chat/delete", {"project": p["id"], "id": a["id"]})
    trash = Path(p["path"]) / ".saia" / "chats" / "지운 채팅"
    names = [f.name for f in trash.glob("*.jsonl")]
    assert any(w in x for x in names) and any(rv in x for x in names) and any(a["id"] in x for x in names), names
    main_file = next(x for x in names if a["id"] in x)
    call("/api/chat/restore", {"project": p["id"], "file": main_file})
    back = [f.name for f in (Path(p["path"]) / ".saia" / "chats").glob("*.jsonl")]
    assert any(w in x for x in back) and any(rv in x for x in back), back
    print("닫기·지우기·되살리기를 메인과 작업자가 함께 함")
    print("모든 시험 통과")
finally:
    srv.terminate()
    shutil.rmtree(work, ignore_errors=True)
