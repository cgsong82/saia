"""같은 과제에서 여러 채팅이 함께 일할 때, 차례 끝 결과물에 그 채팅이 다룬 파일만 남는지 시험."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import saia  # noqa: E402

P = {"id": "p1", "path": "C:/x"}


def chat(cid, events, active=0.0, project=P):
    c = object.__new__(saia.Chat)
    c.id, c.project, c.events, c.last_active = cid, project, events, active
    return c


def upd(kind, **kw):
    return {"kind": "update", "update": dict(sessionUpdate=kind, **kw)}


t0 = time.time()
files = [{"path": "results/a_codex.pptx"}, {"path": "results/b_OpenCode.pptx"}, {"path": "results/c_산점도.html"}]
me = chat("A", [upd("tool_call", title="python make.py", rawInput={"command": "python make.py --out results\\\\a_codex.pptx"}),
                upd("tool_call_update", content=[{"type": "content", "content": {"type": "text", "text": "b_OpenCode.pptx c_산점도.html"}}]),
                upd("agent_message_chunk", content={"type": "text", "text": "만들었습니다"})])
saia.CHATS.clear()
saia.CHATS["A"] = me
assert me.own_files(files, 0, t0) == files, "혼자 일하면 그대로"
saia.CHATS["B"] = chat("B", [], active=t0 + 1)
got = [f["path"] for f in me.own_files(files, 0, t0)]
assert got == ["results/a_codex.pptx"], got   # 도구 출력에만 나온 다른 채팅의 파일은 빠진다
saia.CHATS["B"] = chat("B", [], active=t0 - 5)
assert me.own_files(files, 0, t0) == files, "다른 채팅이 이번 차례 전에 쉬고 있었으면 그대로"
saia.CHATS["B"] = chat("B", [], active=t0 + 1, project={"id": "p2", "path": "C:/y"})
assert me.own_files(files, 0, t0) == files, "다른 과제의 채팅은 상관없음"
print("함께 일할 때: 내 도구 입력에 나온 파일만 남김 / 혼자일 때·다른 과제: 그대로")
print("모든 시험 통과")
