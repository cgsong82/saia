"""내 규칙: 저장하면 고른 에이전트의 지시 파일 구간에만 옮겨 적고, 구간 밖 내용은 그대로 두는지 시험."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402

tmp = Path(tempfile.mkdtemp())
saia.RULES_FILE = tmp / "runtime" / "my-rules.md"
saia.RULES_STATE = tmp / "runtime" / "my-rules.json"
for aid, name in (("claude", "claude-home/CLAUDE.md"), ("codex", "codex-home/AGENTS.md"), ("local", "opencode-home/AGENTS.md")):
    saia.CFG["agents"].setdefault(aid, dict(saia.KNOWN_AGENTS[aid]))["rules_file"] = str(tmp / name)
saia.CFG["agents"]["gemini"] = dict(saia.KNOWN_AGENTS["gemini"])   # 전용 폴더가 없는 에이전트는 대상이 아니다
cl, cx, oc = (saia.rules_path(a) for a in ("claude", "codex", "local"))

# 1. 처음에는 시작 틀(제목만)을 주고, 저장하지 않은 상태다
info = saia.rules_info()
assert not info["saved"] and info["text"].startswith("## 내 소개"), info
assert [a["id"] for a in info["agents"]] == ["claude", "codex", "local"], info["agents"]
assert all(a["on"] for a in info["agents"])
assert saia.rules_info("en")["text"].startswith("## About me")

# 2. 시작 틀을 그대로 저장하면 빈 규칙이라 에이전트 파일을 만들지 않는다
saia.save_rules(saia.rules_template())
assert not cl.exists() and not cx.exists() and not oc.exists()

# 3. 사람이 이미 적어 둔 Codex 지시 파일은 구간 밖에 그대로 남는다
cx.parent.mkdir(parents=True, exist_ok=True)
cx.write_text("# 내가 직접 쓴 지시\n- 커밋 메시지는 영어로\n", encoding="utf-8")
text = "## 답하는 방식\n대답은 한국어로 한다.\n\n## 용어와 표기\n통계청은 「국가데이터처」로 쓴다.\n"
info = saia.save_rules(text, ["claude", "codex"])
assert info["saved"] and info["chars"] > 0
c = cl.read_text(encoding="utf-8")
assert c.startswith(saia.RULES_BEGIN) and "대답은 한국어로 한다." in c and "과제 규칙을 따른다" in c, c
x = cx.read_text(encoding="utf-8")
assert "대답은 한국어로 한다." in x and "# 내가 직접 쓴 지시\n- 커밋 메시지는 영어로" in x, x
assert not oc.exists(), "고르지 않은 에이전트에는 적지 않는다"

# 4. 다시 저장하면 구간을 바꿔 쓰고 겹쳐 쌓지 않는다
saia.save_rules(text.replace("한국어", "짧게, 한국어"), ["claude", "codex"])
x = cx.read_text(encoding="utf-8")
assert x.count(saia.RULES_BEGIN) == 1 and "짧게, 한국어" in x and "커밋 메시지는 영어로" in x, x

# 5. 대화에서 고른 문장을 끝에 한 줄로 더한다
info = saia.add_rule("  표 제목에는 <표 1>처럼\n번호를 붙인다  ")
assert saia.RULES_FILE.read_text(encoding="utf-8").rstrip().endswith("- 표 제목에는 <표 1>처럼 번호를 붙인다"), info["text"]
assert "<표 1>처럼 번호를 붙인다" in cl.read_text(encoding="utf-8")
try:
    saia.add_rule("   ")
    raise AssertionError("빈 문장은 받지 않아야 한다")
except ValueError:
    pass

# 6. 에이전트를 빼면 그 파일의 구간만 지우고, 내가 쓴 내용은 남긴다. 구간만 있던 파일은 지운다
saia.save_rules(saia.RULES_FILE.read_text(encoding="utf-8"), ["local"])
assert not cl.exists(), "구간만 있던 파일은 지운다"
assert cx.read_text(encoding="utf-8") == "# 내가 직접 쓴 지시\n- 커밋 메시지는 영어로\n", cx.read_text(encoding="utf-8")
assert "번호를 붙인다" in oc.read_text(encoding="utf-8")

# 7. 영어 화면에서 저장하면 머리말이 영어다
saia.save_rules(saia.RULES_FILE.read_text(encoding="utf-8"), ["local"], "en")
assert "# My rules" in oc.read_text(encoding="utf-8")

# 8. 켤 때 맞추기: 원본을 지우고 맞추면 에이전트 파일의 구간도 사라진다. 구간이 없는 파일은 건드리지 않는다
before = cx.stat().st_mtime_ns
saia.RULES_FILE.unlink()
saia.sync_rules()
assert not oc.exists() and cx.stat().st_mtime_ns == before
print("내 규칙: 시작 틀, 고른 에이전트에만 적기, 구간 밖 보존, 겹치지 않음, 한 줄 더하기, 빼기, 영어 머리말, 켤 때 맞추기")
print("모든 시험 통과")
