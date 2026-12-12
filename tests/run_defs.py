"""자료 정의(과제 폴더의 definitions.md): 읽기(자료 표), 저장, 근거에서 자료 더하기, 대화에 함께 보내기(바뀔 때만),
차례 안의 변경 기록, 근거 줄의 과제 자료 대조."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
SYN = (DATA / "gate_synthpop.json").read_text(encoding="utf-8")
KOS = (DATA / "kosis_get_data.md").read_text(encoding="utf-8")
KNOWN = {"saia-synthpop", "kosis"}

root = Path(tempfile.mkdtemp(prefix="saia-defs-"))
(root / "p").mkdir()
(root / "e").mkdir()
PROJ = {"p1": {"id": "p1", "name": "기초연금", "path": str(root / "p")},
        "e1": {"id": "e1", "name": "pension", "path": str(root / "e"), "lang": "en"},
        "c1": {"id": "c1", "name": "대화", "path": str(root), "kind": "chats"}}
saia.project_by_id = lambda pid: PROJ.get(pid)

# 1. 읽기: 한국어와 영어 머리말, 자료 표의 버전과 표
p = saia.parse_defs("# 자료 정의\n## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB | g3-0.5 | |\n| 국가통계포털(KOSIS), 「장래인구추계」 | | DT_1BPA002, DT_1BPA101 |\n"
                    "## 용어\n- 빈곤율: 처분가능소득 중위 50% 미만\n## 단위와 표기\n- 금액은 억 원\n")
assert p["data"] == [{"name": "수요 DB", "release": "g3-0.5", "tables": []},
                     {"name": "국가통계포털(KOSIS), 「장래인구추계」", "release": "", "tables": ["DT_1BPA002", "DT_1BPA101"]}], p
assert p["terms"] == ["빈곤율: 처분가능소득 중위 50% 미만"] and p["notation"] == ["금액은 억 원"]
e = saia.parse_defs("# Data definitions\n## Data and versions\n| Data | Version | Tables |\n|---|---|---|\n| Demand DB | g3-0.5 | T1 |\n## Terms\n- Poverty rate: below 50% of median\n")
assert e["data"][0] == {"name": "Demand DB", "release": "g3-0.5", "tables": ["T1"]} and e["terms"]
b = saia.parse_defs("## 쓰는 자료와 버전\n- 수요 DB | 버전: g3-0.5\n")   # 표 밖의 줄은 자료로 읽지 않는다
assert b["data"] == [] and b["notes"] == ["수요 DB | 버전: g3-0.5"], b
# 1-1. 자료 표: 표의 줄만 자료로 읽고, 표 밖의 줄은 설명(notes)으로 둔다. 표 칸의 괄호 설명과 「-」는 뺀다
t = saia.parse_defs("# 자료 정의\n## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n"
                    "| 국가통계포털(KOSIS), 「장래인구추계」 | 2025년 기준(2026 공표) | DT_1BPA002 (주요 인구지표, 전국), DT_1BPA101 |\n"
                    "| 수요 DB | g3-0.5 | - |\n\n- 버전: 2025년 인구총조사 기반\n- 기본 추계는 중위 추계\n- kosis\n## 용어\n노년부양비: 15~64세 100명당 65세 이상\n")
assert t["data"] == [{"name": "국가통계포털(KOSIS), 「장래인구추계」", "release": "2025년 기준(2026 공표)", "tables": ["DT_1BPA002", "DT_1BPA101"]},
                     {"name": "수요 DB", "release": "g3-0.5", "tables": []}], t["data"]
assert t["notes"] == ["버전: 2025년 인구총조사 기반", "기본 추계는 중위 추계", "kosis"] and t["terms"] == ["노년부양비: 15~64세 100명당 65세 이상"], t
t2 = saia.parse_defs("## 쓰는 자료와 버전\n| 표 | 자료 |\n|---|---|\n| T9 | 수요 DB |\n")   # 열 순서가 달라도 머리 줄로 찾는다
assert t2["data"] == [{"name": "수요 DB", "release": "", "tables": ["T9"]}], t2
assert saia.parse_defs(saia.DEFS_TEMPLATE["ko"])["count"] == 0 and saia.parse_defs(saia.DEFS_TEMPLATE["en"])["data"] == []

# 2. 파일이 없으면 과제 언어의 틀을 돌려주고, 일반 대화에서는 쓰지 않는다
i = saia.defs_info("p1")
assert not i["exists"] and i["text"].startswith("# 자료 정의") and "## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n" in i["text"]
assert saia.defs_info("e1")["text"].startswith("# Data definitions")
try:
    saia.defs_info("c1")
    raise AssertionError("일반 대화에서는 자료 정의를 쓰지 않는다")
except ValueError:
    pass

# 3. 근거에서 더하기: 파일이 없으면 틀의 자료 표에 넣고, 같은 이름이면 표 번호를 보탠다
i = saia.add_defs("p1", [{"name": "수요 DB(인구·가구 v3)", "release": "g3-0.5", "tables": []},
                         {"name": "국가통계포털(KOSIS), 「장래인구추계」", "release": "", "tables": ["DT_1BPA002"]}])
txt = (root / "p" / "definitions.md").read_text(encoding="utf-8")
assert i["exists"] and i["added"] == 2 and ("| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB(인구·가구 v3) | g3-0.5 |  |\n"
                                           "| 국가통계포털(KOSIS), 「장래인구추계」 |  | DT_1BPA002 |\n\n## 용어") in txt, txt
i = saia.add_defs("p1", [{"name": "국가통계포털(KOSIS), 「장래인구추계」", "tables": ["DT_1BPA101", "DT_1BPA002"]}])
assert i["parsed"]["data"][1]["tables"] == ["DT_1BPA002", "DT_1BPA101"] and i["added"] == 1, i["parsed"]
assert saia.add_defs("p1", [{"name": "수요 DB(인구·가구 v3)", "release": "g3-0.6"}])["added"] == 0   # 이미 고정한 버전은 바꾸지 않는다
i = saia.add_defs("e1", [{"name": "Demand DB", "release": "g3-0.5", "tables": ["T1"]}])
assert "| Data | Version | Tables |\n|---|---|---|\n| Demand DB | g3-0.5 | T1 |\n" in (root / "e" / "definitions.md").read_text(encoding="utf-8")
# 3-1. 사람이 표 없이 쓴 파일: 새 자료는 머리말 아래에 새로 만든 표에 넣고, 적어 둔 줄은 그대로 둔다. 고치기 창에는 표를 미리 넣어 보인다
(root / "o").mkdir()
PROJ["o1"] = {"id": "o1", "name": "표 없음", "path": str(root / "o")}
(root / "o" / "definitions.md").write_text("# 자료 정의\n\n## 쓰는 자료와 버전\n- 중위 추계를 쓴다\n\n## 용어\n", encoding="utf-8")
assert "## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n\n- 중위 추계를 쓴다" in saia.defs_info("o1")["edit"]
i = saia.add_defs("o1", [{"name": "KOSIS", "tables": ["DT_1BPA101"]}, {"name": "수요 DB", "release": "g3-0.5", "tables": []}])
otxt = (root / "o" / "definitions.md").read_text(encoding="utf-8")
assert i["added"] == 2 and "## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n| KOSIS |  | DT_1BPA101 |\n| 수요 DB | g3-0.5 |  |\n\n- 중위 추계를 쓴다" in otxt, otxt

# 4. 대화에 함께 보내기: 처음 한 번, 바뀌면 다시
class FakeChat:
    def __init__(self, proj):
        self.project, self.events = proj, []

    def emit(self, kind, **data):
        self.events.append({"kind": kind, **data})


ch = FakeChat(PROJ["p1"])
n1 = saia.defs_note(ch)
assert n1.startswith("[과제 자료 정의: definitions.md]") and "| 수요 DB(인구·가구 v3) | g3-0.5 |" in n1 and ch.events[-1]["kind"] == "defs_note", n1
assert "사람이 고쳐 달라고 할 때만 고치고" in n1
assert saia.defs_note(ch) == ""   # 같은 내용은 다시 보내지 않는다
saia.save_defs("p1", txt + "## 용어\n- 빈곤율: 처분가능소득 중위 50% 미만\n")
assert "빈곤율" in saia.defs_note(ch) and len([x for x in ch.events if x["kind"] == "defs_note"]) == 2
assert saia.defs_note(FakeChat(PROJ["c1"])) == "" and saia.defs_for_chat(FakeChat(PROJ["c1"])) is None
# 4-1. 차례 안의 변경: 바뀐 줄을 남기고, 이 대화의 에이전트가 이미 아는 내용이므로 다음 글에 다시 보내지 않는다
before = saia.defs_text(ch)
assert saia.defs_change(ch, before) is None   # 바뀌지 않으면 남기지 않는다
saia.save_defs("p1", before.replace("| 수요 DB(인구·가구 v3) | g3-0.5 |  |", "| 수요 DB(인구·가구 v3) | g3-0.6 |  |"))
dc = saia.defs_change(ch, before)
assert dc and dc["added"] == ["| 수요 DB(인구·가구 v3) | g3-0.6 |  |"] and dc["removed"] == ["| 수요 DB(인구·가구 v3) | g3-0.5 |  |"], dc
assert ch.events[-1]["kind"] == "defs_change" and saia.defs_note(ch) == ""
assert saia.defs_text(FakeChat(PROJ["c1"])) is None and saia.defs_change(FakeChat(PROJ["c1"]), None) is None
saia.save_defs("p1", "x" * (saia.DEFS_MAX + 500))
assert "나머지는 definitions.md 파일에 있다" in saia.defs_note(ch)
# 4-2. 비어 있는 정의(0.6.9): 앱이 읽는 틀을 대화마다 한 번 보내고, 대화에는 알리지 않는다(empty). 내용이 생기면 보통대로 보낸다
(root / "z").mkdir()
PROJ["z1"] = {"id": "z1", "name": "빈 정의", "path": str(root / "z")}
cz = FakeChat(PROJ["z1"])
nz = saia.defs_note(cz)
assert "아직 비어 있다" in nz and "## 쓰는 자료와 버전" in nz and "| 자료 | 버전 | 표 |" in nz and cz.events[-1] == {"kind": "defs_note", "hash": "empty", "empty": True}, nz
assert saia.defs_note(cz) == ""                                       # 한 번만
(root / "z" / "definitions.md").write_text("", encoding="utf-8")
assert saia.defs_note(cz) == ""                                       # 빈 파일도 같은 틀이다
# 4-3. 자료 표가 없는 정의: 에이전트가 제 구성으로 적으면(2026-12-12 테스트의 「## 1. 자료·판」 표) 바뀐 줄 알림과 자료 창에 표가 없다고 알린다
before = saia.defs_text(cz)
own = "# 정의\n\n## 1. 자료·판\n\n| 항목 | 정의 | 근거 |\n| --- | --- | --- |\n| 자료 | 장래인구추계, 통계표 DT_1BPA002 | KOSIS |\n\n## 4. 용어 구분\n- 중위 추계는 시나리오다\n"
(root / "z" / "definitions.md").write_text(own, encoding="utf-8")
dz = saia.defs_change(cz, before)
assert dz["no_table"] and not saia.defs_has_table(own) and saia.defs_info("z1")["no_table"], dz
assert "앱이 읽는 「쓰는 자료와 버전」 표가 아직 없다" in saia.defs_note(FakeChat(PROJ["z1"]))
assert "## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |" in saia.defs_info("z1")["edit"]   # 고치기 창에는 표가 들어간 틀을 보인다
assert saia.defs_has_table(saia.DEFS_TEMPLATE["ko"]) and not saia.defs_info("e1")["no_table"]   # 비어 있는 표도 표가 있는 것으로 본다
dz2 = saia.defs_change(cz, own)
assert dz2 is None
(root / "z" / "definitions.md").write_text(own + "\n## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n| KOSIS 장래인구추계 | 2025년 기준 | DT_1BPA002 |\n", encoding="utf-8")
dz3 = saia.defs_change(cz, own)
assert dz3 and "no_table" not in dz3, dz3


# 5. 근거 줄의 과제 자료 대조
def call(cid, name, title, raw, text):
    return [{"kind": "update", "t": 1796000000.0, "update": {"sessionUpdate": "tool_call", "toolCallId": cid, "name": name, "title": title, "kind": "other",
                                                             "rawInput": raw, "status": "pending"}},
            {"kind": "update", "t": 1796000000.0, "update": {"sessionUpdate": "tool_call_update", "toolCallId": cid, "status": "completed",
                                                             "content": [{"type": "content", "content": {"type": "text", "text": text}}]}}]


def say(text):
    return [{"kind": "update", "t": 1796000001.0, "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}]


turn = (call("g1", "mcp__saia-synthpop__count", "saia-synthpop: count", {"year": 2020}, SYN)
        + call("k1", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"orgId": "101", "tblId": "DT_1BPA002"}, KOS)
        + call("k0", "mcp__kosis__kosis_table_info", "kosis: kosis_table_info", {"orgId": "101", "tblId": "DT_1BPA401"}, "## 분류항목 [DT_1BPA401]")
        + say("2020년 65세 이상 1인 가구는 1,737,745가구이고, 2030년 65세 이상 구성비는 25.1%입니다."))


def defs(text):
    return {"exists": True, "text": text, "parsed": saia.parse_defs(text)}


assert "defs" not in saia.evidence_for(turn, KNOWN)   # 일반 대화(정의 없음)
ev = saia.evidence_for(turn, KNOWN, {"exists": False, "text": "", "parsed": saia.parse_defs("")})
assert ev["defs"]["checks"] == [] and not ev["defs"]["has"], ev["defs"]   # 과제인데 정의가 아직 없으면 대조하지 않고, 더할 자료만 모은다
assert ev["defs"]["add"] == [{"name": "수요 DB(인구·가구 v3)", "release": "g3-0.5", "tables": []},
                             {"name": "국가통계포털(KOSIS), 「장래인구추계」", "release": "", "tables": ["DT_1BPA002"]}], ev["defs"]["add"]
ok = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 버전\n| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB | g3-0.5 | |\n| KOSIS | | DT_1BPA002 |\n"))["defs"]
assert ok["has"] and [c["ok"] for c in ok["checks"]] == [True, True] and ok["add"] == [], ok
assert ok["checks"][0]["text"] == "버전 g3-0.5: 과제에 고정한 버전과 같습니다" and ok["checks"][1]["text"] == "표 DT_1BPA002: 과제 자료 목록에 있습니다"
bad = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 버전\n| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB | g3-0.6 | |\n| KOSIS | | DT_1BPA101 |\n"))["defs"]
assert [(c["ok"], c["text"]) for c in bad["checks"]] == [(False, "버전: 과제는 g3-0.6, 이번 조회는 g3-0.5"), (False, "표 DT_1BPA002는 과제 자료 목록에 없습니다")], bad
assert bad["add"] == [{"name": "KOSIS", "release": "", "tables": ["DT_1BPA002"]}], bad["add"]   # 표 구조만 본 DT_1BPA401은 넣지 않는다
miss = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 버전\n| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB | | |\n- KOSIS를 쓴다\n"))["defs"]
assert [(c["ok"], c["text"]) for c in miss["checks"]] == [(True, "수요 DB: 과제 자료 목록에 있습니다"),
                                                         (False, "국가통계포털(KOSIS), 「장래인구추계」: 과제 자료 목록에 없는 자료입니다")], miss
# KOSIS 결과에는 버전 정보가 없으므로, 과제에 버전을 적어 두어도 다르다고 하지 않고 확인하지 못했다고 한다
na = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 버전\n| 자료 | 버전 | 표 |\n|---|---|---|\n| 수요 DB | g3-0.5 | |\n| KOSIS | 2025년 기준 | DT_1BPA002 |\n"))["defs"]
assert (None, "버전 2025년 기준: 조회 결과에 버전 정보가 없어 확인하지 못했습니다") in [(c["ok"], c["text"]) for c in na["checks"]] and not any(c["ok"] is False for c in na["checks"]), na
# 출처 이름이 없는 호출(결과에 출처 줄이 없음)은 서버 이름(kosis)으로 목록에 더하지 않는다
bare = call("k2", "mcp__kosis__kosis_get_data", "kosis: kosis_get_data", {"tblId": "DT_X"}, "## 표 [DT_X] (1건)\n| 구분 | 값 |\n|---|---|\n| 전국 | 7 |\n") + say("값은 7입니다.")
nb = saia.evidence_for(bare, KNOWN, {"exists": False, "text": "", "parsed": saia.parse_defs("")})["defs"]
assert nb["add"] == [] and nb["checks"] == [], nb
json.dumps(bad, ensure_ascii=False)
print("자료 정의: 읽기(자료 표, 한국어·영어), 틀, 일반 대화 제외, 근거에서 더하기와 합치기(표 없는 파일 포함), 대화에 함께 보내기(바뀔 때만),")
print("          차례 안의 변경 기록, 버전·표·목록 대조(버전 정보 없는 결과, 출처 이름 없는 호출), 빈 정의의 틀, 자료 표가 없는 정의 알림")
print("모든 시험 통과")
