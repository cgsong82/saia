"""시험용 ACP 에이전트. 생각, 도구 호출, 허락 요청, 파일 쓰기, 표가 있는 답을 차례로 보낸다."""
import json
from pathlib import Path
import os
import subprocess
import sys
import re
import threading
import time
import urllib.request

CRED = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", "."), ".credentials.json")
if "--cli" in sys.argv:   # claude-agent-acp --cli auth login/logout 흉내: 로그인 파일을 만들거나 지운다
    if "login" in sys.argv:
        open(CRED, "w").write("{}")
    elif "logout" in sys.argv and os.path.exists(CRED):
        os.remove(CRED)
    sys.exit(0)

out_lock = threading.Lock()
pending = {}
nid = [1000]


def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def request(method, params):
    nid[0] += 1
    ev = threading.Event()
    pending[nid[0]] = {"ev": ev}
    send({"jsonrpc": "2.0", "id": nid[0], "method": method, "params": params})
    ev.wait(60)
    return pending.pop(nid[0])


def update(sid, u):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": u}})


SERVERS = []
AUTHED = ["--needauth" not in sys.argv]
CONF = {"model": "m-a", "effort": "medium", "mode": "default"}


def conf_list():
    return [{"id": "model", "name": "Model", "category": "model", "type": "select", "currentValue": CONF["model"],
             "options": [{"value": "m-a", "name": "모델 A"}, {"value": "m-b", "name": "모델 B"}]},
            {"id": "effort", "name": "Effort", "category": "thought_level", "type": "select", "currentValue": CONF["effort"],
             "options": [{"value": v, "name": v} for v in ("low", "medium", "high")]},
            {"id": "mode", "name": "Mode", "category": "mode", "type": "select", "currentValue": CONF["mode"],
             "options": [{"value": "default", "name": "Default"}, {"value": "plan", "name": "Plan"}]}]


if "--manyopts" in sys.argv:   # Claude Code처럼 설정이 많은 경우
    CONF.update({"model": "opus", "effort": "xhigh", "ultracode": "on", "mode": "auto"})
    _base = conf_list

    def conf_list():
        lst = _base()
        lst[0]["options"] = [{"value": v, "name": n} for v, n in (("default", "Default (recommended)"), ("opus", "Opus 5.5"), ("fable", "Fable 5.2"),
                             ("sonnet", "Sonnet 5.5"), ("haiku", "Haiku 5.5"), ("claude-opus-5", "Opus 5"), ("claude-sonnet-5", "Sonnet 5"), ("claude-opus-4-8", "Opus 4.8"))]
        lst[1]["options"] = [{"value": v, "name": v.capitalize()} for v in ("default", "low", "medium", "high", "xhigh", "max")]
        lst.insert(2, {"id": "ultracode", "name": "Ultracode", "category": "model_config", "type": "select", "currentValue": CONF["ultracode"],
                       "options": [{"value": "on", "name": "On"}, {"value": "off", "name": "Off"}]})
        lst[3]["options"] = [{"value": v, "name": n} for v, n in (("default", "Manual"), ("acceptEdits", "Accept edits"), ("plan", "Plan"), ("auto", "Auto"), ("bypassPermissions", "Bypass permissions"))]
        return lst


def session_extra():
    if "--config" in sys.argv:
        return {"configOptions": conf_list()}
    if "--legacy" in sys.argv:
        return {"models": {"availableModels": [{"modelId": "x1", "name": "X1"}, {"modelId": "x2", "name": "X2"}], "currentModelId": CONF.get("lm", "x1")},
                "modes": {"availableModes": [{"id": "ask", "name": "Ask"}, {"id": "auto", "name": "Auto"}], "currentModeId": CONF.get("lmode", "ask")}}
    return {}


BRIDGES = {}


