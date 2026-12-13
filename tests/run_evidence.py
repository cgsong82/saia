"""근거 한 줄: 한 차례에 부른 자료 도구(게이트, 내 도구의 MCP)를 모아 출처·조회 시각·버전·조건을 정리하는지 시험.
답의 숫자를 조회 결과와 하나하나 맞춰 보지는 않는다(0.7.0).
게이트 결과는 실제 게이트(수요 DB, 공급 DB)의 답을 줄여 둔 tests/data의 파일을 쓴다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
SYN = (DATA / "gate_synthpop.json").read_text(encoding="utf-8")
FIS = (DATA / "gate_fiscalkr.json").read_text(encoding="utf-8")
KOS_DATA = (DATA / "kosis_get_data.md").read_text(encoding="utf-8")   # 실제 KOSIS MCP 응답(2026-12-11)
KOS_INFO = (DATA / "kosis_table_info.md").read_text(encoding="utf-8")
KNOWN = {"saia-synthpop", "saia-fiscalkr", "kosis"}


def call(cid, name, title, raw, text, t=1796000000.0):
    return [{"kind": "update", "t": t, "update": {"sessionUpdate": "tool_call", "toolCallId": cid, "name": name, "title": title,
                                                 "kind": "other", "rawInput": raw, "status": "pending"}},
            {"kind": "update", "t": t, "update": {"sessionUpdate": "tool_call_update", "toolCallId": cid, "status": "completed",
                                                 "content": [{"type": "content", "content": {"type": "text", "text": text}}]}}]


def say(text):
    return [{"kind": "update", "t": 1796000001.0, "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}]


# 1. 수요 DB 게이트(Claude 꼴 이름): 출처·조회 시각·버전·조건·유의사항을 꺼낸다
ev = saia.evidence_for(call("c1", "mcp__saia-synthpop__count", "saia-synthpop: count",
                            {"unit": "household", "year": 2020, "filters": {"old65": ["65+"]}}, SYN)
                       + say("2020년 65세 이상 1인 가구는 1,737,745가구입니다."), KNOWN)
c = ev["calls"][0]
assert c["gate"] and c["server"] == "saia-synthpop" and c["tool"] == "count", c
assert c["source"] == "수요 DB(인구·가구 v3)" and c["time"] == "2026-12-11 19:33", c
assert c["version"].startswith("g3-0.5") and "인구·가구 v3" in c["version"] and "소득 v7b" in c["version"] and "pid" not in c["version"], c["version"]
assert c["cond"] == "65세 이상 여부 = 65세 이상" and c["result"].startswith("표 3행") and c["notes"] and "values" not in c, c
assert ev["sources"] == ["수요 DB(인구·가구 v3)"] and ev["time"] == "2026-12-11 19:33"
assert set(ev) == {"calls", "sources", "time"}, set(ev)   # 숫자 대조(nums, matched 등)는 없다
assert "cells" not in c and "mtext" not in c

# 2. 공급 DB 게이트(제목 꼴만 있는 에이전트)
ev = saia.evidence_for(call("f1", "", "saia-fiscalkr: budget_table", {"law": "기초연금법", "year_from": 2025, "year_to": 2026}, FIS)
                       + say("기초연금 예산은 2025년 21.82조 원입니다."), KNOWN)
assert ev["calls"][0]["version"] == "fiscalkr-gate 0.1 / f03(2026-10-06)" and ev["calls"][0]["source"].startswith("공급 DB(")

# 3. 내 도구의 MCP(KOSIS 같은 것): 게이트 형식이 아니어도 서버 이름으로 알아본다
ev = saia.evidence_for(call("k1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"tblId": "DT_1B040A3"},
                            '{"data": [{"C1_NM": "전국", "DT": "51,684,564", "UNIT_NM": "명"}]}')
                       + say("총인구는 51,684,564명입니다."), KNOWN)
c = ev["calls"][0]
assert not c["gate"] and c["server"] == "kosis" and c["source"] == "kosis" and "tblId" in c["cond"] and c["table"] == "DT_1B040A3", c

# 4. 이 앱의 대화 연결 도구(saia-chat)와 파일 도구는 자료 도구가 아니다. 자료 도구를 부르지 않은 답에는 근거가 없다
ev = saia.evidence_for(call("m1", "mcp__saia-chat__remember", "saia-chat: remember", {"text": "표 번호"}, "기억에 남겼습니다")
                       + call("r1", "Read", "Read C:/x.md", {"file_path": "C:/x.md"}, "1,234")
                       + say("기억해 두었습니다."), KNOWN)
assert ev is None, ev
assert saia.evidence_for(say("우리나라 인구는 약 5,168만 명이고 고령인구 비율은 19.2%입니다."), KNOWN) is None

# 5. 실패한 호출도 근거에 남고(상태 표시), 버전이 없는 꼴은 빈칸이다
ev = saia.evidence_for(call("x1", "mcp__saia-synthpop__count", "saia-synthpop: count", {"year": 2020}, "거절: 필터 값이 정의역 밖이다")
                       + say("조회에 실패했습니다."), KNOWN)
assert ev["calls"][0]["status"] == "completed" and ev["calls"][0]["gate"] is False and ev["calls"][0]["version"] == ""
json.dumps(ev, ensure_ascii=False)   # 사건으로 남길 수 있다

# 6. 실제 KOSIS 응답(마크다운): 안내문은 결과 요약에서 빼고, 출처 줄에서 이름을 읽는다. 표 구조를 본 호출의 표 번호는 출처에 넣지 않는다
ev = saia.evidence_for(call("q1", "mcp__kosis__kosis_table_info", "kosis: kosis_table_info", {"orgId": "101", "tblId": "DT_1BPA401", "type": "ITM"}, KOS_INFO)
                       + call("q2", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data",
                              {"orgId": "101", "tblId": "DT_1BPA002", "itmId": "T10", "objL1": "1", "objL2": "33+32+31+42+60", "prdSe": "Y",
                               "startPrdDe": "2025", "endPrdDe": "2030"}, KOS_DATA)
                       + say("65세 이상 인구 비중은 2025년 20.3%입니다."), KNOWN)
info, data = ev["calls"]
assert "🚨" not in info["result"] and "🚨" not in data["result"], (info["result"], data["result"])
assert info["result"].startswith("분류항목 [DT_1BPA401]"), info["result"]
assert data["result"].startswith("주요 인구지표") and data["result"].endswith("표 30행"), data["result"]
assert data["source"] == "국가통계포털(KOSIS), 「장래인구추계」" and info["source"] == "kosis", (data["source"], info["source"])
assert ev["sources"] == ["국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002)"], ev["sources"]
assert data["table"] == "DT_1BPA002" and info["table"] == "DT_1BPA401" and info["meta"] and not data["meta"]

# 7. 같은 출처의 자료 표 둘: 출처 하나에 표 번호를 모아 붙인다
ev = saia.evidence_for(call("w1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002"}, KOS_DATA)
                       + call("w2", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA101"}, KOS_DATA)
                       + say("중위연령은 46.7세입니다."), KNOWN)
assert ev["sources"] == ["국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002, DT_1BPA101)"], ev["sources"]

# 8. 예전 버전의 대조 함수와 조회 기록 파일은 없다
for gone in ("answer_numbers", "save_lookups", "load_lookups", "file_text", "LOOKUPS_NAME"):
    assert not hasattr(saia, gone), gone

print("근거 한 줄: 게이트·내 도구 MCP의 출처·조회 시각·버전·조건, 대화 도구 제외, 실패한 호출, KOSIS 출처 줄, 같은 출처의 표 번호 모으기")
print("모든 시험 통과")
