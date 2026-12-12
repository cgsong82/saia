"""근거 한 줄: 한 차례에 부른 자료 도구(게이트, 내 도구의 MCP)를 모아 출처·버전·조건을 정리하고, 답의 숫자를 조회 결과와 대조하는지 시험.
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


# 1. 수요 DB 게이트(Claude 꼴 이름): 출처·조회 시각·버전·조건·유의사항을 꺼내고, 숫자를 대조한다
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
# 9. 칸 단위 대조(0.6.7): 값이 같아도 답이 가리키는 시점·항목이 결과의 칸과 다르면 '값만 같음'으로 둔다.
# 2026-12-12 화면에서 계산한 감소율 6.5%가 0~14세 구성비 2063년 값과, 총부양비 44.0이 저위 65세 이상 구성비와 우연히 맞았던 경우
BIG = """## 주요 인구지표(성비인구성장률인구구조부양비 등) / 전국 [DT_1BPA002] (24건)
- **분류1**: 중위 추계(기본 추계: 출산율-중위 / 기대수명-중위 / 국제순이동-중위)
- **항목**: 인구항목

| 분류2 | 시점 | 값 |
| --- | --- | --- |
| 총인구(명) | 2025 | 51820724 |
| 총인구(명) | 2030 | 51942366 |
| 총인구(명) | 2050 | 48431997 |
| 총인구(명) | 2075 | 36911416 |
| 인구성장률 | 2031 | -0.01 |
| 인구성장률 | 2075 | -1.18 |
| - 구성비(%): 0-14세 | 2025 | 10.2 |
| - 구성비(%): 0-14세 | 2063 | 6.5 |
| - 구성비(%): 0-14세 | 2064 | 6.5 |
| - 구성비(%): 65세 이상 | 2025 | 20.3 |
| - 구성비(%): 65세 이상 | 2060 | 44 |
| - 구성비(%): 65세 이상 | 2075 | 46.3 |
| 총부양비 | 2025 | 44.1 |
| 노년부양비 | 2025 | 29.3 |
| 노년부양비 | 2075 | 98.7 |
| 중위연령(세) | 2025 | 46.7 |
| 평균연령(세)-여자 | 2025 | 46.7 |

