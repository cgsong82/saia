"""근거 한 줄: 한 차례에 부른 자료 도구(게이트, 내 도구의 MCP)를 모아 출처·판·조건을 정리하고, 답의 숫자를 조회 결과와 대조하는지 시험.
게이트 결과는 실제 게이트(수요 DB, 공급 DB)의 답을 줄여 둔 tests/data의 파일을 쓴다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
SYN = (DATA / "gate_synthpop.json").read_text(encoding="utf-8")
FIS = (DATA / "gate_fiscalkr.json").read_text(encoding="utf-8")
KNOWN = {"saia-synthpop", "saia-fiscalkr", "kosis"}


def call(cid, name, title, raw, text, t=1796000000.0):
    return [{"kind": "update", "t": t, "update": {"sessionUpdate": "tool_call", "toolCallId": cid, "name": name, "title": title,
                                                 "kind": "other", "rawInput": raw, "status": "pending"}},
            {"kind": "update", "t": t, "update": {"sessionUpdate": "tool_call_update", "toolCallId": cid, "status": "completed",
                                                 "content": [{"type": "content", "content": {"type": "text", "text": text}}]}}]


def say(text):
    return [{"kind": "update", "t": 1796000001.0, "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}]


def by_key(ev):
    return {m["key"]: m for m in ev["nums"]}


# 1. 수요 DB 게이트(Claude 꼴 이름): 출처·조회 시각·판·조건·유의사항을 꺼내고, 숫자를 대조한다
ev = saia.evidence_for(call("c1", "mcp__saia-synthpop__count", "saia-synthpop: count",
                            {"unit": "household", "year": 2020, "filters": {"old65": ["65+"]}}, SYN)
                       + say("2020년 65세 이상 1인 가구는 1,737,745가구로 약 174만 가구입니다. 전체는 476만 가구이고, "
                             "2015년의 150만 가구보다 늘었습니다.\n\n<표 1> 65세 이상 가구\n1. 조회 12-11 11:27, 2026-12-11 기준"), KNOWN)
c = ev["calls"][0]
assert c["gate"] and c["server"] == "saia-synthpop" and c["tool"] == "count", c
assert c["source"] == "수요 DB(인구·가구 v3)" and c["time"] == "2026-12-11 19:33", c
assert c["version"].startswith("g3-0.5") and "인구·가구 v3" in c["version"] and "소득 v7b" in c["version"] and "pid" not in c["version"], c["version"]
assert c["cond"] == "65세 이상 여부 = 65세 이상" and c["result"].startswith("표 3행") and c["notes"] and "values" not in c, c
k = by_key(ev)
assert k["1,737,745"]["ok"] and k["1,737,745"]["call"] == 0, k
assert k["174만"]["ok"] and k["174만"]["from"] == "1,737,745", k["174만"]   # 반올림해서 쓴 값
assert k["476만"]["ok"], k
assert not k["150만"]["ok"], "조회 결과에 없는 숫자"
for skip in ("2020", "65", "2015", "1", "12", "11", "27"):
    assert skip not in k, (skip, list(k))   # 연도, 조건에 쓴 나이, 표 번호, 목록 번호, 날짜·시각
assert ev["matched"] == 3 and ev["unmatched"] == 1 and ev["sources"] == ["수요 DB(인구·가구 v3)"] and ev["time"] == "2026-12-11 19:33"

# 2. 공급 DB 게이트(제목 꼴만 있는 에이전트): 조 원·억 원 단위, 원 자료(천 원)도 맞춰 본다
ev = saia.evidence_for(call("f1", "", "saia-fiscalkr: budget_table", {"law": "기초연금법", "year_from": 2025, "year_to": 2026}, FIS)
                       + say("기초연금 예산은 2025년 21.82조 원(218,185억 원), 2026년 23.1조 원입니다. 증가율은 6.1%입니다."), KNOWN)
k = by_key(ev)
assert k["21.82조"]["ok"] and k["218,185억"]["ok"] and k["23.1조"]["ok"], k
assert not k["6.1%"]["ok"], "계산한 증가율은 조회 결과에 없다"
assert ev["calls"][0]["version"] == "fiscalkr-gate 0.1 / f03(2026-10-06)" and ev["calls"][0]["source"].startswith("공급 DB(")
assert "2025" not in k and "2026" not in k

# 3. 내 도구의 MCP(KOSIS 같은 것): 게이트 형식이 아니어도 서버 이름으로 알아보고, 결과 글의 숫자로 대조한다. 퍼센트는 비율과도 맞춰 본다
ev = saia.evidence_for(call("k1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"tblId": "DT_1B040A3"},
                            '{"data": [{"C1_NM": "전국", "DT": "51,684,564", "UNIT_NM": "명"}, {"share": 0.125}]}')
                       + say("총인구는 51,684,564명이고, 그중 12.5%가 해당합니다."), KNOWN)
c = ev["calls"][0]
assert not c["gate"] and c["server"] == "kosis" and c["source"] == "kosis" and "tblId" in c["cond"], c
assert all(m["ok"] for m in ev["nums"]), ev["nums"]

# 4. 이 앱의 대화 연결 도구(saia-chat)와 파일 도구는 자료 도구가 아니다
ev = saia.evidence_for(call("m1", "mcp__saia-chat__remember", "saia-chat: remember", {"text": "표 번호"}, "기억에 남겼습니다")
                       + call("r1", "Read", "Read C:/x.md", {"file_path": "C:/x.md"}, "1,234")
                       + say("기억해 두었습니다."), KNOWN)
assert ev is None, ev

# 5. 자료 조회 없이 숫자를 쓴 답: 호출은 없고 숫자는 모두 찾지 못함
ev = saia.evidence_for(say("우리나라 인구는 약 5,168만 명이고 고령인구 비율은 19.2%입니다. 3가지로 나눠 보면 다음과 같습니다."), KNOWN)
assert ev["calls"] == [] and ev["unmatched"] == 2 and [m["key"] for m in ev["nums"]] == ["5,168만", "19.2%"], ev
assert saia.evidence_for(say("안녕하세요. 2026년 12월 11일입니다."), KNOWN) is None

# 6. 실패한 호출도 근거에 남고(상태 표시), 버전이 없는 꼴은 빈칸이다
ev = saia.evidence_for(call("x1", "mcp__saia-synthpop__count", "saia-synthpop: count", {"year": 2020}, "거절: 필터 값이 정의역 밖이다")
                       + say("조회에 실패했습니다."), KNOWN)
assert ev["calls"][0]["status"] == "completed" and ev["calls"][0]["gate"] is False and ev["nums"] == []
json.dumps(ev, ensure_ascii=False)   # 사건으로 남길 수 있다
print("근거: 게이트 출처·판·조건·유의사항, 단위와 자릿수를 맞춘 숫자 대조, 연도·번호·조건 숫자 제외, MCP 도구, 대화 도구 제외, 조회 없는 숫자")
print("모든 시험 통과")
