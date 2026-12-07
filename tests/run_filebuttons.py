"""채팅의 파일 단추 시험.
- 차례 안에서 만든 파일에 단추를 붙인다(files).
- 파일을 고치지 않았어도 답이 경로나 이름으로 가리키는 과제 파일에 단추를 붙인다(named). 다시 시도한 답이 앞서 만든 파일을 가리킬 때도 같다.
  짧은 이름(8자 미만)은 경로가 함께 나올 때만 붙인다.
- 답을 마친 뒤 이어진 일에서 만든 파일에도, 그 일이 끝날 때 단추를 붙인다. 같은 차례에서 이미 붙인 파일은 다시 붙이지 않는다."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-filebtn-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", "projects.json", "runtime", "__pycache__", "saia.json"))
fake = str(SRC / "tests" / "fake_agent.py")
(app / "saia.json").write_text(json.dumps({
    "port": 18812, "work_root": str(work / "projects"), "api_key_file": str(work / "nokey.txt"), "late_quiet_seconds": 2,
    "agents": {"claude": {"cmd": [sys.executable, fake, "--late"]}}}), encoding="utf-8")
base = "http://127.0.0.1:18812"
events = []


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def wait_for(pred, t=30):
    end = time.time() + t
    while time.time() < end:
        hit = [e for e in events if pred(e)]
        if hit:
            return hit[-1]
        time.sleep(0.1)
    raise AssertionError("기다린 이벤트가 오지 않음")


def turn(cid, send):
    """글을 보내고(또는 다시 시도하고), 답 뒤에 이어진 일까지 끝나 쉬는 상태가 될 때까지 기다린 뒤 그 사이의 파일 단추를 돌려준다."""
    n = len(events)
    send()
    wait_for(lambda e: e in events[n:] and e["chat"] == cid and e["kind"] == "turn_end" and e.get("stop") == "late")
    wait_for(lambda e: e in events[n:] and e["chat"] == cid and e["kind"] == "status" and e["status"] == "idle"
             and any(x["kind"] == "turn_end" and x.get("stop") == "late" for x in events[n:events.index(e)]))
    return [e for e in events[n:] if e["chat"] == cid and e["kind"] == "artifacts"]


srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=dict(os.environ, SAIA_NO_UPDATE="1"))
try:
    for _ in range(80):
        try:
            call("/api/state")
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.1)

    def sse():
        with urllib.request.urlopen(base + "/api/events", timeout=120) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data: "):
                    e = json.loads(line[6:])
                    events.append(e)
                    if e["kind"] == "permission":
                        threading.Thread(target=call, args=("/api/chat/permission", {"id": e["chat"], "pid": e["pid"], "option": "a1"}), daemon=True).start()
    threading.Thread(target=sse, daemon=True).start()
    time.sleep(0.3)
    p = call("/api/project/create", {"name": "파일 단추", "grade": "공개", "purpose": "", "location": ""})
    c = call("/api/chat/open", {"project": p["id"], "agent": "claude"})
    wait_for(lambda e: e["chat"] == c["id"] and e["kind"] == "status" and e["status"] == "idle")

    # 1) 차례 안에서 만든 파일
    arts = turn(c["id"], lambda: call("/api/chat/prompt", {"id": c["id"], "text": "그림 만들어 줘"}))
    assert len(arts) == 1, arts   # 답 뒤에 이어진 일은 파일을 만들지 않았으므로 단추를 더 붙이지 않는다
    made = {f["path"] for f in arts[0]["files"]}
    assert made == {"results/chart.html", "results/test.md"} and not arts[0]["named"], arts[0]
    print("차례 안에서 만든 파일:", sorted(made))

    # 2) 고치지 않았지만 답이 가리키는 파일
    arts = turn(c["id"], lambda: call("/api/chat/prompt", {"id": c["id"], "text": "파일 알려줘"}))
    assert len(arts) == 1 and not arts[0]["files"], arts
    assert [f["path"] for f in arts[0]["named"]] == ["results/chart.html"], arts[0]["named"]   # test.md는 이름이 짧고 경로가 없어 붙이지 않는다
    print("답이 가리키는 파일: results/chart.html (짧은 이름 test.md는 경로 없이 나와 붙이지 않음)")

    # 3) 다시 시도한 답이 앞서 만든 파일을 가리킬 때
    arts = turn(c["id"], lambda: call("/api/chat/retry", {"id": c["id"], "at": 1}))
    assert any(e["kind"] == "branch" for e in events if e["chat"] == c["id"]), "다시 시도가 기록되지 않음"
    assert len(arts) == 1 and [f["path"] for f in arts[0]["named"]] == ["results/chart.html"], arts
    print("다시 시도한 답에도 앞서 만든 파일의 단추가 붙음")

    # 4) 답을 마친 뒤 이어진 일에서 만든 파일
    arts = turn(c["id"], lambda: call("/api/chat/prompt", {"id": c["id"], "text": "늦은 파일 만들어"}))
    assert len(arts) == 2, arts
    assert [f["path"] for f in arts[0]["files"]] == ["results/test.md"], arts[0]
    assert [f["path"] for f in arts[1]["files"]] == ["results/검증_결과.md"] and not arts[1]["named"], arts[1]
    print("답 뒤에 이어진 일에서 만든 파일: results/검증_결과.md (이미 붙인 test.md는 다시 붙이지 않음)")

    # 5) 지난 채팅으로 다시 열어도 단추가 남는다
    evs = call(f"/api/chat/events?id={c['id']}")
    assert sum(1 for e in evs if e["kind"] == "artifacts") == 5, [e for e in evs if e["kind"] == "artifacts"]
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None
    if sync_playwright:   # 화면: 지금 보이는 시도의 단추(다시 시도로 접은 앞 시도는 빼고)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pg = b.new_page()
            pg.goto(base + "/")
            pg.wait_for_function("()=>typeof S!=='undefined'&&S.chats&&Object.keys(S.chats).length>0", timeout=10000)
            got = pg.evaluate("id=>chatModel(S.chats[id]).filter(it=>it.k==='files').map(it=>it.files.map(f=>f.path).sort())", c["id"])
            b.close()
        assert got == [["results/chart.html", "results/test.md"], ["results/chart.html"], ["results/test.md"], ["results/검증_결과.md"]], got
        print("화면: 보이는 차례마다 단추", [len(x) for x in got], "(다시 시도한 차례는 새 답의 단추를 보임)")
    print("파일 단추 시험 통과")
finally:
    srv.terminate()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