---
📊 **출처**: 국가통계포털(KOSIS), 「장래인구추계」 — [주요 인구지표](https://kosis.kr/x) `[DT_1BPA002]`
"""
KC = call("b1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002", "startPrdDe": "2025", "endPrdDe": "2075"}, BIG)
ev = saia.evidence_for(KC + say("### 중위 추계 핵심\n- 2050년에는 48,431,997명으로 2025년보다 6.5% 적습니다.\n"
                                "- 65세 이상 구성비는 20.3%에서 46.3%로 높아집니다. 노년부양비는 29.3에서 98.7로, 중위연령은 46.7세가 됩니다.\n"
                                "- 총부양비(2025년 44.0)는 따로 조회하지 않았습니다.\n- 노년부양비는 46.3입니다.\n"
                                "- 인구성장률은 2031년 -0.01%로 처음 마이너스가 되고 2075년 -1.18%입니다. 2075년 총인구는 2025년 대비 -28.8%입니다.\n"
                                "- 2046년에 처음 5,000만 명 아래로 내려갑니다. 표는 DT_1BPA002(기관 101)입니다.\n\n"
                                "### 시나리오별 2075년 총인구\n- 중위 추계는 36,911,416명이고 정점은 2030년입니다.\n\n"
                                "| 구분 | 2025 | 2075 |\n|---|---|---|\n| 총인구 | 51,820,724 | 36,911,416 |\n| 65세 이상 구성비 | 20.3% | 46.3% |\n"), KNOWN)
k = by_key(ev)
assert k["48,431,997"]["ok"] and k["48,431,997"]["ref"] == "총인구(명) · 2050", k["48,431,997"]
assert not k["6.5%"]["ok"] and k["6.5%"]["weak"] == "시점" and "0-14세" in k["6.5%"]["ref"], k["6.5%"]   # 계산한 값이 다른 해의 다른 항목과 우연히 같음
assert k["20.3%"]["ok"] and k["20.3%"]["ref"] == "- 구성비(%): 65세 이상 · 2025" and k["46.3%"]["ref"].endswith("2075"), (k["20.3%"], k["46.3%"])
assert k["29.3"]["ok"] and k["98.7"]["ok"] and k["46.7"]["ok"] and k["46.7"]["ref"] == "중위연령(세) · 2025", k["46.7"]   # 같은 값이 둘이면 이름이 맞는 칸
assert k["44.0"]["weak"] == "시점", k["44.0"]                       # 2025년 총부양비라고 썼는데 값은 2060년 65세 이상 구성비에만 있다
assert k["46.3"]["weak"] == "항목", k["46.3"]                       # 노년부양비라고 썼는데 값은 65세 이상 구성비에만 있다
assert k["-0.01%"]["ok"] and k["-1.18%"]["ok"] and k["-28.8%"]["ok"] is False and "weak" not in k["-28.8%"], (k["-0.01%"], k["-28.8%"])   # 부호 있는 숫자
assert "5,000만" not in k and "101" not in k, list(k)              # 기준선(아래로), 기관 번호
assert k["36,911,416"]["ok"] and k["36,911,416"]["ref"].endswith("2075"), k["36,911,416"]   # 문장에 연도가 없으면 위 머리말의 연도
assert k["51,820,724"]["ok"] and k["51,820,724"]["ref"].endswith("2025")   # 답의 표: 열 머리의 연도
assert ev["weak"] == 3 and ev["unmatched"] == 1, (ev["weak"], ev["unmatched"])

# 9-1. 같은 숫자가 여러 번 나오면 대조한 자리만 표시하도록 자리(occ)를 낸다. 굵은 글씨(**)는 계산식의 곱하기가 아니다
ns = {n["key"]: n["occ"] for n in saia.answer_numbers("노년부양비는 15~64세 100명당 인구입니다. 기준은 100입니다. 증가율 × 100, 값은 **1,737,745**가구, "
                                                       "다시 1,737,745가구, `1,737,745`, [1,737,745](http://x) 2 * 30")}
assert ns == {"100": [1], "1,737,745": [0, 1]}, ns

# 10. 앞선 차례의 조회와 같은 과제의 다른 대화가 한 조회도 대조에 쓴다(이번 차례에 부른 도구가 없어도)
ev = saia.evidence_for(say("2075년 노년부양비는 98.7이고, 기관 101의 표입니다. 2030년 총인구는 51,942,366명입니다."), KNOWN, before=KC + say("조회했습니다."))
k = by_key(ev)
assert ev["calls"] == [] and k["98.7"]["ok"] and k["98.7"]["prior"] == 0 and "101" not in k, ev
assert ev["prior"][0]["tool"] == "kosis_get_data" and ev["prior"][0]["table"] == "DT_1BPA002" and ev["psources"] == ["국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002)"], ev
import tempfile  # noqa: E402
tmp = Path(tempfile.mkdtemp())
proj = {"id": "lk", "path": str(tmp)}
first = saia.evidence_for(KC + say("98.7"), KNOWN)
saia.save_lookups(proj, "chat-a", "앞선 대화", first.pop("_cache"))
assert saia.load_lookups(proj, "chat-a") == []                       # 같은 대화의 조회는 그 대화의 기록에서 읽는다
others = saia.load_lookups(proj, "chat-b")
ev = saia.evidence_for(say("2075년 총인구는 36,911,416명입니다."), KNOWN, others=others)
k = by_key(ev)
assert k["36,911,416"]["ok"] and k["36,911,416"]["prior"] == 0 and ev["prior"][0]["chat"] == "앞선 대화", ev

# 11. 이번 차례에 만든 파일(HTML)의 숫자도 대조한다. 스크립트·스타일의 숫자는 보지 않는다
(tmp / "r.html").write_text("<html><head><style>.a{width:300px;margin:12.5px}</style><script>const d=[1,2,3.75,99.99]</script></head><body>"
                            "<h2>2075년 전망</h2><table><tr><th>구분</th><th>2025</th><th>2075</th></tr>"
                            "<tr><td>총인구</td><td>51,820,724</td><td>36,911,416</td></tr><tr><td>노년부양비</td><td>29.3</td><td>98.8</td></tr></table>"
                            "<p>2050년 총인구는 2025년보다 6.5% 적습니다.</p></body></html>", encoding="utf-8")
tx = saia.file_text(tmp / "r.html")
assert "width" not in tx and "3.75" not in tx and "| 총인구 | 51,820,724 | 36,911,416 |" in tx, tx
ev = saia.evidence_for(KC + say("결과를 r.html에 정리했습니다."), KNOWN, files=[("r.html", tx)])
fv = ev["files"][0]
fk = {m["key"]: m for m in fv["nums"]}
assert fv["path"] == "r.html" and fv["ok"] == 3 and fv["no"] == 1 and fv["weak"] == 1, fv
assert not fk["98.8"]["ok"] and fk["6.5%"]["weak"] == "시점" and fk["51,820,724"]["call"] == 0, fk
assert "_cache" in ev and "cells" not in ev["calls"][0]

# 12. 2026-12-12 테스트 대화에서 고친 것(0.6.9)
# - 연도가 없는 문장의 숫자는 같은 목록 항목의 앞 문장에 나온 연도를 이어 받는다: 「100명이 부양」의 100이 성비(2032년 100)와 일치로 잡혔던 경우
# - 목록·설명을 주는 호출(통계설명자료, 표 확인)의 결과는 표 칸으로 대조하지 않고, 글에서 「31개」처럼 숫자와 단위를 함께 찾는다
SEX = """## 주요 인구지표 / 전국 [DT_1BPA002] (3건)

| 분류2 | 시점 | 값 |
| --- | --- | --- |
| 성비(여자1백명당) | 2032 | 100 |
| 총부양비 | 2061 | 100.9 |
| - 구성비(%): 0-14세 | 2063 | 31 |
"""
META = "통계설명자료 [장래인구추계]\n- 조사항목: 2025~2075년(50년), 시나리오 31개(출산율·기대수명·국제순이동 가정의 조합)\n- 분류 코드 `27`"
ans12 = ("- 이번 추계의 시나리오는 31개예요.\n"
         "- ⚖️ 총부양비가 100을 넘는 시점은 2061년(100.9)이에요. 이때부터 생산연령인구 100명이 부양할 인구가 100명보다 많아져요.\n"
         "- 분류 코드는 27입니다.")
mc = call("m1", "mcp__kosis__kosis_meta", "kosis: kosis_meta", {"statId": "101033"}, META)
dc = call("d1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002"}, SEX)
ev = saia.evidence_for(mc + dc + say(ans12), KNOWN)
k = {m["text"]: m for m in ev["nums"]}
assert k["31"]["ok"] and k["31"]["doc"] == "kosis_meta" and k["31"]["call"] == 0 and k["31"]["from"] == "31개", k["31"]   # 설명 자료의 글에 「31개」
assert k["100.9"]["ok"] and k["100"]["weak"] == "시점" and not k["100"]["ok"], k["100"]   # 2061년을 이어 받아 성비 2032년 100과는 시점이 다름
assert not k["27"]["ok"] and not k["27"].get("weak"), k["27"]                              # 단위가 없는 숫자는 설명 자료의 글에서 찾지 않는다(코드와 헷갈림)
assert "mtext" not in ev["calls"][0] and ev["calls"][0]["meta"]                            # 설명 자료의 글은 사건에 남기지 않는다
nxt = saia.evidence_for(say("앞에서 본 대로 시나리오는 31종입니다."), KNOWN, before=mc + dc + say(ans12))   # 앞 차례의 설명 자료(개수를 세는 말은 바꿔 써도 된다)
assert nxt["nums"][0]["ok"] and nxt["nums"][0]["doc"] == "kosis_meta" and "call" not in nxt["nums"][0], nxt["nums"]
print("설명 자료: 표 칸 대신 글에서 숫자와 단위로 찾음, 같은 목록 항목의 앞 문장 연도를 이어 받음")

# 13. 2026-12-12 오후 테스트(리포트 HTML)에서 고친 것(0.6.10)
POP = """## 주요 인구지표 / 전국 [DT_1BPA002] (7건)

| 분류1 | 분류2 | 시점 | 값 |
| --- | --- | --- | --- |
| 고위 추계 | 총인구(명) | 2025 | 51820724 |
| 고위 추계 | 총인구(명) | 2030 | 52347458 |
| 고위 추계 | 총인구(명) | 2040 | 53027127 |
| 고위 추계 | 인구성장률 | 2061 | -0.71 |
| 중위 추계 | 총부양비 | 2061 | 100.9 |
| 고위 추계 | 총부양비 | 2061 | 98.0 |
| 중위 추계 | 유소년부양비 | 2050 | 14.1 |

KOSIS 데이터를 사용자에게 제시할 때는 아래 형식을 따른다.
- [1순위 규칙] 답변의 맨 처음에 아래 인용구를 그대로 출력한다.
- 정수는 천 단위 쉼표를 넣는다. (예: 1,234,567)
"""
pc = call("p1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002"}, POP)
out13, _, _ = saia._collect_calls(pc, KNOWN)
assert all("답변" not in c[1] and "쉼표" not in c[1] for c in out13[0]["cells"]) and len(out13[0]["cells"]) == 7, out13[0]["cells"]   # 표가 있으면 표 밖의 안내문은 칸으로 읽지 않는다
html = """<html><body><h2>총인구</h2>
<table><tr><th>총인구(명)</th><th>2025</th><th>2030</th><th>2040</th><th>정점 연도</th><th>2075년 증감률(주1)</th></tr>
<tr><td>고위 추계</td><td>51,820,724</td><td>52,347,458</td><td>53,027,127</td><td>2040년</td><td>−14.7%</td></tr></table>
<p>주1) 2025년 대비 증감률은 이 정리에서 직접 계산한 값입니다.</p>
<table><tr><th rowspan="2">지표</th><th colspan="2">2061년</th></tr><tr><th>고위</th><th>중위</th></tr>
<tr><td>총부양비</td><td>98.0</td><td>100.9</td></tr></table>
<p>2061년에 처음 100을 넘음(100.9). 15-64세 인구는 2025년 대비 −51.9%(주1)로 줄어듭니다.</p>
<p>고위 추계는 2060년대 초 −0.71%를 바닥으로 감소 폭이 줄어듭니다. 유소년부양비는 13~15 사이에서 큰 변화가 없고, 시나리오 차이는 2.5 이내입니다.</p>
<p>앞선 정리(20261212_장래인구추계_정리.html)에서 달라진 점</p></body></html>"""
hp = Path(tempfile.mkdtemp()) / "report.html"
hp.write_text(html, encoding="utf-8")
ft = saia.file_text(hp)
assert "| 지표 | 2061년 | 2061년 |" in ft, ft   # 여러 열에 걸친 머리 칸은 되풀이해 열 자리를 맞춘다
ev = saia.evidence_for(pc + say("리포트를 만들었습니다."), KNOWN, files=[("report.html", ft)])
fk = {m["text"]: m for m in ev["files"][0]["nums"]}
assert fk["52,347,458"]["ok"] and fk["53,027,127"]["ok"], fk["52,347,458"]   # 행에 「2040년」 칸이 있어도 값은 열 머리의 해(2030)를 가리킨다
assert fk["-0.71%"]["ok"] and fk["100.9"]["ok"] and not fk["100.9"].get("weak"), (fk["-0.71%"], fk["100.9"])   # 2060년대 = 2061년, 안내문 낱말(「처음」)로 항목을 의심하지 않는다
for gone in ("-14.7%", "-51.9%", "13", "15", "2.5", "20261212"):   # 주에 계산했다고 밝힌 값, 어림 범위, 「이내」, 파일 이름의 날짜는 대조하지 않는다
    assert gone not in fk, (gone, sorted(fk))
assert ev["files"][0]["no"] == 0 and ev["files"][0]["weak"] == 0, ev["files"][0]
print("리포트 파일: 열 머리 연도 우선, 여러 열 머리 칸, 2060년대, 계산했다고 밝힌 값·어림 범위·날짜 제외, 결과 끝 안내문 무시")
print("칸 단위 대조: 시점·항목이 다른 '값만 같음', 같은 값 가운데 이름이 맞는 칸, 부호 있는 숫자, 기준선·기관 번호 제외, 머리말·답 표의 연도,")
print("            앞선 차례와 다른 대화의 조회, 결과 파일(HTML)의 숫자")
print("근거: 게이트 출처·버전·조건·유의사항, 단위와 자릿수를 맞춘 숫자 대조, 연도·번호·조건 숫자 제외, MCP 도구, 대화 도구 제외, 조회 없는 숫자, 실제 KOSIS 응답")
print("모든 시험 통과")