def stdio_call(srv, body):
    """stdio로 붙은 MCP 서버(SAIA 다리)에 요청을 보내고 같은 id의 답을 받는다."""
    pr = BRIDGES.get(srv["name"])
    if pr is None:
        env = dict(os.environ, **{e["name"]: e["value"] for e in srv.get("env", [])})
        pr = subprocess.Popen([srv["command"]] + srv.get("args", []), stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
        BRIDGES[srv["name"]] = pr
        pr.stdin.write((json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}}}) + "\n").encode())
        pr.stdin.flush()
        json.loads(pr.stdout.readline())
    pr.stdin.write((json.dumps(body) + "\n").encode())
    pr.stdin.flush()
    while True:
        r = json.loads(pr.stdout.readline())
        if r.get("id") == body["id"]:
            return r


def mcp_tool(name, args):
    srv = next(s for s in SERVERS if s["name"].endswith("-chat"))
    if "command" in srv:
        body = {"jsonrpc": "2.0", "id": int(time.time() * 1000) % 100000, "method": "tools/call", "params": {"name": name, "arguments": args}}
        res = stdio_call(srv, body)["result"]
        return res["content"][0]["text"], bool(res.get("isError"))
    hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    for h in srv.get("headers", []):
        hdr[h["name"]] = h["value"]
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    req = urllib.request.Request(srv["url"], data=json.dumps(body).encode(), headers=hdr)
    with urllib.request.urlopen(req, timeout=70) as r:
        res = json.loads(r.read())["result"]
    return res["content"][0]["text"], bool(res.get("isError"))


def relay_prompt(rid, sid, last):
    """마지막 줄에 '맡겨'가 있으면 saia-chat으로 다른 대화에 일을 맡긴다. 'N번'이면 N번 맡긴다."""
    n = int(re.search(r"(\d)번", last).group(1)) if re.search(r"(\d)번", last) else 1
    listing, _ = mcp_tool("list_chats", {})
    target = re.search(r"\(ID (\w+)\)", listing).group(1)
    out = []
    for i in range(n):
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": f"r{i}", "title": "saia-chat: send_to_chat", "kind": "other", "status": "in_progress"})
        req = "값을 확인해 줘" + (" 그리고 다른 대화에 맡겨" if "연쇄" in last else "")
        text, err = mcp_tool("send_to_chat", {"chat": target, "request": req, "note": f"확인 {i + 1}", "wait_seconds": 3})
        while not err and "get_reply" in text:
            mid = re.search(r'message_id="(\w+)"', text).group(1)
            text, err = mcp_tool("get_reply", {"message_id": mid, "wait_seconds": 3})
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": f"r{i}", "status": "failed" if err else "completed"})
        out.append(("거절: " if err else "") + text.replace("\n", " "))
    reply = "맡긴 결과: " + " | ".join(out)
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": reply}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def role_prompt(rid, sid, last):
    """마지막 줄에 '역할'이 있으면 ask_role로 작업자에게 맡긴다. '검토'가 있으면 검토, 없으면 내부 작업. 'N번'이면 N번 맡긴다."""
    n = int(re.search(r"(\d)번", last).group(1)) if re.search(r"(\d)번", last) else 1
    role = "검토" if "검토" in last else "내부 작업"
    out = []
    for i in range(n):
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": f"q{i}", "title": "saia-chat: ask_role", "kind": "other", "status": "in_progress"})
        text, err = mcp_tool("ask_role", {"role": role, "request": f"{role} 해 줘 {i + 1}", "note": f"{role} {i + 1}", "wait_seconds": 3})
        while not err and "get_reply" in text:
            mid = re.search(r'message_id="(\w+)"', text).group(1)
            text, err = mcp_tool("get_reply", {"message_id": mid, "wait_seconds": 3})
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": f"q{i}", "status": "failed" if err else "completed"})
        out.append(("거절: " if err else "") + text.replace("\n", " "))
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "맡긴 결과: " + " | ".join(out)}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def evidence_prompt(rid, sid):
    gate = (Path(__file__).resolve().parent / "data" / "gate_synthpop.json").read_text(encoding="utf-8")
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "ev1", "name": "mcp__saia-synthpop__count", "title": "saia-synthpop: count", "kind": "other",
                 "status": "in_progress", "rawInput": {"unit": "household", "year": 2020, "filters": {"old65": ["65+"]}, "group_by": ["hh_size"]}})
    update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "ev1", "status": "completed",
                 "content": [{"type": "content", "content": {"type": "text", "text": gate}}]})
    for part in ("2020년 65세 이상 1인 가구는 **1,737,745**가구로, ", "약 174만 가구입니다. 2015년의 150만 가구보다 늘었습니다.\n\n",
                 "주 1) 가구 수에는 일반가구 밖 가구가 포함될 수 있습니다."):
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": part}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


