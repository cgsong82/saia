"""자료 정의(과제 폴더의 definitions.md): 읽기, 저장, 근거에서 자료 더하기, 대화에 함께 보내기(바뀔 때만), 근거 줄의 과제 자료 대조."""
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

# 1. 읽기: 한국어와 영어 머리말, 자료 줄의 판과 표
p = saia.parse_defs("# 자료 정의\n## 쓰는 자료와 판\n- 수요 DB | 판: g3-0.5\n- 국가통계포털(KOSIS), 「장래인구추계」 | 표: DT_1BPA002, DT_1BPA101\n"
                    "## 용어\n- 빈곤율: 처분가능소득 중위 50% 미만\n## 단위와 표기\n- 금액은 억 원\n")
assert p["data"] == [{"name": "수요 DB", "release": "g3-0.5", "tables": []},
                     {"name": "국가통계포털(KOSIS), 「장래인구추계」", "release": "", "tables": ["DT_1BPA002", "DT_1BPA101"]}], p
assert p["terms"] == ["빈곤율: 처분가능소득 중위 50% 미만"] and p["notation"] == ["금액은 억 원"]
e = saia.parse_defs("# Data definitions\n## Data and releases\n- Demand DB | release: g3-0.5 | tables: T1\n## Terms\n- Poverty rate: below 50% of median\n")
assert e["data"][0] == {"name": "Demand DB", "release": "g3-0.5", "tables": ["T1"]} and e["terms"]

# 2. 파일이 없으면 과제 언어의 틀을 돌려주고, 일반 대화에서는 쓰지 않는다
i = saia.defs_info("p1")
assert not i["exists"] and i["text"].startswith("# 자료 정의") and "## 쓰는 자료와 판" in i["text"]
assert saia.defs_info("e1")["text"].startswith("# Data definitions")
try:
    saia.defs_info("c1")
    raise AssertionError("일반 대화에서는 자료 정의를 쓰지 않는다")
except ValueError:
    pass

# 3. 근거에서 더하기: 파일이 없으면 틀에 넣고, 같은 이름이면 표 번호를 보탠다
i = saia.add_defs("p1", [{"name": "수요 DB(인구·가구 v3)", "release": "g3-0.5", "tables": []},
                         {"name": "국가통계포털(KOSIS), 「장래인구추계」", "release": "", "tables": ["DT_1BPA002"]}])
txt = (root / "p" / "definitions.md").read_text(encoding="utf-8")
assert i["exists"] and i["added"] == 2 and "- 수요 DB(인구·가구 v3) | 판: g3-0.5\n- 국가통계포털(KOSIS), 「장래인구추계」 | 표: DT_1BPA002\n" in txt, txt
assert txt.index("## 쓰는 자료와 판") < txt.index("- 수요 DB") < txt.index("## 용어") and "DT_1BPA002\n\n## 용어" in txt, txt
i = saia.add_defs("p1", [{"name": "국가통계포털(KOSIS), 「장래인구추계」", "tables": ["DT_1BPA101", "DT_1BPA002"]}])
assert i["parsed"]["data"][1]["tables"] == ["DT_1BPA002", "DT_1BPA101"] and i["added"] == 1, i["parsed"]
assert saia.add_defs("p1", [{"name": "수요 DB(인구·가구 v3)", "release": "g3-0.6"}])["added"] == 0   # 이미 고정한 판은 바꾸지 않는다
i = saia.add_defs("e1", [{"name": "Demand DB", "release": "g3-0.5", "tables": ["T1"]}])
assert "- Demand DB | release: g3-0.5 | tables: T1" in (root / "e" / "definitions.md").read_text(encoding="utf-8")

# 4. 대화에 함께 보내기: 처음 한 번, 바뀌면 다시
class FakeChat:
    def __init__(self, proj):
        self.project, self.events = proj, []

    def emit(self, kind, **data):
        self.events.append({"kind": kind, **data})


ch = FakeChat(PROJ["p1"])
n1 = saia.defs_note(ch)
assert n1.startswith("[과제 자료 정의: definitions.md]") and "판: g3-0.5" in n1 and ch.events[-1]["kind"] == "defs_note", n1
assert saia.defs_note(ch) == ""   # 같은 판은 다시 보내지 않는다
saia.save_defs("p1", txt + "## 용어\n- 빈곤율: 처분가능소득 중위 50% 미만\n")
assert "빈곤율" in saia.defs_note(ch) and len([x for x in ch.events if x["kind"] == "defs_note"]) == 2
assert saia.defs_note(FakeChat(PROJ["c1"])) == "" and saia.defs_for_chat(FakeChat(PROJ["c1"])) is None
saia.save_defs("p1", "x" * (saia.DEFS_MAX + 500))
assert "나머지는 definitions.md 파일에 있다" in saia.defs_note(ch)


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
ok = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 판\n- 수요 DB | 판: g3-0.5\n- KOSIS | 표: DT_1BPA002\n"))["defs"]
assert ok["has"] and [c["ok"] for c in ok["checks"]] == [True, True] and ok["add"] == [], ok
assert ok["checks"][0]["text"] == "판 g3-0.5: 과제에 고정한 판과 같습니다" and ok["checks"][1]["text"] == "표 DT_1BPA002: 과제 자료 목록에 있습니다"
bad = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 판\n- 수요 DB | 판: g3-0.6\n- KOSIS | 표: DT_1BPA101\n"))["defs"]
assert [(c["ok"], c["text"]) for c in bad["checks"]] == [(False, "판: 과제는 g3-0.6, 이번 조회는 g3-0.5"), (False, "표 DT_1BPA002는 과제 자료 목록에 없습니다")], bad
assert bad["add"] == [{"name": "KOSIS", "release": "", "tables": ["DT_1BPA002"]}], bad["add"]   # 표 구조만 본 DT_1BPA401은 넣지 않는다
miss = saia.evidence_for(turn, KNOWN, defs("## 쓰는 자료와 판\n- 수요 DB\n"))["defs"]
assert (False, "국가통계포털(KOSIS), 「장래인구추계」: 과제 자료 목록에 없는 자료입니다") in [(c["ok"], c["text"]) for c in miss["checks"]], miss
assert not any("판" in c["text"] for c in miss["checks"])   # 판을 고정하지 않은 자료는 판을 따지지 않는다
json.dumps(bad, ensure_ascii=False)
print("자료 정의: 읽기(한국어·영어), 틀, 일반 대화 제외, 근거에서 더하기와 합치기, 대화에 함께 보내기(바뀔 때만), 판·표·목록 대조")
print("모든 시험 통과")
