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

# 7. 실제 KOSIS 응답(마크다운): 안내문은 결과 요약에서 빼고, 분류 코드(`31` 등)와 표 구조 호출보다 자료 호출의 값과 먼저 맞춘다
ans = ("> ⚠️ **시범서비스 안내**\n> 본 서비스는 국가통계포털(KOSIS) 기반 시범서비스입니다.\n\n"
       "이번 추계는 31개 시나리오로 공표했고, 시나리오는 모두 28개입니다.\n\n"
       "| 연도 | 65세 이상 구성비(%) | 노년부양비 | 중위연령(세) |\n| --- | --- | --- | --- |\n| 2025 | 20.3 | 29.3 | 46.7 |\n| 2030 | 25.1 | 38.0 | 49.5 |\n\n"
       "65세 이상 인구 비중은 2025년 20.3%에서 2030년 25.1%로 높아집니다. 노년부양비는 2030년에 38.0으로, 생산연령인구 100명이 노인 약 38명을 부양합니다. "
       "2026년 노년부양비는 31입니다.")
ev = saia.evidence_for(call("q1", "mcp__kosis__kosis_table_info", "kosis: kosis_table_info", {"orgId": "101", "tblId": "DT_1BPA401", "type": "ITM"}, KOS_INFO)
                       + call("q2", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data",
                              {"orgId": "101", "tblId": "DT_1BPA002", "itmId": "T10", "objL1": "1", "objL2": "33+32+31+42+60", "prdSe": "Y",
                               "startPrdDe": "2025", "endPrdDe": "2030"}, KOS_DATA)
                       + say(ans), KNOWN)
info, data = ev["calls"]
assert "🚨" not in info["result"] and "🚨" not in data["result"], (info["result"], data["result"])
assert info["result"].startswith("분류항목 [DT_1BPA401]"), info["result"]
assert data["result"].startswith("주요 인구지표") and data["result"].endswith("표 30행"), data["result"]
assert data["source"] == "국가통계포털(KOSIS), 「장래인구추계」" and info["source"] == "kosis", (data["source"], info["source"])
assert ev["sources"] == ["국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002)"], ev["sources"]   # 출처를 밝힌 호출이 있으면 같은 서버의 이름만 있는 호출은 따로 넣지 않고, 표 구조를 본 표(DT_1BPA401)의 번호는 넣지 않는다
assert data["table"] == "DT_1BPA002" and info["table"] == "DT_1BPA401" and info["meta"] and not data["meta"]
k = {m["text"]: m for m in ev["nums"]}
assert "65" not in k, list(k)                                         # 「65세 이상」은 나이 구간이지 값이 아니다
for t in ("20.3", "25.1", "29.3", "46.7", "49.5", "38.0"):
    assert k[t]["ok"] and k[t]["call"] == 1, (t, k[t])                   # 자료 호출(get_data)의 값
assert k["38.0"]["from"] == "38" and k["38"]["ok"], (k["38.0"], k.get("38"))   # 「약 38명」은 반올림해 쓴 값으로 본다
assert k["20.3%"]["ok"] and k["20.3%"]["call"] == 1
assert k["28"]["ok"] and k["28"]["call"] == 0, k["28"]               # 「28건」(시나리오 수)은 표 구조 호출에만 있다
assert not k["31"]["ok"], k["31"]                                      # 분류 코드 `31`이나 31.3(반올림)과 맞추지 않는다: 정수는 그대로 같아야 한다
assert not k["100"]["ok"]

# 7-1. 나이 구간(0~14세, 15~64세), 비율의 기준 수(100명당), 기준선(40%를 넘는다)은 대조하지 않는다. 계산한 차이·비율은 찾지 못함으로 남는다
ns = [n["text"] for n in saia.answer_numbers("총부양비는 15~64세 100명당 부양할 0~14세와 65세 이상 인구입니다. 65세 이상 구성비는 어느 가정에서도 2075년에 40%를 넘습니다. "
                                              "고령인구 비율이 20%를 넘어서고, 인구 1,000명당 3.5명입니다. 2075년 총인구는 14,909,308명(28.8%) 적습니다. 15-64세 인구는 46.9%입니다.")]
assert ns == ["3.5", "14,909,308", "28.8%", "46.9%"], ns

# 7-2. 값이 0인 결과(인구성장률 0.00)도 맞춘다
ev = saia.evidence_for(call("z1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"tblId": "DT_1BPA002"},
                            "## 주요 인구지표 [DT_1BPA002]\n| 시점 | 값 |\n| --- | --- |\n| 2040 | 0 |\n| 2041 | 0.02 |")
                       + say("인구성장률은 2040년 0.00, 2041년 0.02입니다."), KNOWN)
assert {m["text"]: m["ok"] for m in ev["nums"]} == {"0.00": True, "0.02": True}, ev["nums"]

# 8. 같은 출처의 자료 표 둘: 출처 하나에 표 번호를 모아 붙인다
ev = saia.evidence_for(call("w1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002"}, KOS_DATA)
                       + call("w2", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA101"}, KOS_DATA)
                       + say("중위연령은 46.7세입니다."), KNOWN)
assert ev["sources"] == ["국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002, DT_1BPA101)"], ev["sources"]
print("근거: 게이트 출처·판·조건·유의사항, 단위와 자릿수를 맞춘 숫자 대조, 연도·번호·조건 숫자 제외, MCP 도구, 대화 도구 제외, 조회 없는 숫자, 실제 KOSIS 응답")
print("모든 시험 통과")