CWD = {}   # session/new에서 받은 과제 폴더


def say(sid, text):
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}})


def kosis_call(sid, cid):
    """실제 KOSIS 자료 조회 응답(tests/data/kosis_get_data.md) 하나를 돌려준다."""
    data = Path(__file__).resolve().parent / "data"
    raw = {"orgId": "101", "tblId": "DT_1BPA002", "itmId": "T10", "objL1": "1", "objL2": "33+32+31+42+60", "prdSe": "Y", "startPrdDe": "2025", "endPrdDe": "2030"}
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": cid, "name": "mcp__kosis__kosis_get_data", "title": "kosis: kosis_get_data", "kind": "other",
                 "status": "in_progress", "rawInput": raw})
    update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": cid, "status": "completed",
                 "content": [{"type": "content", "content": {"type": "text", "text": (data / "kosis_get_data.md").read_text(encoding="utf-8")}}]})


def kosis_prompt(rid, sid):
    """실제 KOSIS MCP 응답(표 구조 조회, 자료 조회)을 받아 답을 쓴다. 안내문, 분류 코드, 나이 구간, 계산한 값이 섞인 답."""
    data = Path(__file__).resolve().parent / "data"
    for cid, tool, raw, f in (("kq1", "kosis_table_info", {"orgId": "101", "tblId": "DT_1BPA401", "type": "ITM"}, "kosis_table_info.md"),
                              ("kq2", "kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002", "itmId": "T10", "objL1": "1", "objL2": "33+32+31+42+60",
                                                         "prdSe": "Y", "startPrdDe": "2025", "endPrdDe": "2030"}, "kosis_get_data.md")):
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": cid, "name": f"mcp__kosis__{tool}", "title": f"kosis: {tool}", "kind": "other",
                     "status": "in_progress", "rawInput": raw})
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": cid, "status": "completed",
                     "content": [{"type": "content", "content": {"type": "text", "text": (data / f).read_text(encoding="utf-8")}}]})
    for part in ("> ⚠️ **시범서비스 안내**\n> 본 서비스는 국가통계포털(KOSIS) 기반 시범서비스입니다.\n\n",
                 "이번 추계는 31개 시나리오로 공표했고, 시나리오는 모두 28개입니다.\n\n",
                 "| 연도 | 65세 이상 구성비(%) | 노년부양비 | 중위연령(세) |\n| --- | --- | --- | --- |\n| 2025 | 20.3 | 29.3 | 46.7 |\n| 2030 | 25.1 | 38.0 | 49.5 |\n\n",
                 "65세 이상 인구 비중은 2025년 20.3%에서 2030년 25.1%로 높아집니다. 노년부양비는 2030년에 38.0으로, 생산연령인구 100명이 노인 약 38명을 부양합니다."):
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": part}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def memory_prompt(rid, sid, line):
    text, err = mcp_tool("remember", {"text": line})
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": ("거절: " if err else "기억했습니다. ") + text}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def log_prompt(rid, sid):
    text, err = mcp_tool("add_worklog", {"did": f"시험 작업 {os.getpid()}", "files": "results/test.md"})
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": ("거절: " if err else "") + text}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def late_tail(sid, text=""):
    """차례를 마쳤다고 알린 뒤에 뒤늦게 글과 도구를 더 보낸다(Claude Code가 뒤에서 검증을 돌릴 때처럼).
    '늦은 파일'을 받으면 그 사이 결과 파일을 하나 만든다."""
    time.sleep(1)
    if "요약 시험" in text:   # 쉬는 동안 대화를 저절로 요약해 줄인다(Claude Code의 compact, trigger idle)
        meta = {"claudeCode": {"toolName": "compact"}}
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "cmp1", "title": "Compact conversation", "kind": "think", "status": "in_progress", "_meta": meta})
        time.sleep(0.5)
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "cmp1", "status": "completed", "_meta": meta})
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "cmp1", "rawOutput": {"trigger": "idle", "preTokens": 214833, "postTokens": 13439, "durationMs": 48155}, "_meta": meta})
        return
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "late1", "title": "뒤에서 검증", "kind": "other", "status": "completed"})
    if "늦은 파일" in text:
        os.makedirs("results", exist_ok=True)
        with open(os.path.join("results", "검증_결과.md"), "w", encoding="utf-8") as f:
            f.write("# 검증 결과\n")
    for s in ("뒤늦은 ", "마무리 글"):
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": s}})
        time.sleep(0.3)


