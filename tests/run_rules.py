"""지침과 기억: 지침(글과 붙인 md 파일)을 고른 에이전트의 지시 파일 구간에만 옮겨 적고(구간 밖은 그대로),
에이전트가 도구로 남긴 기억도 같은 구간에 싣는지, 한도와 켜기·끄기를 지키는지 시험."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402

tmp = Path(tempfile.mkdtemp())
saia.RULES_FILE = tmp / "runtime" / "my-rules.md"
saia.RULES_STATE = tmp / "runtime" / "my-rules.json"
saia.MEMORY_FILE = tmp / "runtime" / "my-memory.json"
saia.RULES_DIR = tmp / "runtime" / "instructions"
for aid, name in (("claude", "claude-home/CLAUDE.md"), ("codex", "codex-home/AGENTS.md"), ("local", "opencode-home/AGENTS.md")):
    saia.CFG["agents"].setdefault(aid, dict(saia.KNOWN_AGENTS[aid]))["rules_file"] = str(tmp / name)
saia.CFG["agents"]["gemini"] = dict(saia.KNOWN_AGENTS["gemini"])   # 전용 폴더가 없는 에이전트는 대상이 아니다
cl, cx, oc = (saia.rules_path(a) for a in ("claude", "codex", "local"))


def expect_error(fn, *a, has=""):
    try:
        fn(*a)
    except ValueError as e:
        assert has in str(e), str(e)
        return str(e)
    raise AssertionError("오류가 나야 한다")


# 1. 처음에는 지침이 비어 있고, 세 에이전트가 대상이며, 빈 지침을 저장하면 파일을 만들지 않는다
info = saia.rules_info()
assert not info["saved"] and info["text"] == "" and info["files"] == [], info
assert [a["id"] for a in info["agents"]] == ["claude", "codex", "local"] and all(a["on"] for a in info["agents"])
assert info["memory"]["enabled"] and info["memory"]["items"] == [] and info["memory"]["max"] == 4000
saia.save_rules("  \n")
assert not cl.exists() and not cx.exists() and not oc.exists() and saia.RULES_FILE.read_text(encoding="utf-8") == ""

# 2. 지침은 쓴 그대로 저장한다(0.5.2에서 '## 제목'으로 나눠 쓴 글도 그대로)
text = "## 답하는 방식\n대답은 한국어로 한다.\n\n통계청은 「국가데이터처」로 쓴다.\n"
info = saia.save_rules(text, ["claude", "codex"])
assert saia.RULES_FILE.read_text(encoding="utf-8") == text and info["text"] == text and info["chars"] == len("대답은 한국어로 한다.\n통계청은 「국가데이터처」로 쓴다.")

# 3. 사람이 이미 적어 둔 Codex 지시 파일은 구간 밖에 그대로 남고, 고르지 않은 에이전트에는 적지 않는다
cx.write_text("# 내가 직접 쓴 지시\n- 커밋 메시지는 영어로\n" + cx.read_text(encoding="utf-8"), encoding="utf-8")
saia.save_rules("짧게, 한국어로 답한다.", ["claude", "codex"])
x = cx.read_text(encoding="utf-8")
assert x.count(saia.RULES_BEGIN) == 1 and "짧게, 한국어로" in x and "커밋 메시지는 영어로" in x and "과제 규칙을 따른다" in x, x
assert "# 내 지침" in x and not oc.exists()

# 4. 대화에서 고른 문장은 지침 끝에 한 줄로 더한다
info = saia.add_rule("  표 제목에는 <표 1>처럼\n번호를 붙인다  ")
assert info["text"].rstrip().endswith("- 표 제목에는 <표 1>처럼 번호를 붙인다"), info["text"]
assert "<표 1>처럼 번호를 붙인다" in cl.read_text(encoding="utf-8")
expect_error(saia.add_rule, "   ", has="비어")

# 4b. md 파일을 붙이면 지침 다음에 함께 실리고, 글자 수에 더해지며, 떼면 빠진다. md·txt만 받는다
import base64  # noqa: E402
guide = "# 문체 지침\n문장은 서술어로 맺는다.\n"
info = saia.add_rule_file("문체.md", "data:text/markdown;base64," + base64.b64encode(guide.encode()).decode())
assert [f["name"] for f in info["files"]] == ["문체.md"] and info["chars"] > len("짧게, 한국어로 답한다.")
c = cl.read_text(encoding="utf-8")
assert "## 지침 파일: 문체.md\n# 문체 지침\n문장은 서술어로 맺는다." in c and c.index("지침 파일") > c.index("번호를 붙인다"), c
expect_error(saia.add_rule_file, "a.exe", "data:;base64,AAAA", has=".md")
saia.remove_rule_file("문체.md")
assert "문체 지침" not in cl.read_text(encoding="utf-8") and saia.rules_info()["files"] == []
p = tmp / "밖.md"
p.write_text("밖에서 쓴 지침\n", encoding="utf-8")
saia.add_rule_file(path=str(p))
assert "밖에서 쓴 지침" in cl.read_text(encoding="utf-8")
saia.remove_rule_file("밖.md")

# 4c. 지침 파일을 밖(기본 프로그램)에서 고치면 다음 맞추기(새 대화 시작)에서 반영된다
saia.RULES_FILE.write_text(saia.RULES_FILE.read_text(encoding="utf-8") + "- 밖에서 더한 줄\n", encoding="utf-8")
saia.sync_rules()
assert "밖에서 더한 줄" in cl.read_text(encoding="utf-8")


# 5. 기억: 에이전트 도구로 남기면 같은 구간에 [m1]처럼 실리고, 대화에 알림 사건을 남긴다
class FakeChat:
    id, agent_id, role = "c1", "claude", "main"
    events = [{"kind": "user", "text": "연금 추계 표를 만들어 줘. 표 제목은 번호를 붙이고"}]
    emitted = []

    def emit(self, kind, **d):
        self.emitted.append(dict(d, kind=kind))


ch = FakeChat()
names = [t["name"] for t in saia.MEMORY_TOOLS]
assert names == ["remember", "update_memory", "forget"]
out = saia.tool_memory(ch, "remember", {"text": "그림은 Pretendard 글꼴로 만든다."})
assert "[m1]" in out and ch.emitted[-1] == {"kind": "memory", "act": "add", "id": "m1", "text": "그림은 Pretendard 글꼴로 만든다."}
m = saia.memory_info()["items"][0]
assert m["agent"] == "Claude" and m["title"].startswith("연금 추계 표를") and m["chat"] == "c1", m
c = cl.read_text(encoding="utf-8")
assert "## 내 기억" in c and "- [m1] 그림은 Pretendard 글꼴로 만든다." in c and c.index("## 내 기억") > c.index("번호를 붙인다"), c
expect_error(saia.tool_memory, ch, "remember", {"text": "그림은 Pretendard 글꼴로 만든다."}, has="이미")
saia.tool_memory(ch, "update_memory", {"id": "m1", "text": "그림과 표는 Pretendard 글꼴로 만든다."})
assert "- [m1] 그림과 표는 Pretendard" in cl.read_text(encoding="utf-8") and ch.emitted[-1]["act"] == "edit"

# 6. 한도: 항목은 200자, 전체는 4,000자. 넘으면 더하지 않고 합치거나 지우라고 돌려보낸다
expect_error(saia.tool_memory, ch, "remember", {"text": "가" * 201}, has="200자")
saia.CFG["memory"] = {"max_chars": 60, "item_chars": 200}
saia.tool_memory(ch, "remember", {"text": "파일을 지우기 전에는 먼저 묻는다."})
msg = expect_error(saia.tool_memory, ch, "remember", {"text": "결과 파일 이름에는 날짜를 붙인다(예: 20261211)."}, has="가득")
assert "update_memory" in msg and "forget" in msg and "[m2]" in msg, msg
assert len(saia.memory_info()["items"]) == 2
saia.CFG["memory"] = {"max_chars": 4000, "item_chars": 200}

# 6b. 기억해 달라는 요청은 remember 도구로 남기라고 안내하고(작업자 대화와 기억을 끈 때는 안내하지 않음), SAIA 안의 Claude는 자체 자동 기억을 끈다
assert "remember 도구" in saia.memory_note(ch) and "자체의 기억 파일" in saia.memory_note(ch)
assert saia.KNOWN_AGENTS["claude"]["env"].get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") == "1"
assert saia.agent_home("claude") is not None and str(saia.agent_home("claude")).endswith("claude-home"), "전용 폴더는 그대로"

# 7. 작업자 대화는 기억을 바꾸지 못한다
ch.role = "worker"
expect_error(saia.tool_memory, ch, "remember", {"text": "작업자가 남기려는 것"}, has="작업자")
assert saia.memory_note(ch) == ""
ch.role = "main"

# 8. 기억을 규칙으로 옮기면 기억에서 빠지고 규칙 칸에 들어간다. 사람이 직접 더하고 지울 수도 있다
info = saia.mem_to_rule("m2")
assert info["text"].rstrip().endswith("- 파일을 지우기 전에는 먼저 묻는다.") and [x["id"] for x in info["memory"]["items"]] == ["m1"]
saia.mem_add("숫자에는 천 단위 쉼표를 넣는다.")
assert [x["id"] for x in saia.memory_info()["items"]] == ["m1", "m3"] and saia.memory_info()["items"][1]["agent"] == ""
saia.mem_delete("m3")
expect_error(saia.mem_delete, "m9", has="없습니다")

# 9. 기억 쓰기를 끄면 도구 목록에서 빠지고, 남은 기억도 싣지 않으며(지우지는 않음), 도구를 불러도 거절한다
saia.mem_settings(False)
assert saia.memory_note(ch) == ""
assert "## 내 기억" not in cl.read_text(encoding="utf-8") and len(saia.memory_info()["items"]) == 1
expect_error(saia.tool_memory, ch, "remember", {"text": "새 기억"}, has="꺼져")
saia.mem_settings(True)
assert "- [m1]" in cl.read_text(encoding="utf-8")

# 10. 에이전트를 빼면 그 파일의 구간만 지우고 내가 쓴 내용은 남긴다. 구간만 있던 파일은 지운다. 영어 머리말
saia.save_rules(saia.RULES_FILE.read_text(encoding="utf-8"), ["local"], "en")
assert not cl.exists() and cx.read_text(encoding="utf-8") == "# 내가 직접 쓴 지시\n- 커밋 메시지는 영어로\n", cx.read_text(encoding="utf-8")
o = oc.read_text(encoding="utf-8")
assert "# My instructions" in o and "## My memory" in o and "번호를 붙인다" in o, o

# 11. 켤 때 맞추기: 규칙과 기억이 모두 비면 구간이 사라지고, 구간이 없는 파일은 건드리지 않는다
before = cx.stat().st_mtime_ns
saia.RULES_FILE.unlink()
saia.mem_delete("m1")
saia.sync_rules()
assert not oc.exists() and cx.stat().st_mtime_ns == before
print("지침: 쓴 그대로 저장, 구간 밖 보존, 한 줄 더하기, md 파일 붙이기·떼기, 밖에서 고친 내용 반영")
print("내 기억: 도구로 남기기·고치기, 알림 사건, 항목·전체 한도, 작업자 거절, 규칙으로 옮기기, 끄기, 켤 때 맞추기")
print("모든 시험 통과")
