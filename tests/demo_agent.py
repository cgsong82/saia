"""README 예시 화면용 ACP 에이전트. 가상 자료로 그럴듯한 분석 흐름(자료 읽기, 내부 작업 맡기기, 그래프 파일, 작업기록)을 보인다.
  python demo_agent.py --role main|worker|review
화면 사진을 찍기 위한 것이며, 답에 나오는 수치는 모두 가상의 예시 값이다."""
import json
import os
import re
import sys
import threading
import time
import urllib.request

ROLE = sys.argv[sys.argv.index("--role") + 1] if "--role" in sys.argv else "main"
out_lock = threading.Lock()
SERVERS = []
CONF = {"model": "default", "effort": "high", "mode": "default"}


def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def update(sid, u):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": u}})


def say(sid, text, step=12, pause=0.01):
    for i in range(0, len(text), step):
        update(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text[i:i + step]}})
        time.sleep(pause)


def conf_list():
    return [{"id": "model", "name": "Model", "category": "model", "type": "select", "currentValue": CONF["model"],
             "options": [{"value": "default", "name": "Default"}, {"value": "fast", "name": "Fast"}]},
            {"id": "effort", "name": "Effort", "category": "thought_level", "type": "select", "currentValue": CONF["effort"],
             "options": [{"value": v, "name": v.capitalize()} for v in ("low", "medium", "high")]},
            {"id": "mode", "name": "Mode", "category": "mode", "type": "select", "currentValue": CONF["mode"],
             "options": [{"value": "default", "name": "Default"}, {"value": "plan", "name": "Plan"}]}]


def mcp_tool(name, args):
    srv = next(s for s in SERVERS if s["name"].endswith("-chat"))
    hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    for h in srv.get("headers", []):
        hdr[h["name"]] = h["value"]
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    with urllib.request.urlopen(urllib.request.Request(srv["url"], data=json.dumps(body).encode(), headers=hdr), timeout=70) as r:
        res = json.loads(r.read())["result"]
    return res["content"][0]["text"], bool(res.get("isError"))


KO = {
    "data": "data/1인가구_예시.csv", "res": "results", "chart": "results/20261207_연령대별_소득분위.html", "jobs": "results/20261207_직업분류.csv",
    "think": "자료를 읽고 연령대별 소득 분위 분포를 계산한다. 직업 응답 분류는 양이 많으니 내부 작업 모델에 맡긴다.",
    "ask": "data/1인가구_예시.csv의 직업 응답 1,204건을 표준직업분류 대분류로 나누어 results/20261207_직업분류.csv로 저장해 주세요. 열은 id, 직업_대분류입니다.",
    "note": "직업 응답 1,204건 분류", "role": "내부 작업", "log": "연령대별 소득 분위 분포 정리와 그래프 작성",
    "answer": ("가상 예시 자료 1,204가구로 계산한 결과입니다.\n\n"
               "| 연령대 | 1분위 | 2분위 | 3분위 | 4분위 | 5분위 |\n|---|---:|---:|---:|---:|---:|\n"
               "| 39세 이하 | 11% | 17% | 22% | 25% | 25% |\n| 40~64세 | 19% | 20% | 20% | 21% | 20% |\n| 65세 이상 | 46% | 24% | 14% | 9% | 7% |\n\n"
               "- 65세 이상 1인가구는 1분위에 46%가 몰려 있고, 39세 이하는 4·5분위 비중이 큽니다.\n"
               "- 직업 응답 분류는 내부 작업 모델이 맡아 `results/20261207_직업분류.csv`(1,204행)로 저장했습니다.\n\n"
               "그래프: [연령대별 소득 분위 분포](results/20261207_연령대별_소득분위.html)"),
    "title": "연령대별 1인가구 소득 분위 분포", "sub": "가상 예시 자료 1,204가구", "ages": ["39세 이하", "40~64세", "65세 이상"],
    "q": ["1분위", "2분위", "3분위", "4분위", "5분위"], "worker": "1,204건을 대분류 10개로 나누어 results/20261207_직업분류.csv(1,204행)에 저장했습니다. 판단하기 어려운 응답 7건은 '분류 불가'로 두었습니다.",
}
EN = {
    "data": "data/one_person_households_sample.csv", "res": "results", "chart": "results/20261207_income_quintiles_by_age.html",
    "jobs": "results/20261207_occupation_codes.csv",
    "think": "Read the data and compute the income quintile distribution by age group. The occupation coding is large, so hand it to the worker model.",
    "ask": "Code the 1,204 occupation answers in data/one_person_households_sample.csv into major occupation groups and save them to results/20261207_occupation_codes.csv with the columns id and major_group.",
    "note": "Code 1,204 occupation answers", "role": "worker", "log": "Summarized income quintiles by age group and made a chart",
    "answer": ("These results use a fictional sample of 1,204 households.\n\n"
               "| Age group | Q1 | Q2 | Q3 | Q4 | Q5 |\n|---|---:|---:|---:|---:|---:|\n"
               "| Under 40 | 11% | 17% | 22% | 25% | 25% |\n| 40 to 64 | 19% | 20% | 20% | 21% | 20% |\n| 65 and over | 46% | 24% | 14% | 9% | 7% |\n\n"
               "- 46% of one-person households aged 65 and over are in the first quintile, while those under 40 lean towards Q4 and Q5.\n"
               "- The worker model coded the occupation answers and saved `results/20261207_occupation_codes.csv` (1,204 rows).\n\n"
               "Chart: [Income quintiles by age group](results/20261207_income_quintiles_by_age.html)"),
    "title": "Income quintiles of one-person households by age group", "sub": "Fictional sample of 1,204 households",
    "ages": ["Under 40", "40 to 64", "65 and over"], "q": ["Q1", "Q2", "Q3", "Q4", "Q5"],
    "worker": "Coded 1,204 answers into 10 major groups and saved them to results/20261207_occupation_codes.csv (1,204 rows). 7 unclear answers are marked 'unclassified'.",
}
SHARES = [[11, 17, 22, 25, 25], [19, 20, 20, 21, 20], [46, 24, 14, 9, 7]]
COLORS = ["#2f63c4", "#5b86d6", "#8eaee5", "#bccff1", "#e2eaf9"]