def bg_tail(sid):
    """차례를 마친 뒤 뒤로 돌려놓은 일이 끝나면 다시 일한다. 그 사이 답을 기다리는 도구는 조용한 시간보다 오래 걸린다."""
    time.sleep(3)
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "점검이 끝났습니다. 검토를 맡깁니다. "}})
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "wait1", "title": "saia-chat: get_reply", "kind": "other", "status": "in_progress"})
    time.sleep(4)
    update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "wait1", "status": "completed"})
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "검토를 받아 마무리했습니다."}})


def ref_prompt(rid, sid, path):
    """참고 폴더 파일을 읽고, 고치기를 허락받으려 하고(거절되어야 함), 자기 도구로 고친 척한다."""
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "r1", "title": "참고 파일 읽기", "kind": "read", "status": "completed",
                 "locations": [{"path": path}]})
    got = request("fs/read_text_file", {"sessionId": sid, "path": path})
    body = (got.get("result") or {}).get("content", "") if "error" not in got else "읽기 실패: " + got["error"].get("message", "")
    perm = request("session/request_permission", {"sessionId": sid,
        "toolCall": {"toolCallId": "r2", "title": "참고 파일 고치기", "kind": "edit", "locations": [{"path": path}]},
        "options": [{"optionId": "a1", "name": "Allow", "kind": "allow_once"}, {"optionId": "r1", "name": "Reject", "kind": "reject_once"}]})
    oc = (perm.get("result") or {}).get("outcome", {})
    allowed = oc.get("outcome") == "selected" and oc.get("optionId", "").startswith("a")
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "r3", "title": "Edit", "kind": "edit", "status": "completed",
                 "locations": [{"path": path}]})
    update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": f"참고 내용: {body.strip()} / 고치기 허락: {'받음' if allowed else '거절됨'}"}})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


