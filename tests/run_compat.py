"""기관 설정 묶음(profile)과 옛 설정(kira.json, deepseek 이름)으로 켰을 때 예전과 같이 보이고 이어서 쓰이는지 확인한다.

- 설정 묶음의 이름·로고·라벨·도구 이름 앞부분·내부 기록 폴더·규칙 틀이 쓰이는지
- 옛 개인 설정(kira_url, deepseek_model, kira_key_file, agents.deepseek)을 새 설정으로 읽는지
- 옛 이름(deepseek)으로 저장된 과제 목록, 고른 설정, 채팅 기록을 local로 옮겨 이어 쓰는지(원본은 .bak으로 남김)
- 과제 폴더의 opencode.json을 지금 설정에 맞추면서 사람이 넣은 항목은 그대로 두는지
- 설정 창에서 로컬 모델을 바꾸면 개인 설정 파일에 쓰고 키는 따로 두는지
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
work = Path(tempfile.mkdtemp(prefix="saia-compat-"))
app = work / "app"
shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("tests", ".git", "projects.json", "runtime", "__pycache__", "kira.json", "saia.json", "profile"))
fake = str(SRC / "tests" / "fake_agent.py")

# 모델 목록을 주는 가짜 서버(OpenAI 방식). 받은 키를 적어 둔다.
SEEN = []


class Models(BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append((self.path, self.headers.get("Authorization")))
        body = json.dumps({"data": [{"id": "deepseek-ai/DeepSeek-V4-Flash-0731"}, {"id": "other/model"}]}).encode()
        self.send_response(200 if self.path.endswith("/models") else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


msrv = ThreadingHTTPServer(("127.0.0.1", 18903), Models)
threading.Thread(target=msrv.serve_forever, daemon=True).start()

# 기관 설정 묶음
prof = app / "profile"
(prof / "templates" / "project").mkdir(parents=True)
(prof / "org-mark.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><title>org</title></svg>', encoding="utf-8")
shutil.copyfile(SRC / "web" / "saia.ico", prof / "org.ico")   # 기관 앱 아이콘(시험에서는 기본 아이콘 사본)
(prof / "templates" / "project" / "CLAUDE.md").write_text("# {{name}}\n\n기관 규칙. kira-chat을 쓴다. 등급 {{grade}}\n- {{grade_rule}}\n", encoding="utf-8")
(prof / "templates" / "project" / "AGENTS.md").write_text("CLAUDE.md를 따른다.\n", encoding="utf-8")
(prof / "templates" / "project" / "작업기록.md").write_text("| {{date}} | KIRA | 과제 공간을 만듦 |\n", encoding="utf-8")
(prof / "profile.json").write_text(json.dumps({
    "brand": {"name": "KIRA", "subtitle": "Org Research Assistant", "logo": "org-mark.svg", "icon": "org.ico"},
    "labels": {"external_ok": "외부 모델 허용", "local_only": "원내 모델만", "local_kind": "원내 서버 모델"},
    "tool_prefix": "kira", "state_dir": ".kira", "api_key_env": "KIRA_API_KEY",
    "local_model": {"name": "DeepSeek", "note": "원내 서버", "internal": True},
    "grade_rules": {"비공개": "이 과제는 원내 모델만 쓰는 과제다."},
    "agents": {"local": {"mark": "D"}}}, ensure_ascii=False), encoding="utf-8")

# 옛 개인 설정과 옛 상태 파일
(app / "kira.json").write_text(json.dumps({
    "port": 18793, "work_root": str(work / "projects"), "kira_key_file": str(work / "nokey.txt"),
    "kira_url": "http://127.0.0.1:18903", "deepseek_model": "deepseek-ai/DeepSeek-V4-Flash-0731",
    "gate_url": "http://127.0.0.1:9", "gates": ["synthpop", "knpm"],
    "agents": {"deepseek": {"cmd": [sys.executable, fake]}, "claude": {"cmd": [sys.executable, fake]}}}), encoding="utf-8")
old = work / "옛 과제"
(old / ".kira" / "chats").mkdir(parents=True)
(old / "opencode.json").write_text(json.dumps({
    "$schema": "https://opencode.ai/config.json",
    "provider": {"kira": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "http://old/api"}, "models": {"x": {}}},
                 "mine": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "http://mine/v1"}}},
    "model": "kira/x", "mcp": {"kira-synthpop": {"type": "remote", "url": "http://old"}, "my-tool": {"type": "local"}}}), encoding="utf-8")
(app / "projects.json").write_text(json.dumps([{"id": "old1", "name": "옛 과제", "path": str(old), "grade": "공개", "created": "x",
                                                "roles": {"main": "claude", "worker": "deepseek", "review": "claude"},
                                                "role_opts": {"worker": {"agent": "deepseek", "values": {}}}}], ensure_ascii=False), encoding="utf-8")
(app / "runtime").mkdir()
(app / "runtime" / "choices.json").write_text(json.dumps({"deepseek": {"mode": "build"}}), encoding="utf-8")
log = old / ".kira" / "chats" / "20261201-090000_deepseek_abc12345.jsonl"
log.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in [
    {"t": 1, "chat": "abc12345", "kind": "opened", "agent": "deepseek", "title": "옛 DeepSeek 채팅", "role": "main"},
    {"t": 2, "chat": "abc12345", "kind": "ready", "session": "s-old"},
    {"t": 3, "chat": "abc12345", "kind": "user", "text": "예전 질문"},
    {"t": 4, "chat": "abc12345", "kind": "status", "status": "idle"}]) + "\n", encoding="utf-8")

env = dict(os.environ, KIRA_API_KEY="org-key")
env.pop("SAIA_API_KEY", None)
srv = subprocess.Popen([sys.executable, str(app / "saia.py"), "--no-browser"], env=env)
base = "http://127.0.0.1:18793"


def call(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def wait(pred, t=15):
    end = time.time() + t
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("기다린 상태가 오지 않음")


try:
    for _ in range(50):
        try:
            st = call("/api/state")
            break
        except Exception:
            time.sleep(0.1)
    # 이름, 로고, 라벨
    assert st["brand"]["name"] == "KIRA" and st["state_dir"] == ".kira", st["brand"]
    assert st["labels"]["grades"] == {"공개": "외부 모델 허용", "비공개": "원내 모델만"}, st["labels"]
    loc = st["agents"]["local"]
    assert loc["name"] == "DeepSeek" and loc["note"] == "원내 서버" and loc["mark"] == "D" and not loc["external"], loc
    assert "deepseek" not in st["agents"]
    page = urllib.request.urlopen(base + "/").read().decode("utf-8")
    assert "<title>KIRA</title>" in page and "Org Research Assistant" in page and '"kira-theme"' in page and "SAIA" not in page
    assert b"<title>org</title>" in urllib.request.urlopen(base + "/brand-logo").read()
    assert "/brand-icon?v=" in page and "/saia-icon-" not in page, page[:600]   # 탭 아이콘은 기관 앱 아이콘
    with urllib.request.urlopen(base + "/brand-icon") as r:
        assert r.headers["Content-Type"] in ("image/x-icon", "image/vnd.microsoft.icon") and r.read() == (prof / "org.ico").read_bytes()
    print("이름·로고·라벨: KIRA, 원내 모델만, DeepSeek(원내 서버)")

    # 옛 이름 옮기기
    p = st["projects"][0]
    assert p["roles"]["worker"] == "local" and p["role_opts"]["worker"]["agent"] == "local", p
    assert (app / "projects.json.bak").exists() and '"deepseek"' in (app / "projects.json.bak").read_text(encoding="utf-8")
    assert json.loads((app / "runtime" / "choices.json").read_text(encoding="utf-8")) == {"local": {"mode": "build"}}
    restored = [c for c in st["chats"] if c["id"] == "abc12345"]
    assert restored and restored[0]["agent"] == "local", st["chats"]
    print("옛 이름 옮김: 과제 역할, 고른 설정, 채팅 기록(원본은 .bak)")

    # 모델 상태: 옛 kira_url + /api 로 모델 목록을 묻고, KIRA_API_KEY를 보낸다
    chk = call("/api/check")
    assert chk["local"]["ok"], chk["local"]
    assert ("/api/models", "Bearer org-key") in SEEN, SEEN
    assert set(chk["gates"]) == {"synthpop", "knpm"}
    print("모델 상태:", chk["local"]["detail"], "/ 키 전달 확인")

    # 옛 과제에서 로컬 모델 채팅을 열면 opencode.json을 맞춘다
    c = call("/api/chat/open", {"project": "old1", "agent": "deepseek"})   # 옛 이름으로 열어도 된다
    assert c["agent"] == "local", c
    wait(lambda: any(x["id"] == c["id"] and x["status"] == "idle" for x in call("/api/state")["chats"]))
    oc = json.loads((old / "opencode.json").read_text(encoding="utf-8"))
    assert oc["model"] == "kira/deepseek-ai/DeepSeek-V4-Flash-0731", oc
    assert oc["provider"]["kira"]["options"] == {"baseURL": "http://127.0.0.1:18903/api", "apiKey": "{env:KIRA_API_KEY}"}, oc
    assert oc["provider"]["mine"]["options"]["baseURL"] == "http://mine/v1" and oc["mcp"]["my-tool"] == {"type": "local"}, oc
    assert set(oc["mcp"]) == {"my-tool", "kira-synthpop", "kira-knpm"}, oc["mcp"]
    call("/api/chat/prompt", {"id": c["id"], "text": "규칙 보여"})
    text = lambda: "".join(e["update"]["content"]["text"] for e in call(f"/api/chat/events?id={c['id']}") if e.get("kind") == "update"
                           and e["update"].get("sessionUpdate") == "agent_message_chunk")
    ins = wait(lambda: text() if "과제" in text() else "")
    assert "KIRA 과제" in ins and ".kira 폴더" in ins and "SAIA" not in ins, ins[:300]
    print("옛 과제 연결 설정: 우리 항목만 고치고 사람이 넣은 항목은 둠 / 채팅 연결 도구 이름 kira-chat")

    # 새 과제는 설정 묶음의 규칙 틀로 만든다
    np = call("/api/project/create", {"name": "원내 과제", "grade": "비공개", "purpose": "", "location": ""})
    nf = Path(np["path"])
    rules = (nf / "CLAUDE.md").read_text(encoding="utf-8")
    assert "기관 규칙. kira-chat을 쓴다. 등급 비공개" in rules and "이 과제는 원내 모델만 쓰는 과제다." in rules, rules
    assert (nf / ".kira" / "chats").is_dir() and not (nf / ".saia").exists() and not (nf / "목적.md").exists()
    try:
        call("/api/chat/open", {"project": np["id"], "agent": "claude"})
        raise AssertionError("원내 과제에서 외부 에이전트가 열림")
    except urllib.error.HTTPError as e:
        msg = json.loads(e.read().decode())["error"]
        assert msg == "'원내 모델만' 과제에서는 DeepSeek(원내 서버)만 쓸 수 있습니다", msg
    print("새 과제: 기관 규칙 틀, .kira 폴더 / 막는 말:", msg)

    # 설정 창: 시험 연결, 저장(옛 kira.json에 쓰고 옛 키는 지움, 키는 runtime에 따로)
    r = call("/api/local/check", {"name": "Q", "base_url": "http://127.0.0.1:18903/api", "model": "nope", "key": "k2"})
    assert not r["ok"] and r["models"] == ["deepseek-ai/DeepSeek-V4-Flash-0731", "other/model"] and SEEN[-1][1] == "Bearer k2", r
    try:
        call("/api/local", {"name": "Q", "base_url": "ftp://x", "model": "m"})
        raise AssertionError("잘못된 주소를 받아들임")
    except urllib.error.HTTPError as e:
        print("잘못된 주소:", json.loads(e.read().decode())["error"])
    v = call("/api/local", {"name": "Qwen", "note": "연구실", "base_url": "http://127.0.0.1:18903/api/", "model": "other/model",
                            "key": "my-key", "internal": False})
    assert v["base_url"] == "http://127.0.0.1:18903/api" and v["key_source"] == "환경 변수 KIRA_API_KEY", v
    kj = json.loads((app / "kira.json").read_text(encoding="utf-8"))
    assert "kira_url" not in kj and "deepseek_model" not in kj and kj["local_model"]["model"] == "other/model" and "key" not in json.dumps(kj["local_model"])
    assert (app / "runtime" / "api_key.txt").read_text(encoding="utf-8") == "my-key"
    st = call("/api/state")
    assert st["agents"]["local"]["name"] == "Qwen" and st["agents"]["local"]["external"], st["agents"]["local"]
    assert call("/api/local")["name"] == "Qwen"
    print("설정 창 저장: 개인 설정에 쓰고 키는 runtime에 따로, 밖의 서버로 바꾸면 외부 모델로 셈")
    print("모든 시험 통과")
finally:
    srv.terminate()
    msrv.shutdown()