def chart_html(t):
    rows = []
    for i, (age, sh) in enumerate(zip(t["ages"], SHARES)):
        x, segs = 150, []
        for j, v in enumerate(sh):
            w = v * 5.2
            segs.append(f'<rect x="{x:.0f}" y="{50 + i * 62}" width="{w:.0f}" height="40" fill="{COLORS[j]}"/>'
                        f'<text x="{x + w / 2:.0f}" y="{75 + i * 62}" text-anchor="middle" font-size="13" fill="{"#fff" if j < 2 else "#223"}">{v}%</text>')
            x += w
        rows.append(f'<text x="140" y="{75 + i * 62}" text-anchor="end" font-size="14" fill="#223">{age}</text>' + "".join(segs))
    legend = "".join(f'<rect x="{150 + j * 100}" y="245" width="14" height="14" fill="{COLORS[j]}"/><text x="{170 + j * 100}" y="257" font-size="13" fill="#223">{q}</text>'
                     for j, q in enumerate(t["q"]))
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{t["title"]}</title>'
            '<style>body{font-family:"Malgun Gothic","Apple SD Gothic Neo","Noto Sans CJK KR",sans-serif;margin:28px;color:#223}h2{margin:0 0 4px;font-size:19px}p{margin:0 0 16px;color:#667;font-size:13px}</style>'
            f'</head><body><h2>{t["title"]}</h2><p>{t["sub"]}</p><svg viewBox="0 0 700 270" width="100%">{"".join(rows)}{legend}</svg></body></html>')


def run_prompt(rid, params):
    sid = params["sessionId"]
    text = params["prompt"][0]["text"]
    t = KO if re.search(r"[가-힣]", text.split("\n")[-1]) else EN
    if ROLE == "main":   # 계정 사용량(모델 상태 창에 보인다)
        update(sid, {"sessionUpdate": "usage_update", "used": 1000, "size": 1000000,
                     "_meta": {"_claude/rateLimit": {"status": "allowed", "unifiedWindows": {
                         "five_hour": {"utilization": 0.18, "resetsAt": int(time.time()) + 3 * 3600, "status": "allowed"},
                         "seven_day": {"utilization": 0.34, "resetsAt": int(time.time()) + 4 * 86400, "status": "allowed"}}}}})
    if ROLE != "main":
        t = EN if "occupation answers" in text else KO
        os.makedirs(t["res"], exist_ok=True)
        with open(t["jobs"], "w", encoding="utf-8") as f:
            f.write("id,major_group\n" + "".join(f"{i},{(i * 7) % 10 + 1}\n" for i in range(1, 1205)))
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "w1", "title": f"Write {t['jobs']}", "kind": "edit", "status": "completed",
                     "locations": [{"path": t["jobs"]}]})
        say(sid, t["worker"])
        send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        return
    update(sid, {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": t["think"]}})
    time.sleep(0.2)
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "t1", "title": f"Read {t['data']}", "kind": "read", "status": "completed",
                 "locations": [{"path": os.path.abspath(t["data"])}]})
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "q1", "title": "saia-chat: ask_role", "kind": "other", "status": "in_progress"})
    reply, err = mcp_tool("ask_role", {"role": t["role"], "request": t["ask"], "note": t["note"], "wait_seconds": 40})
    while not err and "get_reply" in reply:
        mid = re.search(r'message_id="(\w+)"', reply).group(1)
        reply, err = mcp_tool("get_reply", {"message_id": mid, "wait_seconds": 40})
    update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "q1", "status": "failed" if err else "completed"})
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "t2", "title": "python quintiles.py", "kind": "execute", "status": "completed",
                 "rawInput": {"command": "python quintiles.py"}})
    os.makedirs(t["res"], exist_ok=True)
    with open(t["chart"], "w", encoding="utf-8") as f:
        f.write(chart_html(t))
    update(sid, {"sessionUpdate": "tool_call", "toolCallId": "t3", "title": f"Write {t['chart']}", "kind": "edit", "status": "completed",
                 "locations": [{"path": t["chart"]}]})
    mcp_tool("add_worklog", {"did": t["log"], "files": t["chart"]})
    say(sid, t["answer"])
    send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})


for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    if "method" not in msg:
        continue
    m, rid, p = msg["method"], msg.get("id"), msg.get("params") or {}
    if m == "initialize":
        send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1, "agentCapabilities": {"mcpCapabilities": {"http": True},
                                                                                                   "promptCapabilities": {"image": True}}, "authMethods": []}})
    elif m == "session/new":
        SERVERS[:] = p.get("mcpServers", [])
        send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": "demo-" + ROLE, "configOptions": conf_list()}})
    elif m == "session/set_config_option":
        CONF[p["configId"]] = p["value"]
        send({"jsonrpc": "2.0", "id": rid, "result": {"configOptions": conf_list()}})
    elif m == "session/prompt":
        threading.Thread(target=run_prompt, args=(rid, p), daemon=True).start()
    elif m == "session/cancel":
        pass
    elif rid is not None:
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "no"}})