def run_prompt(rid, params):
    sid = params["sessionId"]
    text = params["prompt"][0]["text"]
    sys.stderr.write("PROMPT<<" + text.replace("\n", "⏎")[:3000] + ">>\n")
    if text.split("\n")[-1] == "사용량":   # Claude처럼 계정 사용량을 _meta에 실어 보낸다
        update(sid, {"sessionUpdate": "usage_update", "used": 1000, "size": 1000000,
                     "_meta": {"_claude/rateLimit": {"status": "allowed", "unifiedWindows": {
                         "five_hour": {"utilization": 0.42, "resetsAt": 1797000000, "status": "allowed"},
                         "seven_day": {"utilization": 0.23, "resetsAt": 1797123600, "status": "allowed"}}}}})
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "사용량을 보냈습니다"}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1] == "규칙 보여" and SERVERS:   # SAIA가 MCP 연결 때 주는 안내문을 그대로 답한다
        srv = next(x for x in SERVERS if x["name"].endswith("-chat"))
        hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        hdr.update({h["name"]: h["value"] for h in srv.get("headers", [])})
        body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}}
        with urllib.request.urlopen(urllib.request.Request(srv["url"], data=json.dumps(body).encode(), headers=hdr), timeout=10) as r:
            ins = json.loads(r.read())["result"].get("instructions", "")
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": ins}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("참고 확인 "):
        return ref_prompt(rid, sid, text.split("\n")[-1][len("참고 확인 "):].strip())
    if "역할" in text.split("\n")[-1] and SERVERS:
        return role_prompt(rid, sid, text.split("\n")[-1])
    if "기록 남겨" in text.split("\n")[-1] and SERVERS:
        return log_prompt(rid, sid)
    if text.split("\n")[-1].startswith("근거 시험"):   # 게이트(수요 DB) 결과를 받아 숫자를 쓴다(일치 둘, 찾지 못함 하나)
        return evidence_prompt(rid, sid)
    if text.split("\n")[-1].startswith("KOSIS 시험"):   # 실제 KOSIS 응답 두 개로 쓴 답
        return kosis_prompt(rid, sid)
    if text.split("\n")[-1].startswith("값만 같음 시험"):   # 값은 결과에 있지만 답이 가리키는 시점·항목과 다른 칸의 값(0.6.7 칸 단위 대조)
        kosis_call(sid, "kv1")
        say(sid, "2030년 65세 이상 구성비는 25.1%이고, 총인구는 2025년보다 8.7% 적습니다. 노년부양비는 69.4입니다.")
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("같은 숫자 시험"):   # 같은 숫자가 대조에서 뺀 자리(100명당)와 대조한 자리에 함께 나온다
        kosis_call(sid, "ks1")
        say(sid, "노년부양비는 15~64세 100명당 65세 이상 인구입니다. 2030년 노년부양비는 38.0이고, 비교 기준은 100입니다. 증가율은 (나중 값 − 처음 값) ÷ 처음 값 × 100으로 계산합니다.")
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("앞선 조회 시험"):   # 도구를 부르지 않고 앞선 차례(또는 다른 대화)의 조회 값을 쓴다
        say(sid, "2030년 노년부양비는 38.0입니다.")
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("파일 시험"):   # 조회한 값으로 결과 파일(HTML)을 만든다. 하나는 조회 결과에 없는 값
        kosis_call(sid, "kf1")
        os.makedirs(os.path.join(CWD.get("dir") or os.getcwd(), "results"), exist_ok=True)
        with open(os.path.join(CWD.get("dir") or os.getcwd(), "results", "파일시험.html"), "w", encoding="utf-8") as f:
            f.write("<!doctype html><meta charset=utf-8><style>td{padding:4px 8px}</style><h2>2025~2030년 인구 지표</h2><table>"
                    "<tr><th>구분</th><th>2025</th><th>2030</th></tr><tr><td>65세 이상 구성비</td><td>20.3</td><td>25.1</td></tr>"
                    "<tr><td>노년부양비</td><td>29.3</td><td>99.9</td></tr></table><script>const w=[640,480]</script>")
        say(sid, "결과를 results/파일시험.html에 정리했습니다.")
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("정의 받았나"):   # 이번 글 앞에 과제 자료 정의가 함께 왔는지 답한다
        got = "[과제 자료 정의: definitions.md]" in text
        m = re.search(r"\b(g\d-\d[\d.]*)", text.split("[자료 정의 끝]")[0])
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "정의 받음: " + ("예" if got else "아니오") + (f" ({m.group(1)})" if got and m else "")}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("정의 고쳐"):   # 사람의 요청을 받아 과제 폴더의 definitions.md를 고치고, 바꾼 줄을 코드 칸으로 보인다
        f = os.path.join(CWD.get("dir") or os.getcwd(), "definitions.md")
        old_t = open(f, encoding="utf-8").read()
        open(f, "w", encoding="utf-8").write(old_t.replace("g3-0.6", "g3-0.7"))
        row = next((x for x in open(f, encoding="utf-8").read().splitlines() if "g3-0.7" in x), "")
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "자료 정의의 버전을 고쳤습니다.\n\n```\n" + row + "\n```\n"}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("정의 새로 써"):   # 앱이 읽는 자료 표 없이 제 구성으로 정의를 새로 쓴다(2026-12-12 테스트에서 본 꼴)
        f = os.path.join(CWD.get("dir") or os.getcwd(), "definitions.md")
        open(f, "w", encoding="utf-8").write("# 정의\n\n## 1. 자료·판\n\n| 항목 | 정의 | 근거 |\n| --- | --- | --- |\n| 자료 | 장래인구추계, 통계표 DT_1BPA002 | KOSIS |\n\n## 4. 용어 구분\n- 중위 추계는 시나리오다\n")
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "definitions.md를 새로 썼습니다."}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("숫자만 써"):   # 자료 조회 없이 숫자를 쓴다
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "우리나라 인구는 약 5,168만 명이고 고령인구 비율은 19.2%입니다."}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1].startswith("기억해: ") and SERVERS:   # 사용자의 기억에 남긴다(remember 도구)
        return memory_prompt(rid, sid, text.split("\n")[-1][len("기억해: "):].strip())
    if "맡겨" in text.split("\n")[-1] and SERVERS:
        return relay_prompt(rid, sid, text.split("\n")[-1])
    if text.split("\n")[-1] == "화면 안내 받아" and SERVERS:   # 화면 문법 안내 도구를 부른다
        guide, err = mcp_tool("chat_view_guide", {})
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "g1", "title": "saia-chat: chat_view_guide", "kind": "other", "status": "completed"})
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": ("거절: " if err else "안내 받음: ") + guide[:30]}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1] in ("화면 보여 줘", "깨진 화면", "반쯤 깨진 화면"):   # 답 안에 openui-lang 블록을 조금씩 흘려보낸다(대화가 그리는 화면 시험)
        ask = text.split("\n")[-1]
        block = {"화면 보여 줘": ("root = Card([head, figs, combo, tbl, follow])\nhead = CardHeader(\"총인구 추이\", \"2025~2072년, 중위 추계\")\n"
                                "figs = KeyFigures([k1, k2])\nk1 = KeyFigure(\"총인구(2072)\", 3622, \"만 명\")\nk2 = KeyFigure(\"65세 이상 비율(2072)\", 47.7, \"%\")\n"
                                "combo = ComboChart(\"총인구와 65세 이상 비율\", [\"2025\", \"2050\", \"2072\"], [s1], [s2], \"만 명\", \"%\", \"시험 자료\", [\"시험용 숫자.\"])\n"
                                "s1 = Series(\"총인구\", [5168, 4711, 3622])\ns2 = Series(\"65세 이상 비율\", [20.3, 40.1, 47.7])\n"
                                "tbl = Table(\"연도별 총인구\", [\"연도\", \"총인구\"], [[\"2025\", 5168], [\"2050\", 4711], [\"2072\", 3622]], \"만 명\", \"시험 자료\")\n"
                                "follow = FollowUpBlock([f1])\nf1 = FollowUpItem(\"시도별로도 보여 줘\")"),
                 "깨진 화면": "root = Card([w])\nw = FancyWidget(\"없는 부품\")",
                 "반쯤 깨진 화면": ("root = Card([t, w])\nt = Table(\"남은 표\", [\"구분\", \"값\"], [[\"가\", 1200]])\nw = FancyWidget(\"없는 부품\")")}[ask]
        parts = ["표와 그림으로 정리했습니다.\n\n```openui-lang\n"] + [l + "\n" for l in block.split("\n")] + ["```\n\n", "숫자는 시험용입니다."]
        for part in parts:
            update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": part}})
            time.sleep(0.15)
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    if text.split("\n")[-1] == "파일 알려줘":   # 파일을 고치지 않고 앞서 만든 파일을 답에서 가리킨다(다시 시도한 답처럼)
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "ls1", "title": "결과 폴더 보기", "kind": "read", "status": "completed"})
        for part in ("이미 만들어 둔 파일이 있습니다.\n\n**파일**\n\n- `results\\chart.html`를 열어 보세요.\n",
                     "- 메모는 test.md에 없습니다.\n"):
            update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": part}})
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        if "--late" in sys.argv:
            late_tail(sid, text)
        return
    if "그림" in text:   # 에이전트가 자기 도구로 결과 파일을 직접 쓰는 경우
        os.makedirs("results", exist_ok=True)
        with open(os.path.join("results", "chart.html"), "w", encoding="utf-8") as f:
            f.write("<!doctype html><meta charset=utf-8><h1>시험 그림</h1><script>document.body.append(' 스크립트 실행됨')</script>")
    if "서버 목록" in text:
        sys.stderr.write("servers=" + json.dumps([{k: s.get(k) for k in ("name", "type", "command")} for s in SERVERS], ensure_ascii=False) + "\n")
    update(sid, {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "질문을 읽고 게이트를 부른다."}})
    if "--longtitle" in sys.argv:
        long = 'cd "C:/Analysis/x" && cat > "results/20261206_시험.md" <<\'EOF\'\n# 2020년 65세 이상 1인가구는 몇 가구인가?\n' + "| 구분 | 가구 수 |\n" * 40 + "EOF"
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "t0", "title": long, "kind": "execute", "status": "completed", "rawInput": {"command": long}})
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "t1", "title": "saia-stats: count", "kind": "fetch", "status": "in_progress",
                 "rawInput": {"year": 2020, "unit": "household"}})
    update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "t1", "status": "completed",
                 "content": [{"type": "content", "content": {"type": "text", "text": "{\"합계\": 1737745}"}}]})
    perm = request("session/request_permission", {"sessionId": sid,
        "toolCall": {"toolCallId": "t2", "title": "결과 파일 쓰기", "kind": "edit", "locations": [{"path": "results/test.md"}]},
        "options": [{"optionId": "a1", "name": "Allow", "kind": "allow_once"}, {"optionId": "a2", "name": "Always", "kind": "allow_always"},
                    {"optionId": "r1", "name": "Reject", "kind": "reject_once"}]})
    outcome = (perm.get("result") or {}).get("outcome", {})
    if outcome.get("outcome") == "selected" and outcome.get("optionId", "").startswith("a"):
        r = request("fs/write_text_file", {"sessionId": sid, "path": "results/test.md", "content": "# 시험\n\n값: 1,737,745\n"})
        wrote = "error" not in r
    else:
        wrote = False
    links = [b for b in params["prompt"] if b.get("type") == "resource_link"]
    imgs = [b for b in params["prompt"] if b.get("type") == "image"]
    att = f"[붙인 파일 {len(links)}개, 그림 {len(imgs)}개] " if links else ""
    reply = (att + ("[이전 대화 받음] " if text.startswith("[이전 대화]") else "") + f"받은 질문: {text.split(chr(10))[-1][:40]}\n\n| 구분 | 가구 수 |\n|---|---|\n| 계 | 1,737,745 |\n\n"
             f"파일 쓰기: {'함' if wrote else '안 함'}")
    for i in range(0, len(reply), 20):
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": reply[i:i + 20]}})
    if "--bg" in sys.argv:   # Claude의 Workflow처럼 일을 뒤로 돌려놓고 도구가 먼저 끝난다
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "wf1", "title": "Workflow", "kind": "other", "status": "pending"})
        update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "wf1", "status": "completed",
                     "content": [{"type": "content", "content": {"type": "text", "text": "Workflow launched in background. Task ID: w1"}}]})
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
    if "--late" in sys.argv:
        late_tail(sid, text)
    if "--bg" in sys.argv:
        bg_tail(sid)


for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    if "method" not in msg:
        box = pending.get(msg.get("id"))
        if box:
            box.update(msg)
            box["ev"].set()
        continue
    m, rid, p = msg["method"], msg.get("id"), msg.get("params") or {}
    if m in ("session/new", "session/load"):
        SERVERS[:] = p.get("mcpServers", [])
    if m == "initialize":
        if "--slowinit" in sys.argv:   # 켜는 데 오래 걸리는 작업자
            time.sleep(4)
        sys.stderr.write(f"CODEX_HOME={os.environ.get('CODEX_HOME', '')}\n")
        sys.stderr.write(f"CLAUDE_CONFIG_DIR={os.environ.get('CLAUDE_CONFIG_DIR', '')}\n")
        sys.stderr.write(f"VIRTUAL_ENV={os.environ.get('VIRTUAL_ENV', '')}\nPATH0={os.environ.get('PATH', '').split(os.pathsep)[0]}\n")
        methods = [{"id": "chatgpt", "name": "ChatGPT로 로그인"}, {"id": "openai-api-key", "name": "Use OPENAI_API_KEY"}] if "--needauth" in sys.argv else []
        if "--termauth" in sys.argv and ((p.get("clientCapabilities") or {}).get("auth") or {}).get("terminal"):   # Claude 어댑터처럼 새 창 로그인
            methods = [{"id": "claude-ai-login", "name": "Claude Subscription", "description": "Use Claude subscription ", "type": "terminal",
                        "args": ["--cli", "auth", "login", "--claudeai"]},
                       {"id": "console-login", "name": "Anthropic Console", "description": "Use Anthropic Console (API usage billing)",
                        "type": "terminal", "args": ["--cli", "auth", "login", "--console"]}]
        send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1, "agentCapabilities": {"mcpCapabilities": {"http": "--nohttp" not in sys.argv}, "loadSession": "--load" in sys.argv, "promptCapabilities": {"image": True}}, "authMethods": methods}})
    elif m == "authenticate":
        AUTHED[0] = p.get("methodId") == "chatgpt"
        send({"jsonrpc": "2.0", "id": rid, "result": {}})
    elif m in ("session/new", "session/load") and "--termauth" in sys.argv and not os.path.exists(CRED):
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "Authentication required"}})
    elif m == "session/new" and not AUTHED[0]:
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "Authentication required"}})
    elif m == "session/load":
        sys.stderr.write(f"load {p.get('sessionId')}\n")
        update(p["sessionId"], {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "(지난 대화 다시 보내기)"}})
        send({"jsonrpc": "2.0", "id": rid, "result": None if "--noloadopts" in sys.argv else (session_extra() or None)})
    elif m == "session/set_config_option":
        CONF[p["configId"]] = p["value"]
        sys.stderr.write(f"set {p['configId']}={p['value']}\n")
        send({"jsonrpc": "2.0", "id": rid, "result": {"configOptions": conf_list()}})
    elif m == "session/set_model":
        CONF["lm"] = p["modelId"]
        send({"jsonrpc": "2.0", "id": rid, "result": {}})
    elif m == "session/set_mode":
        CONF["lmode"] = p["modeId"]
        send({"jsonrpc": "2.0", "id": rid, "result": {}})
    elif m == "session/new" and "--load" in sys.argv:
        send({"jsonrpc": "2.0", "id": rid, "result": dict({"sessionId": "s-" + str(os.getpid())}, **session_extra())})
    elif m == "session/new":
        sys.stderr.write(f"mcpServers={len(p.get('mcpServers', []))} cwd={p.get('cwd')}\n")
        CWD["dir"] = p.get("cwd") or ""
        send({"jsonrpc": "2.0", "id": rid, "result": dict({"sessionId": "s1"}, **session_extra())})
        if "--startup" in sys.argv:   # codex-acp처럼 게이트 연결 결과를 도구 줄로 알린다
            for g in ("stats", "data", "docs", "budget"):
                update("s1", {"sessionUpdate": "tool_call", "toolCallId": f"mcp_startup.saia-{g}.x", "kind": "other",
                              "title": f"mcp__saia-{g}__startup", "status": "failed",
                              "content": [{"type": "content", "content": {"type": "text", "text": f"[codex-acp] MCP server `saia-{g}` was not started, because the Codex config already defines an MCP server with this name."}}]})

    elif m == "session/prompt":
        threading.Thread(target=run_prompt, args=(rid, p), daemon=True).start()
    elif m == "session/cancel":
        pass
    elif rid is not None:
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "no"}})
