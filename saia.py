#!/usr/bin/env python3
"""SAIA (S&J AI Atelier): 역할을 나눠 함께 일하는 연구 에이전트.

과제 폴더 하나를 공동 작업 공간 하나로 두고, 그 안에서 여러 에이전트(Claude, Codex, 로컬 모델)와 대화한다.
에이전트와는 표준 규약 ACP(Agent Client Protocol)로 연결하고, 설정된 게이트(MCP 서버)는 대화를 열 때 함께 붙인다.
대화 사이에 글을 넘기면(전달) 과제 폴더의 대화기록에 남는다. 과제마다 역할(주 모델, 내부 작업, 검토)을 정해 두면,
사람이 연 대화(메인)이 필요할 때 작업자 대화를 스스로 열어 일을 맡긴다. 표준 라이브러리만 쓴다.

설정은 세 겹이다: 코드의 기본값 < 설정 묶음(profile 폴더: 기관 이름, 로고, 서버, 규칙 틀) < 개인 설정(saia.json).

  python saia.py            화면 켜기 (http://127.0.0.1:8791)
  python saia.py --check    에이전트 실행 파일, 로컬 모델 서버, 게이트 연결 점검
  python saia.py --install  Claude·Codex 연결 프로그램(ACP 어댑터)과 OpenCode 설치 후 점검
"""
import base64
import bisect
import difflib
import hashlib
import json
import html as html_lib
import mimetypes
import os
import queue
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

APP_VERSION = "0.6.10"
FROZEN = bool(getattr(sys, "frozen", False))   # PyInstaller로 묶은 SAIA.exe로 실행 중인지
RES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))   # 프로그램과 함께 묶인 파일(web, templates, 다리)
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent   # 설정과 기록을 두는 폴더(exe는 exe 옆)
WEB = RES / "web"
# 설정 묶음: 환경 변수 SAIA_PROFILE, 프로그램 옆의 profile 폴더, 프로그램에 함께 묶인 profile 폴더 순서로 찾는다
PROFILE_DIR = (Path(os.environ["SAIA_PROFILE"]) if os.environ.get("SAIA_PROFILE")
               else ROOT / "profile" if (ROOT / "profile").is_dir() or not (RES / "profile").is_dir() else RES / "profile")


def _brand_name():
    try:
        return str((json.loads((PROFILE_DIR / "profile.json").read_text(encoding="utf-8")).get("brand") or {}).get("name") or "SAIA")
    except (OSError, ValueError):
        return "SAIA"


USER_CONFIG = ROOT / ((re.sub(r"[^A-Za-z0-9_-]", "", _brand_name()).lower() or "saia") + ".json")   # 개인 설정(앱 이름.json, 예: saia.json)
PROJECTS_FILE = ROOT / "projects.json"
LOG_DIR = ROOT / "runtime" / "logs"
CHOICES_FILE = ROOT / "runtime" / "choices.json"   # 에이전트별로 마지막에 고른 모델·추론 수준
MAX_FILES = 10   # 한 번에 붙일 수 있는 파일 수
USAGE_FILE = ROOT / "runtime" / "usage.json"   # 에이전트별로 마지막에 받은 계정 사용량(이번 주 몇 % 등)
USE_FILE = ROOT / "runtime" / "agent_use.json"   # 모델 상태 창에서 '쓰지 않음'으로 둔 모델
OPTIONS_FILE = ROOT / "runtime" / "agent_options.json"   # 에이전트별로 마지막에 받은 설정 목록(이름 표시용)
KEY_FILE = ROOT / "runtime" / "api_key.txt"   # 설정 창에서 넣은 키(설정 파일에는 키를 적지 않는다)
IS_WIN = os.name == "nt"
HIDE = 0x08000000 if IS_WIN else 0   # CREATE_NO_WINDOW: 검은 창 없이 켠 앱에서 명령 창이 번쩍이지 않게 한다
RULE_FILES = {"claude.md", "agents.md", "gemini.md", "purpose.md", "definitions.md"}
# 과제 폴더 안의 기록 파일과 폴더 이름. 화면 언어와 관계없이 영어 이름을 쓴다(한국어는 화면 글과 규칙 파일의 내용에만 쓴다).
NAMES = {"purpose": "purpose.md", "worklog": "worklog.md", "results": "results", "attachments": "attachments", "talk": "conversation-log.md"}

# 에이전트 목록. 기본으로 켜는 것은 DEFAULT_AGENTS이고, 나머지는 개인 설정에 이름만 넣으면 켜진다.
KNOWN_AGENTS = {
    "local": {"name": "로컬 모델", "note": "", "mark": "L", "cmd": ["opencode", "acp"], "external": False,
              "env": {"OPENCODE_CONFIG_DIR": "runtime/opencode-home"},   # 내 도구(스킬)를 이 앱 전용 폴더에서 읽게 한다
              "skills_dir": "runtime/opencode-home/skills", "rules_file": "runtime/opencode-home/AGENTS.md",
              "install": "OpenCode가 설치되어 있지 않습니다. 모델 상태 창에서 '설치'를 누른 뒤 다시 여세요."},
    "claude": {"name": "Claude", "note": "Anthropic", "mark": "C", "cmd": ["claude-agent-acp"], "external": True,
               "env": {"CLAUDE_CONFIG_DIR": "runtime/claude-home",   # 이 앱의 Claude 로그인·설정·기록을 개인 Claude Code와 나눈다
                       "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},   # Claude Code 자체의 자동 기억은 끈다. 기억은 모든 에이전트가 함께 쓰는 '내 지침과 기억'에만 남긴다
               "skills_dir": "runtime/claude-home/skills", "rules_file": "runtime/claude-home/CLAUDE.md",
               "login": "terminal", "login_file": ".credentials.json",   # 로그인은 새 창에서 Claude 명령으로 한다
               "login_args": ["--cli", "auth", "login", "--claudeai"], "logout_args": ["--cli", "auth", "logout"],
               "install": "Claude 연결 프로그램(claude-agent-acp)이 설치되어 있지 않습니다. 모델 상태 창에서 '설치'를 누른 뒤 다시 여세요."},
    "codex": {"name": "Codex", "note": "OpenAI", "mark": "X", "cmd": ["codex-acp"], "external": True,
              "env": {"CODEX_HOME": "runtime/codex-home"},   # 이 앱의 Codex 기록을 개인 ChatGPT·Codex 기록과 나눈다
              "login_file": "auth.json", "skills_dir": "runtime/codex-home/skills", "rules_file": "runtime/codex-home/AGENTS.md",
              "login_cmd": ["codex", "login"], "logout_cmd": ["codex", "logout"],   # Codex CLI로 로그인한다(새 창, 브라우저)
              "install": "Codex 연결 프로그램(codex-acp)이 설치되어 있지 않습니다. 모델 상태 창에서 '설치'를 누른 뒤 다시 여세요."},
    "gemini": {"name": "Gemini", "note": "Google", "mark": "G", "cmd": ["agy", "acp"], "external": True,
               "login_note": "이 PC의 Antigravity 로그인을 같이 씁니다(Windows 자격 증명 관리자)",
               "skills_dir": "~/.gemini/config/skills", "skills_shared": True,   # Antigravity 앱과 함께 쓰는 폴더
               "install": "Antigravity CLI(agy)를 찾지 못했습니다. 1.5 이상을 설치한 뒤 다시 여세요."},
}
DEFAULT_AGENTS = ["claude", "codex", "local"]

DEFAULT_CONFIG = {
    "port": 8791,
    "work_root": "",   # 새 과제를 만들 기본 위치. 비워 두면 사용자 폴더 아래 「도구 이름 앞부분-work」(SAIA는 saia-work, KIRA는 kira-work)
    "brand": {"name": "SAIA", "subtitle": "S&J AI Atelier", "tagline": "역할을 나눠 함께 일하는 연구 에이전트", "logo": "", "logo_dark": "", "icon": ""},
    "labels": {"external_ok": "외부 모델 허용", "local_only": "로컬 모델만",   # 과제의 '쓸 수 있는 모델' 표시 이름
               "local_kind": "로컬 모델"},   # 밖으로 나가지 않는 모델을 에이전트에게 소개할 때 붙이는 말
    "labels_en": {"external_ok": "External models allowed", "local_only": "Local models only", "local_kind": "Local model"},   # 영어 화면에서 쓰는 이름
    "tool_prefix": "saia",   # 에이전트에게 보이는 도구 이름 앞부분(saia-chat, saia-게이트이름)
    "state_dir": ".saia",    # 과제 폴더 안에 두는 이 앱의 내부 기록 폴더
    "local_model": {"name": "로컬 모델", "note": "", "base_url": "", "model": "", "internal": True},
    "memory": {"max_chars": 4000, "item_chars": 200},   # 내 기억의 전체 글자 수와 항목 하나의 글자 수 한도
    "api_key_env": "SAIA_API_KEY",   # 로컬 모델 서버와 게이트에 보내는 키의 환경 변수 이름
    "api_key_file": "",              # 키를 담은 파일(비우면 runtime\api_key.txt)
    "gate_url": "",
    "gates": [],
    "app_window": "auto",   # 앱 창: auto(WebView2가 있으면 SAIA 자체 창, 없으면 브라우저 앱 창), webview, browser
    "update_check": True,   # 켤 때와 12시간마다 새 버전이 나왔는지 본다(GitHub 릴리스)
    "update_url": "https://api.github.com/repos/cgsong82/saia/releases/latest",
    "relay_limit": 3,   # 사람 질문 하나에 에이전트가 다른 대화에 일을 맡길 수 있는 횟수
    "roles": {"main": "claude", "worker": "local", "review": "codex"},   # 과제의 기본 역할(과제마다 바꿀 수 있다)
    "role_limits": {"worker": 6, "review": 1},   # 사람 질문 하나에 메인이 역할별 작업자에게 맡길 수 있는 횟수
    "touch_window": 600,   # 다른 대화가 이 시간(초) 안에 같은 파일을 고쳤으면 알린다
    "background_max": 1800,   # '하위 에이전트 작업 중'을 이 시간(초)보다 오래 두지 않는다
    "agents": {},
}


def _layer(path):
    """설정 파일 하나를 읽는다. 읽지 못하면 빈 설정."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _merge(cfg, layer):
    for k, v in layer.items():
        if k == "agents":
            for aid, spec in (v or {}).items():
                cfg["agents"].setdefault(aid, {}).update(spec or {})
        elif isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k] = {**cfg[k], **v}
        else:
            cfg[k] = v


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["agents"] = {k: dict(KNOWN_AGENTS[k]) for k in DEFAULT_AGENTS}
    for layer in (_layer(PROFILE_DIR / "profile.json"), _layer(USER_CONFIG)):
        for aid in (layer.get("agents") or {}):   # 이름만 넣어도 알려진 에이전트는 기본 설정을 가져온다
            if aid not in cfg["agents"] and aid in KNOWN_AGENTS:
                cfg["agents"][aid] = dict(KNOWN_AGENTS[aid])
        _merge(cfg, layer)
    lm = cfg["local_model"]
    if "local" in cfg["agents"]:   # 로컬 모델 칸의 이름과 외부 여부는 local_model 설정을 따른다
        cfg["agents"]["local"].update(name=lm.get("name") or "로컬 모델", note=lm.get("note") or "",
                                      external=not lm.get("internal", True))
    if not cfg.get("work_root"):
        cfg["work_root"] = str(Path.home() / f"{cfg['tool_prefix']}-work")
    app = cfg["brand"]["name"]
    for spec in cfg["agents"].values():
        if spec.get("install"):
            spec["install"] = spec["install"].replace("{app}", app)
    return cfg


CFG = load_config()
APP = CFG["brand"]["name"]          # 화면과 안내 문구에 쓰는 앱 이름
PREFIX = CFG["tool_prefix"]         # 에이전트에게 보이는 도구 이름 앞부분
STATE = CFG["state_dir"]            # 과제 폴더 안의 내부 기록 폴더 이름
CHAT_TOOL = f"{PREFIX}-chat"
TEMPLATE = PROFILE_DIR / "templates" / "project" if (PROFILE_DIR / "templates" / "project").is_dir() else RES / "templates" / "project"
TEMPLATE_EN = PROFILE_DIR / "templates" / "project-en" if (PROFILE_DIR / "templates" / "project-en").is_dir() else RES / "templates" / "project-en"
TEMPLATE_CHATS = PROFILE_DIR / "templates" / "chats" if (PROFILE_DIR / "templates" / "chats").is_dir() else RES / "templates" / "chats"   # 일반 대화 폴더의 규칙
TEMPLATE_CHATS_EN = PROFILE_DIR / "templates" / "chats-en" if (PROFILE_DIR / "templates" / "chats-en").is_dir() else RES / "templates" / "chats-en"


def reload_config():
    """설정 창에서 로컬 모델이나 새 버전 확인을 바꾸면 다시 읽는다(앱 이름, 접두어, 기록 폴더는 켤 때 정한 값을 그대로 쓴다)."""
    fresh = load_config()
    CFG["local_model"] = fresh["local_model"]
    CFG["api_key_file"] = fresh["api_key_file"]
    CFG["update_check"] = fresh["update_check"]
    if "local" in fresh["agents"] and "local" in CFG["agents"]:
        CFG["agents"]["local"].update({k: fresh["agents"]["local"][k] for k in ("name", "note", "external")})


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def now_iso():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ------------------------------------------------------------------------------------------ 고른 모델·추론 수준 기억
def load_choices():
    try:
        return json.loads(CHOICES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_agent_options(agent_id, options):
    try:
        data = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if data.get(agent_id) == options:
        return
    data[agent_id] = options
    OPTIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    OPTIONS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_agent_options():
    try:
        return json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def choice_summary(agent_id):
    """새 대화가 쓸 설정(마지막에 고른 값)을 이름으로 적는다. 아직 모르면 빈 글."""
    try:
        opts = json.loads(OPTIONS_FILE.read_text(encoding="utf-8")).get(agent_id) or []
    except (OSError, ValueError):
        opts = []
    chosen = load_choices().get(agent_id, {})
    order = {"model": 0, "thought_level": 1, "model_config": 2, "mode": 3}
    names = []
    for o in sorted(opts, key=lambda o: order.get(o.get("category"), 9)):
        val = chosen.get(o.get("id"), o.get("value"))
        if o.get("category") == "model_config" and re.fullmatch(r"(off|false|default|none)", str(val), re.I):
            continue
        hit = next((x for x in o.get("options", []) if str(x.get("value")) == str(val)), None)
        name = hit["name"] if hit else str(val or "")
        if o.get("category") == "model_config":   # 켠 설정은 이름으로 적는다(화면과 같게 울트라코드는 한글 이름)
            name = "울트라코드" if re.search("ultracode", f"{o.get('id')}{o.get('name')}", re.I) else o.get("name", "")
        names.append(name)
    return " · ".join(n for n in names if n)


def agent_home(agent_id):
    """에이전트 전용 폴더(CODEX_HOME, CLAUDE_CONFIG_DIR처럼 _HOME·_DIR로 끝나는 환경 변수)가 있으면 그 경로."""
    for k, v in ((CFG["agents"].get(agent_id) or {}).get("env") or {}).items():
        if k.upper().endswith(("_HOME", "_DIR")):
            return Path(v) if Path(v).is_absolute() else ROOT / v
    return None


def login_info(agent_id):
    """에이전트가 어떤 로그인을 쓰는지 적는다. 이 앱 전용 로그인이면 로그인 여부와 로그인·로그아웃 단추 여부도 준다."""
    spec = CFG["agents"][agent_id]
    if agent_id == "local":
        lm = CFG["local_model"]
        if not lm.get("base_url"):
            return {"how": "서버 주소를 아직 넣지 않았습니다(설정에서 넣습니다)", "signed_in": False, "logout": False, "login": False}
        how = f"{urlparse(lm['base_url']).netloc or lm['base_url']} 서버에 " + ("키로 접속합니다" if api_key() else "키 없이 접속합니다")
        return {"how": how, "signed_in": True, "logout": False, "login": False}
    home = agent_home(agent_id)
    if home and spec.get("login_file"):
        can = bool(login_command(agent_id))
        hint = "모델 상태 창에서 '설치'를 다시 누르면 이 창에서 로그인할 수 있습니다" if not can and spec.get("login_cmd") else ""
        return {"how": f"{APP} 전용 로그인을 씁니다", "signed_in": (home / spec["login_file"]).exists(), "logout": True,
                "login": can, "hint": hint}
    return {"how": spec.get("login_note") or f"이 PC의 {spec['name']} 로그인을 같이 씁니다", "signed_in": None,
            "logout": False, "login": False}


def login_command(agent_id, key="login"):
    """로그인(또는 로그아웃) 명령. 에이전트 자신의 명령(login_args)이 있으면 그것을, 따로 있는 CLI(login_cmd)가 설치되어 있으면 그것을 쓴다."""
    spec = CFG["agents"].get(agent_id) or {}
    if spec.get(f"{key}_args"):
        cmd = agent_command(agent_id)
        return cmd + [str(a) for a in spec[f"{key}_args"]] if cmd else None
    if spec.get(f"{key}_cmd"):
        exe = resolve_exe(spec[f"{key}_cmd"][0])
        return [exe] + [str(a) for a in spec[f"{key}_cmd"][1:]] if exe else None
    return None


def open_login_window(agent_id, full, cwd=None):
    """로그인 명령을 새 창에서 연다. 로그인에 실패하면 창이 닫히지 않고 메시지를 보여 준다."""
    if IS_WIN:
        line = 'cmd.exe /d /s /c "' + subprocess.list2cmdline(full) + ' || pause"'
        return subprocess.Popen(line, cwd=cwd or str(ROOT), env=agent_env(agent_id), creationflags=0x00000010)   # CREATE_NEW_CONSOLE
    return subprocess.Popen(full, cwd=cwd or str(ROOT), env=agent_env(agent_id))


def login_agent(agent_id):
    full = login_command(agent_id)
    if not full:
        raise ValueError("이 에이전트는 대화를 열면 로그인 단추가 나옵니다")
    open_login_window(agent_id, full)


def logout_agent(agent_id):
    if agent_id not in CFG["agents"] or not login_info(agent_id)["logout"]:
        raise ValueError(f"{APP}에서 로그아웃할 수 없는 에이전트입니다")
    spec = CFG["agents"][agent_id]
    busy = [c for c in CHATS.values() if c.agent_id == agent_id and c.status in ("working", "waiting", "starting")]
    if busy:
        raise ValueError(f"{spec['name']} 대화가 일하는 중입니다. 끝난 뒤에 로그아웃하세요")
    for c in CHATS.values():   # 열린 대화는 끈다. 다음에 글을 보내면 다시 켜면서 로그인을 묻는다
        if c.agent_id == agent_id and c.status not in ("closed", "suspended", "exited"):
            c.set_status("suspended", "로그아웃")
            c.stop()
    full = login_command(agent_id, "logout")
    if full:   # 에이전트 자신의 로그아웃 명령이 있으면 먼저 쓴다
        try:
            subprocess.run(launch_args(full), cwd=str(ROOT), env=agent_env(agent_id), capture_output=True,
                           timeout=60, creationflags=0x08000000 if IS_WIN else 0)
        except (OSError, subprocess.SubprocessError):
            pass
    f = agent_home(agent_id) / spec["login_file"]
    if f.exists():
        f.unlink()


def migrate_session(agent_id, sid):
    """Claude 기록 폴더를 이 앱 전용으로 나누기 전에 시작한 대화면, 개인 폴더의 그 세션 기록을 이 앱 폴더로 복사해 이어 가게 한다."""
    if "CLAUDE_CONFIG_DIR" not in ((CFG["agents"].get(agent_id) or {}).get("env") or {}):
        return
    if not re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", str(sid or "")):
        return
    home = agent_home(agent_id) / "projects"
    if home.is_dir() and any(home.glob(f"*/{sid}.jsonl")):
        return
    old = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    for f in old.glob(f"*/{sid}.jsonl"):
        dst = home / f.parent.name / f.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        if f.with_suffix("").is_dir():   # 하위 작업 기록 폴더
            shutil.copytree(f.with_suffix(""), dst.with_suffix(""), dirs_exist_ok=True)
        log(f"Claude 세션 기록을 {APP} 전용 폴더로 옮겨 이어 갑니다: {sid}")
        return


# ------------------------------------------------------------------------------------------ 내 도구(개인 플러그인: 스킬)
TOOLS_DIR = ROOT / "runtime" / "tools"     # 설치한 스킬의 원본 사본
TOOLS_FILE = ROOT / "runtime" / "tools.json"
TOOLS_LOCK = threading.Lock()
SKILL_NAME = re.compile(r"[A-Za-z0-9가-힣][A-Za-z0-9가-힣._-]{0,63}")


def skills_dir(agent_id):
    v = (CFG["agents"].get(agent_id) or {}).get("skills_dir")
    if not v:
        return None
    p = Path(os.path.expanduser(v))
    return p if p.is_absolute() else ROOT / p


def load_tools():
    try:
        return json.loads(TOOLS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def save_tools(items):
    TOOLS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOOLS_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def read_skill_head(folder):
    """SKILL.md 머리말에서 name과 description을 읽는다."""
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
    m = re.match(r"---\s*\n(.*?)\n---", text, re.S)
    head, lines = {}, (m.group(1).splitlines() if m else [])
    for i, line in enumerate(lines):
        k, sep, v = line.partition(":")
        if not sep or line[:1] in (" ", "\t") or k.strip() not in ("name", "description"):
            continue
        v = v.strip()
        if v in (">", "|", ">-", "|-"):   # 여러 줄로 쓴 값
            more = []
            for nxt in lines[i + 1:]:
                if nxt[:1] not in (" ", "\t"):
                    break
                more.append(nxt.strip())
            v = " ".join(more)
        head[k.strip()] = v.strip().strip('"').strip("'")
    return head


def find_skill_root(base):
    if (base / "SKILL.md").is_file():
        return base
    subs = [d for d in base.iterdir() if d.is_dir() and (d / "SKILL.md").is_file()]
    if len(subs) == 1:
        return subs[0]
    raise ValueError("SKILL.md가 든 스킬 폴더를 찾지 못했습니다")


def unpack_skill(file_name, data, dest):
    """화면에서 올린 스킬 파일(.skill, .zip, 또는 SKILL.md 하나)을 풀어 놓는다."""
    import io
    import zipfile
    raw = base64.b64decode(str(data).split(",", 1)[-1])
    if len(raw) > 100 * 1024 * 1024:
        raise ValueError("파일이 너무 큽니다(100MB까지)")
    if str(file_name).lower().endswith(".md"):
        (dest / "SKILL.md").write_bytes(raw)
        return
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValueError("스킬 파일(.skill, .zip)이 아닙니다") from None
    top = dest.resolve()
    for info in z.infolist():
        target = (dest / info.filename).resolve()
        if top not in target.parents and target != top:
            raise ValueError("스킬 파일 안의 경로가 올바르지 않습니다")
    z.extractall(dest)


def _sync_tool(name, prev, agents):
    """스킬 사본을 고른 에이전트의 스킬 폴더에 설치하고, 고르지 않은 에이전트에서는 제거한다."""
    src = TOOLS_DIR / name
    for aid in set(prev) | set(agents):
        d = skills_dir(aid)
        if not d:
            continue
        dst = d / name
        if dst.exists() and (aid in prev or not CFG["agents"][aid].get("skills_shared")):
            shutil.rmtree(dst)
        if aid in agents:
            d.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst)


def add_tool(path="", file_name="", data="", agents=None):
    agents = [a for a in (agents or []) if a in CFG["agents"] and skills_dir(a)]
    if not agents:
        raise ValueError("설치할 에이전트를 하나 이상 고르세요")
    tmp = Path(tempfile.mkdtemp(prefix=f"{PREFIX}-tool-"))
    try:
        if data:
            unpack_skill(file_name, data, tmp)
            root = find_skill_root(tmp)
        else:
            base = Path(str(path).strip().strip('"'))
            if not str(path).strip() or not base.is_dir():
                raise ValueError(f"폴더가 없습니다: {base}")
            root = find_skill_root(base)
        head = read_skill_head(root)
        name = head.get("name") or root.name
        if not SKILL_NAME.fullmatch(name):
            raise ValueError(f"스킬 이름으로 쓸 수 없습니다: {name}")
        with TOOLS_LOCK:
            items = load_tools()
            old = next((t for t in items if t["name"] == name), None)
            prev = old.get("agents", []) if old else []
            for aid in agents:   # 다른 프로그램과 함께 쓰는 폴더에 이 앱 밖에서 깐 같은 이름이 있으면 덮어쓰지 않는다
                if CFG["agents"][aid].get("skills_shared") and (skills_dir(aid) / name).exists() and aid not in prev:
                    raise ValueError(f"{CFG['agents'][aid]['name']} 스킬 폴더에 같은 이름({name})이 이미 있습니다. {APP} 밖에서 설치한 것이라 덮어쓰지 않습니다")
            dst = TOOLS_DIR / name
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(root, dst, ignore=shutil.ignore_patterns("__pycache__", ".git"))
            _sync_tool(name, prev, agents)
            entry = {"name": name, "description": head.get("description", ""), "kind": "skill", "agents": agents,
                     "source": Path(str(file_name)).name if data else str(path).strip(), "added": now_iso()}
            save_tools([t for t in items if t["name"] != name] + [entry])
            return entry
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def set_tool_agents(name, agents):
    with TOOLS_LOCK:
        items = load_tools()
        t = next((x for x in items if x["name"] == name), None)
        if not t:
            raise ValueError("그런 도구가 없습니다")
        if t.get("kind") == "mcp":   # MCP 서버는 파일을 깔지 않고, 대화를 열 때 고른 에이전트에 붙인다
            t["agents"] = [a for a in (agents or []) if a in CFG["agents"]]
            save_tools(items)
            return mcp_public(t)
        agents = [a for a in (agents or []) if a in CFG["agents"] and skills_dir(a)]
        for aid in agents:
            if CFG["agents"][aid].get("skills_shared") and (skills_dir(aid) / name).exists() and aid not in t["agents"]:
                raise ValueError(f"{CFG['agents'][aid]['name']} 스킬 폴더에 같은 이름({name})이 이미 있습니다. {APP} 밖에서 설치한 것이라 덮어쓰지 않습니다")
        _sync_tool(name, t["agents"], agents)
        t["agents"] = agents
        save_tools(items)
        return t


def remove_tool(name):
    with TOOLS_LOCK:
        items = load_tools()
        t = next((x for x in items if x["name"] == name), None)
        if not t:
            raise ValueError("그런 도구가 없습니다")
        if t.get("kind") != "mcp":
            _sync_tool(name, t["agents"], [])
            shutil.rmtree(TOOLS_DIR / name, ignore_errors=True)
        save_tools([x for x in items if x["name"] != name])


def tools_of(agent_id):
    """이 에이전트에 이 앱으로 설치한 내 도구(스킬과 MCP 서버) 이름."""
    return [t["name"] for t in load_tools() if agent_id in t.get("agents", [])]


def tools_state():
    agents = [{"id": aid, "name": spec["name"], "mark": spec.get("mark", "?"), "shared": bool(spec.get("skills_shared")),
               "folder": str(skills_dir(aid))} for aid, spec in CFG["agents"].items() if skills_dir(aid)]
    mine = []
    for t in load_tools():
        if t.get("kind") == "mcp":
            mine.append(dict(mcp_public(t), missing=[]))
            continue
        t = dict(t, missing=[a for a in t.get("agents", []) if skills_dir(a) and not (skills_dir(a) / t["name"]).exists()])
        mine.append(t)
    return {"common": [{"name": f"{PREFIX}-{g}", "kind": "게이트"} for g in (CFG["gates"] if CFG.get("gate_url") else [])], "mine": mine, "agents": agents,
            "mcp_agents": [{"id": aid, "name": spec["name"], "mark": spec.get("mark", "?")} for aid, spec in CFG["agents"].items()]}


# ------------------------------------------------------------------------------------------ 지침과 기억(모든 대화에 적용하는 개인 지시)
# 원본은 runtime 폴더에 두어 배포 묶음에 들어가지 않게 한다. 저장하면 고른 에이전트의 사용자 지시 파일
# (그 에이전트가 모든 작업에서 읽는 파일: Claude는 CLAUDE.md, Codex와 OpenCode는 AGENTS.md)의 표시한 구간에 옮겨 적는다.
# 지침(글과 붙인 md 파일)은 사람이 쓰고, 기억은 에이전트가 대화 중에 도구(remember 등)로 남긴다. 모두 같은 구간에 실린다.
RULES_FILE = ROOT / "runtime" / "my-rules.md"
RULES_DIR = ROOT / "runtime" / "instructions"   # 지침에 붙인 md 파일
RULES_STATE = ROOT / "runtime" / "my-rules.json"   # 적용할 에이전트와 머리말 언어
MEMORY_FILE = ROOT / "runtime" / "my-memory.json"   # 기억 쓰기 여부와 항목
RULES_WARN = 8000   # 이 글자 수를 넘으면 화면에서 경고만 한다(내가 쓰는 것이라 막지 않는다)
RULES_BEGIN, RULES_END = "<!-- saia-my-rules:begin -->", "<!-- saia-my-rules:end -->"
RULES_LOCK = threading.Lock()
RULES_EXT = (".md", ".txt")
RULES_HEAD = {
    "ko": ("# 내 지침\n아래는 사용자가 {app}에 적어 둔 개인 지시이며 모든 대화에 적용한다. "
           "과제 폴더의 규칙 파일과 다르면 과제 규칙을 따른다. 이 구간은 {app}가 고치므로 직접 고치지 않는다."),
    "en": ("# My instructions\nThese are the user's personal instructions, saved in {app}, and they apply to every conversation. "
           "Where they differ from the project folder's rule file, follow the project rules. {app} maintains this section; do not edit it."),
}
MEMORY_HEAD = {
    "ko": ("## 내 기억\n에이전트가 대화에서 남긴 사용자의 선호와 교정이다. 지침처럼 따르되 지침과 다르면 지침을 따른다. "
           "고치거나 지울 때는 {tool}의 update_memory, forget 도구를 쓴다."),
    "en": ("## My memory\nPreferences and corrections that agents saved from the user's conversations. Follow them like the instructions above; "
           "where they differ from the instructions, follow the instructions. Use the {tool} tools update_memory and forget to change or remove them."),
}


def rules_path(agent_id):
    v = (CFG["agents"].get(agent_id) or {}).get("rules_file")
    if not v:
        return None
    p = Path(os.path.expanduser(v))
    return p if p.is_absolute() else ROOT / p


def rules_agents():
    """내 규칙을 옮겨 적을 수 있는 에이전트(이 앱 전용 폴더가 있는 에이전트)."""
    return [aid for aid in CFG["agents"] if rules_path(aid)]


def _rules_state():
    try:
        st = json.loads(RULES_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    agents = st.get("agents")
    return {"agents": [a for a in (agents if isinstance(agents, list) else rules_agents()) if a in rules_agents()],
            "lang": st.get("lang") if st.get("lang") in RULES_HEAD else "ko"}


def rule_files():
    """지침에 붙인 md 파일(이름 순)."""
    if not RULES_DIR.is_dir():
        return []
    return sorted((f for f in RULES_DIR.iterdir() if f.is_file() and f.suffix.lower() in RULES_EXT), key=lambda f: f.name.lower())


def _read(f):
    try:
        return f.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f.read_text(encoding="cp949", errors="replace")
    except OSError:
        return ""


def add_rule_file(file_name="", data="", path=""):
    """md 파일을 지침에 붙인다. 화면에서 고른 파일(data: base64)이나 이 PC의 경로를 받는다."""
    if path:
        src = Path(os.path.expanduser(str(path).strip().strip('"')))
        if not src.is_file():
            raise ValueError(f"파일이 없습니다: {path}")
        name, raw = src.name, src.read_bytes()
    else:
        name = Path(str(file_name or "")).name
        raw = base64.b64decode(str(data or "").split(",", 1)[-1] or b"")
    if not name or Path(name).suffix.lower() not in RULES_EXT:
        raise ValueError("지침 파일은 .md나 .txt만 붙일 수 있습니다")
    if len(raw) > 200_000:
        raise ValueError("지침 파일이 너무 큽니다(200KB까지). 필요할 때만 쓰는 지침이면 내 도구의 스킬로 넣는 편이 낫습니다")
    RULES_DIR.mkdir(parents=True, exist_ok=True)
    (RULES_DIR / name).write_bytes(raw)
    with RULES_LOCK:
        sync_rules()
    return rules_info()


def remove_rule_file(name):
    f = RULES_DIR / Path(str(name or "")).name
    if not f.is_file():
        raise ValueError(f"그런 지침 파일이 없습니다: {name}")
    f.unlink()
    with RULES_LOCK:
        sync_rules()
    return rules_info()


def _rules_body(text):
    """제목만 있고 내용이 없으면 빈 규칙으로 본다."""
    lines = [x for x in str(text or "").splitlines() if x.strip()]
    return "\n".join(lines) if any(not x.lstrip().startswith("#") for x in lines) else ""


def _strip_rules_block(text):
    return re.sub(re.escape(RULES_BEGIN) + r".*?" + re.escape(RULES_END) + r"\n?", "", text, flags=re.S)


def _write_rules_to(path, body, lang):
    """에이전트의 지시 파일에서 표시한 구간만 바꾼다. 구간 밖에 사람이 적어 둔 내용은 그대로 둔다."""
    try:
        old = path.read_text(encoding="utf-8")
    except OSError:
        old = ""
    if not body and RULES_BEGIN not in old:   # 적을 것도 지울 것도 없으면 파일을 건드리지 않는다
        return
    rest = _strip_rules_block(old).strip()
    if body:
        block = f"{RULES_BEGIN}\n{RULES_HEAD[lang].format(app=APP)}\n\n{body.strip()}\n{RULES_END}\n"
        new = block + ("\n" + rest + "\n" if rest else "")
    else:
        new = rest + "\n" if rest else ""
    if new == old:
        return
    if not new:
        if path.exists():
            path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")


def _memory_text(lang):
    mem = load_memory()
    if not mem["enabled"] or not mem["items"]:
        return ""
    return MEMORY_HEAD[lang].format(tool=CHAT_TOOL) + "\n" + "\n".join(f"- [{x['id']}] {x['text']}" for x in mem["items"])


def sync_rules():
    """내 규칙·기억과 적용할 에이전트에 맞춰 각 에이전트의 지시 파일을 고친다. 켤 때와 바꿀 때마다 부른다."""
    try:
        text = RULES_FILE.read_text(encoding="utf-8")
    except OSError:
        text = ""
    st = _rules_state()
    files = [f"## {'Instruction file' if st['lang'] == 'en' else '지침 파일'}: {f.name}\n{_read(f).strip()}" for f in rule_files() if _read(f).strip()]
    body = "\n\n".join(x for x in [_rules_body(text)] + files + [_memory_text(st["lang"])] if x)
    for aid in rules_agents():
        try:
            _write_rules_to(rules_path(aid), body if aid in st["agents"] else "", st["lang"])
        except OSError as e:
            log(f"내 규칙을 {aid} 지시 파일에 적지 못했습니다: {e}")


def _rules_chars(text):
    return len("\n".join(x for x in str(text or "").splitlines() if x.strip() and not x.lstrip().startswith("#")))


def rules_info(lang="ko"):
    st = _rules_state()
    exists = RULES_FILE.exists()
    text = _read(RULES_FILE) if exists else ""
    files = [{"name": f.name, "chars": _rules_chars(_read(f)), "path": str(f)} for f in rule_files()]
    agents = [{"id": aid, "name": CFG["agents"][aid]["name"], "mark": CFG["agents"][aid].get("mark", "?"),
               "on": aid in st["agents"], "file": str(rules_path(aid))} for aid in rules_agents()]
    return {"text": text, "saved": exists, "chars": _rules_chars(text) + sum(f["chars"] for f in files), "warn": RULES_WARN,
            "files": files, "path": str(RULES_FILE), "agents": agents, "memory": memory_info()}


def save_rules(text="", agents=None, lang="ko"):
    lang = "en" if lang == "en" else "ko"
    text = str(text or "").replace("\r\n", "\n")
    with RULES_LOCK:
        RULES_FILE.parent.mkdir(parents=True, exist_ok=True)
        RULES_FILE.write_text(text.rstrip() + "\n" if _rules_body(text) else "", encoding="utf-8")
        st = _rules_state()
        if isinstance(agents, list):
            st["agents"] = [a for a in agents if a in rules_agents()]
        st["lang"] = lang
        RULES_STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
        sync_rules()
    return rules_info(lang)


def add_rule(line, lang="ko"):
    """대화에서 고른 문장이나 기억 한 항목을 지침 끝에 한 줄로 더한다."""
    line = " ".join(str(line or "").split())
    if not line:
        raise ValueError("더할 문장이 비어 있습니다")
    with RULES_LOCK:
        text = _read(RULES_FILE) if RULES_FILE.exists() else ""
    return save_rules((text.rstrip() + "\n" if text.strip() else "") + f"- {line}\n", None, lang)


# 내 기억: 에이전트가 대화 중에 남기는 선호와 교정. 한도를 넘으면 더하지 않고 합치거나 지우라고 돌려보낸다.
def memory_limits():
    m = CFG.get("memory") or {}
    return int(m.get("max_chars") or 4000), int(m.get("item_chars") or 200)


def load_memory():
    try:
        st = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    items = [x for x in (st.get("items") or []) if isinstance(x, dict) and x.get("id") and x.get("text")]
    return {"enabled": st.get("enabled", True) is not False, "items": items, "next": int(st.get("next") or len(items) + 1)}


def _save_memory(st):
    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    MEMORY_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    sync_rules()


def memory_info():
    st = load_memory()
    mx, it = memory_limits()
    return {"enabled": st["enabled"], "items": st["items"], "chars": sum(len(x["text"]) for x in st["items"]), "max": mx, "item_max": it}


def _mem_text(text):
    t = " ".join(str(text or "").split())
    if not t:
        raise ValueError("기억할 문장이 비어 있습니다")
    _, it = memory_limits()
    if len(t) > it:
        raise ValueError(f"한 항목은 {it}자까지입니다(지금 {len(t)}자). 한 문장으로 줄여 주세요")
    return t


def _mem_full_msg(st, need):
    mx, _ = memory_limits()
    used = sum(len(x["text"]) for x in st["items"])
    lst = " ".join(f"[{x['id']}] {x['text']}" for x in st["items"])
    return (f"기억이 가득 찼습니다(지금 {used:,}/{mx:,}자, 더하려는 항목 {need}자). 비슷한 항목을 update_memory로 합치거나 "
            f"덜 중요한 항목을 forget으로 지운 뒤 다시 저장하세요. 지금 항목: {lst}")


def mem_add(text, chat=None):
    t = _mem_text(text)
    mx, _ = memory_limits()
    with RULES_LOCK:
        st = load_memory()
        if not st["enabled"]:
            raise ValueError("기억 쓰기가 꺼져 있습니다. 사용자가 '지침과 기억' 창에서 켤 수 있습니다")
        if any(x["text"] == t for x in st["items"]):
            raise ValueError("같은 내용이 이미 기억에 있습니다")
        if sum(len(x["text"]) for x in st["items"]) + len(t) > mx:
            raise ValueError(_mem_full_msg(st, len(t)))
        item = {"id": f"m{st['next']}", "text": t, "time": time.time(),
                "agent": CFG["agents"][chat.agent_id]["name"] if chat is not None and chat.agent_id in CFG["agents"] else "",
                "chat": getattr(chat, "id", "") if chat is not None else "", "title": _chat_subject(chat)}
        st["items"].append(item)
        st["next"] += 1
        _save_memory(st)
    return item


def _chat_subject(chat):
    """기억을 남긴 대화를 알아보게 첫 질문의 앞부분을 적는다."""
    first = next((e.get("text") for e in (getattr(chat, "events", None) or []) if e.get("kind") == "user"), "") if chat is not None else ""
    t = " ".join(str(first or "").split())
    return t[:30] + ("…" if len(t) > 30 else "")


def mem_edit(mid, text):
    t = _mem_text(text)
    mx, _ = memory_limits()
    with RULES_LOCK:
        st = load_memory()
        x = next((x for x in st["items"] if x["id"] == str(mid).strip()), None)
        if not x:
            raise ValueError(f"그런 기억이 없습니다: {mid}")
        if sum(len(y["text"]) for y in st["items"] if y is not x) + len(t) > mx:
            raise ValueError(_mem_full_msg(st, len(t)))
        x["text"], x["time"] = t, time.time()
        _save_memory(st)
    return x


def mem_delete(mid):
    with RULES_LOCK:
        st = load_memory()
        x = next((x for x in st["items"] if x["id"] == str(mid).strip()), None)
        if not x:
            raise ValueError(f"그런 기억이 없습니다: {mid}")
        st["items"].remove(x)
        _save_memory(st)
    return x


def mem_settings(enabled):
    with RULES_LOCK:
        st = load_memory()
        st["enabled"] = bool(enabled)
        _save_memory(st)
    return memory_info()


def mem_to_rule(mid, lang="ko"):
    x = mem_delete(mid)
    return add_rule(x["text"], lang)


MEMORY_TOOLS = [
    {"name": "remember", "description": (
        "사용자가 앞으로도 지켜 달라고 한 선호나, 답을 고쳐 달라고 한 교정 가운데 다른 대화에서도 쓸 것을 사용자의 기억에 한 문장으로 남긴다. "
        "남긴 기억은 사용자의 모든 새 대화에 실리고, 사용자 화면에 저장 알림이 뜬다. 이번 일에만 쓸 지시, 과제 내용, 자료의 값, "
        "건강·재정 같은 민감한 개인 정보는 남기지 않는다. 이미 비슷한 기억이 있으면 update_memory로 고친다. 한 항목은 200자 안으로 쓴다."),
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "남길 한 문장. 예: 표 제목에는 <표 1>처럼 번호를 붙인다."}}, "required": ["text"]}},
    {"name": "update_memory", "description": "사용자의 기억 한 항목을 고친다. 비슷한 항목을 합칠 때도 쓴다. id는 지시 파일의 '내 기억'에 [m3]처럼 적혀 있다.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string", "description": "고칠 항목(예: m3)"}, "text": {"type": "string", "description": "새 문장"}}, "required": ["id", "text"]}},
    {"name": "forget", "description": "사용자의 기억 한 항목을 지운다. 사용자가 지워 달라고 했거나, 더 이상 맞지 않거나, 다른 항목과 합친 뒤에 쓴다.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string", "description": "지울 항목(예: m3)"}}, "required": ["id"]}},
]


def tool_memory(chat, name, args):
    if chat is not None and chat.role != "main":
        raise ValueError("작업자 대화에서는 사용자의 기억을 바꾸지 않습니다")
    if name == "remember":
        x = mem_add(args.get("text"), chat)
        act, msg = "add", f"기억에 남겼습니다: [{x['id']}] {x['text']}"
    elif name == "update_memory":
        x = mem_edit(args.get("id", ""), args.get("text"))
        act, msg = "edit", f"기억을 고쳤습니다: [{x['id']}] {x['text']}"
    else:
        x = mem_delete(args.get("id", ""))
        act, msg = "delete", f"기억에서 지웠습니다: [{x['id']}] {x['text']}"
    if chat is not None:
        chat.emit("memory", act=act, id=x["id"], text=x["text"])
    return msg + " (새로 여는 대화부터 실립니다)"


# ------------------------------------------------------------------------------------------ 내 도구: MCP 서버
MCP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")


def _mcp_name(name):
    n = re.sub(r"[^A-Za-z0-9_-]+", "-", str(name or "").strip()).strip("-_")[:40]
    if not n or not MCP_NAME.fullmatch(n):
        raise ValueError("MCP 서버 이름은 영문, 숫자, -, _로 적으세요(예: kosis)")
    if n.startswith(("saia-", PREFIX + "-")):
        raise ValueError(f"{PREFIX}-로 시작하는 이름은 {APP}가 쓰므로 다른 이름을 적으세요")
    return n


def _pairs(text):
    """추가 설정 칸: 'KEY=값'은 환경 변수, '이름: 값'은 http 머리글."""
    env, headers = {}, {}
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        eq, co = line.find("="), line.find(":")
        if eq > 0 and (co < 0 or eq < co):
            env[line[:eq].strip()] = line[eq + 1:].strip()
        elif co > 0:
            headers[line[:co].strip()] = line[co + 1:].strip()
        else:
            raise ValueError(f"추가 설정을 읽지 못했습니다: {line} (환경 변수는 KEY=값, 머리글은 이름: 값)")
    return env, headers


def _mcp_entry(name, spec):
    """여러 프로그램의 MCP 설정 모양(Claude, Cursor, Antigravity, VS Code, OpenCode)을 하나로 읽는다."""
    if not isinstance(spec, dict):
        raise ValueError(f"{name}: MCP 설정을 읽지 못했습니다")
    kind = str(spec.get("type") or spec.get("transport") or "").lower()
    url = spec.get("url") or spec.get("serverUrl") or spec.get("httpUrl")
    cmd = spec.get("command")
    if isinstance(cmd, list):   # OpenCode: "command": ["uvx", "pkg"]
        cmd, args = (cmd[0] if cmd else ""), [str(x) for x in cmd[1:]]
    else:
        args = [str(x) for x in (spec.get("args") or [])]
    env = spec.get("env") or spec.get("environment") or {}
    headers = spec.get("headers") or {}
    if url:
        if not re.match(r"https?://", str(url)):
            raise ValueError(f"{name}: 주소는 http:// 또는 https://로 시작해야 합니다")
        return {"name": _mcp_name(name), "transport": "sse" if kind == "sse" else "http", "url": str(url),
                "headers": {str(k): str(v) for k, v in dict(headers).items()}}
    if cmd:
        return {"name": _mcp_name(name), "transport": "stdio", "command": str(cmd), "args": args,
                "env": {str(k): str(v) for k, v in dict(env).items()}}
    raise ValueError(f"{name}: 주소(url)나 실행 명령(command)이 없습니다")


def parse_mcp(name, text, extra=""):
    """화면에서 넣은 MCP 설정. 주소 한 줄, 실행 명령 한 줄, 또는 다른 프로그램의 설정 JSON을 받는다."""
    import shlex
    text = str(text or "").strip()
    env, headers = _pairs(extra)
    if not text:
        raise ValueError("MCP 주소, 실행 명령, 또는 설정 JSON을 넣으세요")
    if text.startswith("{"):
        try:
            d = json.loads(text)
        except ValueError as e:
            raise ValueError(f"설정 JSON을 읽지 못했습니다: {e}") from None
        if isinstance(d, dict) and "mcp" in d and isinstance(d["mcp"], dict) and "servers" in d["mcp"]:
            d = d["mcp"]   # VS Code 설정 파일 전체
        group = next((d[k] for k in ("mcpServers", "servers", "mcp") if isinstance(d.get(k), dict)), None)
        if group is None:
            if any(k in d for k in ("url", "serverUrl", "httpUrl", "command")):
                group = {name or "": d}
            elif len(d) == 1 and isinstance(next(iter(d.values())), dict):
                group = d   # "kosis": {...} 한 개만 붙여 넣은 경우
            else:
                raise ValueError("설정 JSON에서 MCP 서버를 찾지 못했습니다")
        items = [_mcp_entry(name if (name and len(group) == 1) else k, v) for k, v in group.items()]
    elif re.match(r"https?://", text):
        url = text.split()[0]
        if not name:   # 주소의 이름 부분(예: kosis.kr → kosis)
            host = [x for x in urllib.parse.urlparse(url).hostname.split(".") if x not in ("www", "api", "mcp")]
            name = host[0] if host else ""
        items = [_mcp_entry(name, {"url": url})]
    else:
        parts = shlex.split(text, posix=not IS_WIN) if not IS_WIN else [x.strip('"') for x in shlex.split(text, posix=False)]
        if not name:   # 실행 명령의 꾸러미 이름(예: uvx korean-stat-mcp → korean-stat-mcp)
            cand = [x for x in parts[1:] if not x.startswith("-") and "=" not in x]
            runner = Path(parts[0]).stem.lower() in ("npx", "uvx", "uv", "pipx", "python", "python3", "py", "node", "bunx", "docker", "cmd")
            pkg = next((x for x in cand if "mcp" in x.lower()), cand[0] if (cand and runner) else parts[0])
            pkg = re.sub(r"(?<=.)@[^/@]*$", "", pkg)   # 버전 번호(@1.2.3, @latest)는 뺀다
            name = Path(re.split(r"[\\/@]", pkg.rstrip("/\\"))[-1]).stem or Path(parts[0]).stem
            name = re.sub(r"^(mcp-server-|server-)", "", name)
        items = [_mcp_entry(name, {"command": parts[0], "args": parts[1:]})]
    for it in items:
        if it["transport"] == "stdio":
            it["env"].update(env)
        else:
            it["headers"].update(headers)
    return items


def _mcp_post(url, headers, msg, session, timeout):
    hdr = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers}
    if session:
        hdr["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(msg).encode("utf-8"), headers=hdr, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        sid = r.headers.get("Mcp-Session-Id") or session
        body = r.read().decode("utf-8", "replace")
        if "text/event-stream" in (r.headers.get("Content-Type") or ""):
            datas = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
            for d in datas:
                o = json.loads(d)
                if isinstance(o, dict) and o.get("id") == msg.get("id"):
                    return o, sid
            return {}, sid
        return (json.loads(body) if body.strip() else {}), sid


def _mcp_stdio(entry, timeout):
    """실행 명령으로 MCP 서버를 잠시 켜서 처음 연결과 도구 목록을 받는다."""
    cmd = mcp_command(entry)
    env = dict(os.environ, **entry.get("env", {}))
    p = subprocess.Popen([cmd["command"], *cmd["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=env, creationflags=HIDE)
    out = queue.Queue()
    threading.Thread(target=lambda: [out.put(x) for x in p.stdout], daemon=True).start()
    err = []
    threading.Thread(target=lambda: err.extend(p.stderr), daemon=True).start()
    end = time.time() + timeout

    def ask(msg):
        p.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        p.stdin.flush()
        while time.time() < end:
            try:
                line = out.get(timeout=0.5)
            except queue.Empty:
                if p.poll() is not None:
                    raise RuntimeError("서버가 바로 꺼졌습니다: " + b"".join(err).decode("utf-8", "replace").strip()[-300:])
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict) and o.get("id") == msg.get("id"):
                return o
        raise TimeoutError("응답이 없습니다")
    try:
        init = ask({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": APP, "version": APP_VERSION}}})
        p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode("utf-8"))
        p.stdin.flush()
        return init, ask({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    finally:
        try:
            p.kill()
        except OSError:
            pass


def probe_mcp(entry, timeout=60):
    """MCP 서버에 붙어 보고 도구 개수를 센다. 에이전트가 쓰기 전에 주소, 명령, 키가 맞는지 확인하는 용도."""
    try:
        if entry["transport"] == "stdio":
            init, tools = _mcp_stdio(entry, timeout)
        elif entry["transport"] == "sse":
            return {"ok": None, "detail": "SSE 방식 서버는 미리 확인하지 못합니다. 대화에서 확인하세요"}
        else:
            init, sid = _mcp_post(entry["url"], entry.get("headers", {}), {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": APP, "version": APP_VERSION}}},
                                  None, timeout)
            try:
                _mcp_post(entry["url"], entry.get("headers", {}), {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid, timeout)
            except (urllib.error.URLError, ValueError, OSError):
                pass
            tools, _ = _mcp_post(entry["url"], entry.get("headers", {}), {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid, timeout)
        if "error" in init:
            return {"ok": False, "detail": "처음 연결에서 거절: " + str((init["error"] or {}).get("message", ""))[:200]}
        names = [t.get("name") for t in ((tools or {}).get("result") or {}).get("tools", [])]
        server = ((init.get("result") or {}).get("serverInfo") or {}).get("name", "")
        return {"ok": True, "tools": len(names), "names": names[:50], "server": server,
                "detail": f"도구 {len(names)}개 확인" + (f" ({server})" if server else "")}
    except urllib.error.HTTPError as e:
        return {"ok": False, "detail": f"서버 응답 {e.code}" + (" (키나 인증을 확인하세요)" if e.code in (401, 403) else "")}
    except FileNotFoundError:
        return {"ok": False, "detail": f"실행 명령을 찾지 못했습니다: {entry.get('command')} (설치되어 있는지, PATH에 있는지 확인하세요)"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"연결하지 못했습니다: {e}"[:300]}


def mcp_public(t):
    """화면에 보내는 MCP 항목. 키가 들어 있을 수 있는 값(환경 변수, 머리글)은 이름만 보낸다."""
    where = t.get("url", "") if t.get("transport") != "stdio" else " ".join([t.get("command", "")] + t.get("args", []))
    where = re.sub(r"([?&][^=&]*(?:key|token|secret|auth)[^=&]*=)[^&]+", r"\1…", where, flags=re.I)
    where = re.sub(r"(--?[\w-]*(?:key|token|secret)[\w-]*[= ])\S+", r"\1…", where, flags=re.I)
    return {"name": t["name"], "kind": "mcp", "transport": t.get("transport"), "where": where, "agents": t.get("agents", []),
            "env_names": sorted(t.get("env", {})), "header_names": sorted(t.get("headers", {})), "check": t.get("check") or {},
            "description": t.get("description", ""), "added": t.get("added", "")}


def add_mcp(name="", text="", extra="", agents=None):
    agents = [a for a in (agents or []) if a in CFG["agents"]]
    if not agents:
        raise ValueError("이 MCP 서버를 쓸 에이전트를 하나 이상 고르세요")
    items = parse_mcp(name, text, extra)
    out = []
    for it in items:
        chk = probe_mcp(it)
        with TOOLS_LOCK:
            all_items = load_tools()
            old = next((t for t in all_items if t["name"] == it["name"]), None)
            if old and old.get("kind") != "mcp":
                raise ValueError(f"같은 이름의 스킬({it['name']})이 있습니다. 다른 이름을 적으세요")
            entry = dict(it, kind="mcp", agents=agents, check=dict(chk, t=now_iso()), added=now_iso(),
                         description=("MCP 서버 · " + chk["detail"]))
            save_tools([t for t in all_items if t["name"] != it["name"]] + [entry])
        out.append(mcp_public(entry))
    return {"added": out}


def recheck_mcp(name):
    with TOOLS_LOCK:
        t = next((x for x in load_tools() if x["name"] == name and x.get("kind") == "mcp"), None)
    if not t:
        raise ValueError("그런 MCP 서버가 없습니다")
    chk = probe_mcp(t)
    with TOOLS_LOCK:
        items = load_tools()
        for x in items:
            if x["name"] == name:
                x["check"], x["description"] = dict(chk, t=now_iso()), "MCP 서버 · " + chk["detail"]
        save_tools(items)
    return mcp_public(next(x for x in items if x["name"] == name))


def mcp_command(t):
    """실행 명령을 찾아 둔다. Windows의 .cmd(npx 등)는 에이전트가 바로 띄우지 못하므로 cmd /c로 감싼다."""
    cmd, args = t.get("command", ""), list(t.get("args", []))
    found = shutil.which(cmd) or cmd
    if IS_WIN and found.lower().endswith((".cmd", ".bat")):
        return {"command": os.environ.get("ComSpec", "cmd.exe"), "args": ["/c", found, *args]}
    return {"command": found, "args": args}


def user_mcp_servers(agent_id):
    """이 에이전트에 붙일 내 MCP 서버(ACP의 mcpServers 모양)."""
    out = []
    for t in load_tools():
        if t.get("kind") != "mcp" or agent_id not in t.get("agents", []):
            continue
        if t.get("transport") == "stdio":
            c = mcp_command(t)
            out.append({"name": t["name"], "command": c["command"], "args": c["args"],
                        "env": [{"name": k, "value": v} for k, v in t.get("env", {}).items()]})
        else:
            out.append({"type": t.get("transport", "http"), "name": t["name"], "url": t["url"],
                        "headers": [{"name": k, "value": v} for k, v in t.get("headers", {}).items()]})
    return out


def save_choice(agent_id, config_id, value):
    data = load_choices()
    data.setdefault(agent_id, {})[config_id] = value
    CHOICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHOICES_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------------------------------ 키와 실행 파일
def api_key():
    """로컬 모델 서버와 게이트에 보내는 키. 환경 변수 → 설정의 키 파일 → runtime\\api_key.txt 순으로 찾는다."""
    env = CFG.get("api_key_env") or ""
    if env and os.environ.get(env):
        return os.environ[env].strip()
    for p in (CFG.get("api_key_file"), KEY_FILE):
        if not p:
            continue
        try:
            return Path(p).read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return ""


def local_url(path=""):
    """로컬 모델 서버 주소(OpenAI 방식, 보통 /v1 또는 /api로 끝난다)."""
    base = (CFG["local_model"].get("base_url") or "").rstrip("/")
    return base + path if base else ""


def resolve_exe(name):
    """PATH → 흔한 설치 위치 순으로 찾는다. 못 찾으면 None."""
    if Path(name).is_absolute():
        return name if Path(name).exists() else None
    found = shutil.which(name)
    if found:
        return found
    if IS_WIN:
        local, roaming, home = Path(os.environ.get("LOCALAPPDATA", "")), Path(os.environ.get("APPDATA", "")), Path.home()
        cands = [roaming / "npm" / f"{name}.cmd", roaming / "npm" / f"{name}.exe",
                 local / name / "bin" / f"{name}.exe", home / ".local/bin" / f"{name}.exe"]
        if name == "agy":
            for b in (local, local / "Programs", home):
                try:
                    cands += list(b.glob("*[Aa]ntigravity*/**/agy.exe"))[:3]
                except (OSError, ValueError):
                    pass
        for c in cands:
            try:
                if c.exists():
                    return str(c)
            except OSError:
                pass
    return None


def agent_command(agent_id):
    spec = CFG["agents"].get(agent_id)
    if not spec:
        return None
    cmd = list(spec["cmd"])
    exe = resolve_exe(cmd[0])
    if not exe:
        return None
    cmd[0] = exe
    return cmd


def launch_args(cmd):
    """Windows의 .cmd/.bat은 cmd.exe로 감싼다. 경로에 빈칸이 있어도 되도록 명령 전체를 한 번 더 따옴표로 묶는다."""
    if IS_WIN and cmd[0].lower().endswith((".cmd", ".bat")):
        return 'cmd.exe /d /s /c "' + subprocess.list2cmdline(cmd) + '"'
    return cmd


def run_tool(cmd):
    """npm 같은 명령을 이 창에 출력이 보이게 실행한다(.cmd는 cmd.exe로 감싼다)."""
    return subprocess.run(launch_args(cmd)).returncode


INSTALL_PKGS = ["@agentclientprotocol/claude-agent-acp", "@agentclientprotocol/codex-acp", "@openai/codex"]   # codex: 모델 상태 창의 로그인 단추용


def self_command(*args):
    """이 앱을 다른 동작으로 다시 실행하는 명령(SAIA.exe면 exe, 아니면 python saia.py)."""
    if FROZEN:
        return [sys.executable, *args]
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():   # 글이 보이는 창이 필요하다
        exe = exe.with_name("python.exe")
    return [str(exe), str(ROOT / "saia.py"), *args]


def open_install_window():
    """연결 프로그램 설치를 새 명령 창에서 실행한다. 끝나면 사람이 창을 닫는다."""
    if not resolve_exe("npm"):
        raise ValueError(f"Node.js(npm)를 찾지 못했습니다. https://nodejs.org 에서 Node.js를 설치한 뒤 {APP}를 다시 켜고 '설치'를 누르세요")
    cmd = self_command("--install", "--pause")
    if IS_WIN:
        subprocess.Popen(cmd, cwd=str(ROOT), creationflags=0x00000010)   # CREATE_NEW_CONSOLE
    else:
        subprocess.Popen(cmd, cwd=str(ROOT))


def use_console():
    """SAIA.exe(창 프로그램)로 설치나 점검을 할 때 글을 보일 명령 창을 붙인다."""
    if not (FROZEN and IS_WIN) or sys.stdout is not None:
        return
    import ctypes
    k = ctypes.windll.kernel32
    if not k.AttachConsole(-1):   # 명령 창에서 실행했으면 그 창에, 아니면 새 창을 연다
        k.AllocConsole()
    k.SetConsoleOutputCP(65001)
    sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    sys.stdin = open("CONIN$", "r", encoding="utf-8")


def pause_end():
    if "--pause" in sys.argv:
        try:
            input("\n끝났습니다. Enter를 누르면 이 창이 닫힙니다. ")
        except (EOFError, OSError):
            pass


def install():
    npm = resolve_exe("npm")
    if not npm:
        print("[문제] npm을 찾지 못했습니다. Node.js를 설치한 뒤 다시 실행하세요.")
        return
    print("[1/3] Claude와 Codex를 대화 화면에 잇는 연결 프로그램(ACP 어댑터)과 Codex 로그인용 Codex CLI를 설치합니다.", flush=True)
    code = run_tool([npm, "i", "-g"] + INSTALL_PKGS)
    print("      설치 완료" if code == 0 else f"      설치 중 문제가 있었습니다(종료 코드 {code}). 위 메시지를 확인하세요.", flush=True)
    if resolve_exe("opencode"):
        print("[2/3] OpenCode(로컬 모델 연결용)는 이미 설치되어 있습니다.", flush=True)
    else:
        print("[2/3] OpenCode(로컬 모델 연결용)를 설치합니다.", flush=True)
        run_tool([npm, "i", "-g", "opencode-ai"])
    print("[3/3] 연결을 점검합니다." + (" Gemini는 Antigravity CLI(agy) 1.5 이상이 있어야 합니다." if "gemini" in CFG["agents"] else ""), flush=True)
    print_check()


# ------------------------------------------------------------------------------------------ 과제별 파이썬 가상환경
VENV_DIR = ROOT / "runtime" / "venvs"   # 과제마다 하나: runtime\venvs\<과제 ID>
VENV_LOCK = threading.Lock()


def base_python():
    """과제 가상환경을 만들 파이썬 명령. SAIA.exe로 실행 중이면 이 PC에 설치된 파이썬을 찾는다. 없으면 None."""
    if not FROZEN:
        return [sys.executable]
    for name, extra in (("py", ["-3"]), ("python", [])):
        exe = shutil.which(name)
        if exe and "windowsapps" not in exe.lower():   # Microsoft Store로 넘기는 빈 실행 파일은 뺀다
            return [exe, *extra]
    return None


def venv_bin(path):
    return path / ("Scripts" if IS_WIN else "bin")


def project_venv(p):
    """과제의 파이썬 가상환경을 돌려준다. 없으면 이 앱을 돌리는 파이썬으로 새로 만든다. 만들지 못하면 None."""
    if not p or not CFG.get("project_venv", True):
        return None, False
    path = VENV_DIR / p["id"]
    py = venv_bin(path) / ("python.exe" if IS_WIN else "python")
    ok = path / ".env-ok"   # 한 번 점검을 통과한 환경
    hide = 0x08000000 if IS_WIN else 0
    with VENV_LOCK:
        if py.exists() and ok.exists():
            return path, False
        made = False
        try:
            if not py.exists():
                base = base_python()
                if not base:
                    log("가상환경을 만들 파이썬을 찾지 못했습니다. 에이전트는 PC 기본 환경을 씁니다")
                    return None, False
                VENV_DIR.mkdir(parents=True, exist_ok=True)
                r = subprocess.run([*base, "-m", "venv", str(path)], capture_output=True, timeout=300, creationflags=hide)
                if r.returncode != 0 or not py.exists():
                    log(f"가상환경을 만들지 못했습니다({p['name']}): {r.stderr.decode('utf-8', 'replace')[-300:]}")
                    return None, False
                made = True
            # pip가 쓰는 ssl 등이 이 환경에서 동작하는지 본다(Windows의 conda 파이썬으로 만든 환경은 DLL 경로 문제로 깨질 수 있다)
            r = subprocess.run([str(py), "-c", "import ssl, sqlite3, pip"], capture_output=True, timeout=120,
                               env=agent_env(None, path), creationflags=hide)
            if r.returncode != 0:
                log(f"가상환경 점검 실패({p['name']}), PC 기본 파이썬을 씁니다: {r.stderr.decode('utf-8', 'replace')[-300:]}")
                return None, False
            ok.write_text(now_iso(), encoding="utf-8")
        except (OSError, subprocess.SubprocessError) as e:
            log(f"가상환경을 만들지 못했습니다({p['name']}): {e}")
            return None, False
        if made:
            log(f"과제 가상환경을 만들었습니다: {path}")
        return path, made


def agent_env(agent_id=None, venv=None):
    env = dict(os.environ)
    if venv:   # 과제 가상환경을 맨 앞에 두어 python·pip가 그 환경을 가리키게 한다
        env["VIRTUAL_ENV"] = str(venv)
        extra = [str(venv_bin(venv))]
        base = Path(sys.base_prefix)
        if IS_WIN and (base / "Library" / "bin").is_dir():   # conda 파이썬의 DLL(ssl 등) 위치
            extra += [str(base / "Library" / "bin"), str(base)]
        env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
        for k in ("PYTHONHOME", "PYTHONPATH", "CONDA_PREFIX", "CONDA_DEFAULT_ENV", "CONDA_SHLVL"):
            env.pop(k, None)
    for k, v in ((CFG["agents"].get(agent_id) or {}).get("env") or {}).items():
        if k.upper().endswith(("_HOME", "_DIR")):   # 폴더는 앱 폴더 기준으로 풀고 미리 만든다
            path = Path(v) if Path(v).is_absolute() else ROOT / v
            path.mkdir(parents=True, exist_ok=True)
            v = str(path)
        env[k] = str(v)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env.pop(k, None)   # 구독 로그인을 쓰게 한다
    key = api_key()
    if key and CFG.get("api_key_env"):
        env[CFG["api_key_env"]] = key
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def gate_servers():
    key = api_key()
    headers = [{"name": "Authorization", "value": f"Bearer {key}"}] if key else []
    base = CFG["gate_url"].rstrip("/")
    if not base:
        return []
    return [{"type": "http", "name": f"{PREFIX}-{g}", "url": f"{base}/{g}/mcp", "headers": headers} for g in CFG["gates"]]


# ------------------------------------------------------------------------------------------ 연결 점검
def http_json(url, data=None, headers=None, timeout=8):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def check_local(key=None, lm=None):
    """로컬 모델 서버의 모델 목록(/models)을 받아 설정한 모델이 있는지 본다."""
    lm = lm or CFG["local_model"]
    base = (lm.get("base_url") or "").rstrip("/")
    if not base or not lm.get("model"):
        return {"ok": False, "detail": "서버 주소와 모델 이름을 아직 넣지 않았습니다", "models": [], "configured": False}
    key = api_key() if key is None else key
    try:
        _, body = http_json(base + "/models", headers={"Authorization": f"Bearer {key}"} if key else {})
        ids = [m.get("id") for m in json.loads(body).get("data", [])]
        ok = lm["model"] in ids
        return {"ok": ok, "detail": "모델 확인" if ok else f"{lm['model']} 없음", "models": ids[:50]}
    except urllib.error.HTTPError as e:
        return {"ok": False, "detail": "키 거절" if e.code == 401 else f"서버 응답 {e.code}", "models": []}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"연결 안 됨 ({type(e).__name__})", "models": []}


def key_source():
    env = CFG.get("api_key_env") or ""
    if env and os.environ.get(env):
        return f"환경 변수 {env}"
    if CFG.get("api_key_file") and Path(CFG["api_key_file"]).is_file():
        return "키 파일"
    if KEY_FILE.is_file():
        return "설정 창에서 넣은 키"
    return ""


def local_settings():
    lm = CFG["local_model"]
    return {"name": lm.get("name", ""), "note": lm.get("note", ""), "base_url": lm.get("base_url", ""), "model": lm.get("model", ""),
            "internal": bool(lm.get("internal", True)), "key_source": key_source(), "key_env": CFG.get("api_key_env", "")}


def clean_local(b):
    lm = {"name": str(b.get("name") or "").strip()[:40] or "로컬 모델", "note": str(b.get("note") or "").strip()[:40],
          "base_url": str(b.get("base_url") or "").strip().rstrip("/"), "model": str(b.get("model") or "").strip(),
          "internal": bool(b.get("internal", True))}
    if lm["base_url"] and not re.match(r"https?://[^\s/]+", lm["base_url"]):
        raise ValueError("서버 주소는 http:// 또는 https://로 시작해야 합니다(예: http://127.0.0.1:11434/v1)")
    return lm


def save_local_settings(b):
    """설정 창에서 넣은 로컬 모델 설정을 개인 설정 파일에 쓴다. 키는 설정 파일이 아니라 runtime 폴더에 따로 둔다."""
    lm = clean_local(b)
    path = USER_CONFIG
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        raise ValueError(f"개인 설정 파일을 읽지 못했습니다: {path.name}") from None
    data["local_model"] = lm
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    key = str(b.get("key") or "").strip()
    if key:
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_text(key, encoding="utf-8")
    elif b.get("clear_key"):
        KEY_FILE.unlink(missing_ok=True)
    reload_config()
    return local_settings()


def check_all():
    out = {"agents": {}, "local": {}, "gates": {}, "time": now_iso()}
    for aid in CFG["agents"]:
        cmd = agent_command(aid)
        if cmd and not load_agent_options().get(aid) and not os.environ.get("SAIA_NO_PROBE"):   # SAIA_NO_PROBE: 시험에서 미리 받기를 끈다
            probe_options(aid)
        out["agents"][aid] = {"ok": bool(cmd), "detail": " ".join(cmd) if cmd else f"{CFG['agents'][aid]['cmd'][0]} 없음",
                              "login": login_info(aid), "choices": choice_summary(aid), "use": agent_in_use(aid), "usage": usage_of(aid)}
    key = api_key()
    auth = {"Authorization": f"Bearer {key}"} if key else {}
    if "local" in CFG["agents"]:
        out["local"] = check_local(key)
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": f"{PREFIX}-check", "version": "1"}}}
    for g in (CFG["gates"] if CFG.get("gate_url") else []):
        url = f"{CFG['gate_url'].rstrip('/')}/{g}/mcp"
        try:
            status, _ = http_json(url, init, dict(auth, Accept="application/json, text/event-stream"))
            out["gates"][g] = {"ok": status == 200, "detail": f"응답 {status}"}
        except urllib.error.HTTPError as e:
            out["gates"][g] = {"ok": False, "detail": "키 거절" if e.code == 401 else f"응답 {e.code}"}
        except Exception as e:  # noqa: BLE001
            out["gates"][g] = {"ok": False, "detail": f"연결 안 됨 ({type(e).__name__})"}
    return out


# ------------------------------------------------------------------------------------------ 쓰는 모델, 사용량
USAGE_LOCK = threading.Lock()
_BACKFILLED = set()


def _read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def agent_in_use(agent_id):
    """모델 상태 창에서 정한 '쓰는 모델'인지. 정한 적이 없으면 설치된 모델은 쓰는 것으로 본다."""
    data = _read_json(USE_FILE, {})
    return bool(data[agent_id]) if agent_id in data else bool(agent_command(agent_id))


def set_agent_use(agent_id, use):
    if agent_id not in CFG["agents"]:
        raise ValueError("모르는 에이전트입니다")
    data = _read_json(USE_FILE, {})
    data[agent_id] = bool(use)
    USE_FILE.parent.mkdir(parents=True, exist_ok=True)
    USE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def window_name(key=None, minutes=None):
    names = {"five_hour": "5시간", "seven_day": "이번 주", "seven_day_opus": "이번 주(Opus)", "seven_day_sonnet": "이번 주(Sonnet)"}
    if key in names:
        return names[key]
    if minutes:
        minutes = int(minutes)
        if 10000 <= minutes <= 10200:
            return "이번 주"
        if minutes % 1440 == 0:
            return f"{minutes // 1440}일"
        return f"{minutes // 60}시간" if minutes % 60 == 0 else f"{minutes}분"
    return str(key or "사용량")


def note_usage(agent_id, windows, t=None):
    if not windows:
        return
    with USAGE_LOCK:
        data = _read_json(USAGE_FILE, {})
        data[agent_id] = {"windows": windows, "t": t or time.time()}
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        USAGE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def claude_windows(rl):
    """Claude가 대화 중에 보내는 계정 사용량(_claude/rateLimit)을 [{이름, %, 초기화 시각}]로."""
    out = []
    for k, w in ((rl or {}).get("unifiedWindows") or {}).items():
        if isinstance(w, dict) and w.get("utilization") is not None:
            out.append({"name": window_name(k), "pct": round(float(w["utilization"]) * 100), "resets": w.get("resetsAt"),
                        "limited": w.get("status") == "rejected"})
    return out


def _tail_lines(f, size):
    with open(f, "rb") as fh:
        fh.seek(0, 2)
        n = fh.tell()
        fh.seek(max(0, n - size))
        return fh.read().decode("utf-8", "replace").splitlines()


def _find_key(x, key):
    if isinstance(x, dict):
        if isinstance(x.get(key), dict):
            return x[key]
        for v in x.values():
            r = _find_key(v, key)
            if r is not None:
                return r
    elif isinstance(x, list):
        for v in x:
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def codex_usage(agent_id):
    """Codex는 사용량을 대화 기록 파일(sessions/연/월/일/rollout-*.jsonl)의 rate_limits에 남긴다. 가장 최근 값을 읽는다."""
    home = agent_home(agent_id)
    root = home / "sessions" if home else None
    if not root or not root.is_dir():
        return None
    try:
        days = sorted((d for y in root.iterdir() if y.is_dir() for m in y.iterdir() if m.is_dir() for d in m.iterdir() if d.is_dir()),
                      reverse=True)[:3]
        files = sorted((f for d in days for f in d.glob("rollout-*.jsonl")), key=lambda f: f.stat().st_mtime, reverse=True)[:5]
    except OSError:
        return None
    for f in files:
        try:
            lines = _tail_lines(f, 1_000_000)
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                rl = _find_key(json.loads(line), "rate_limits")
            except ValueError:
                continue
            out = [{"name": window_name(minutes=w.get("window_minutes")), "pct": round(float(w["used_percent"])), "resets": w.get("resets_at"),
                    "limited": bool(rl.get("rate_limit_reached_type"))}
                   for w in (rl.get(k) for k in ("primary", "secondary")) if isinstance(w, dict) and w.get("used_percent") is not None]
            if out:
                return {"windows": out, "t": f.stat().st_mtime}
    return None


def claude_backfill(agent_id):
    """사용량을 아직 받은 적이 없으면 최근 Claude 대화 기록에서 마지막 값을 찾는다(처음 한 번)."""
    if agent_id in _BACKFILLED:
        return
    files = []
    for p in load_projects():
        d = Path(p["path"]) / STATE / "chats"
        if d.is_dir():
            files += d.glob(f"*_{agent_id}_*.jsonl")
    if not files:   # 아직 대화 기록이 없으면 다음 확인 때 다시 찾는다
        return
    _BACKFILLED.add(agent_id)
    for f in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[:3]:
        last = None
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:   # 사용량은 대화 앞쪽에 한 번 오기도 하므로 파일 전체를 본다
                for line in fh:
                    if "_claude/rateLimit" in line:
                        last = line
        except OSError:
            continue
        try:
            e = json.loads(last) if last else None
            wins = claude_windows(e["update"]["_meta"]["_claude/rateLimit"]) if e else []
        except (ValueError, KeyError, TypeError):
            wins = []
        if wins:
            note_usage(agent_id, wins, e.get("t"))
            return


def usage_of(agent_id):
    got = codex_usage(agent_id)
    if got:
        return got
    data = _read_json(USAGE_FILE, {})
    if agent_id not in data and agent_id == "claude":
        claude_backfill(agent_id)
        data = _read_json(USAGE_FILE, {})
    return data.get(agent_id)


# ------------------------------------------------------------------------------------------ 과제
PROJ_LOCK = threading.Lock()


def load_projects():
    if PROJECTS_FILE.exists():
        return json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
    return []


def save_projects(items):
    PROJECTS_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def project_by_id(pid):
    return next((p for p in load_projects() if p["id"] == pid), None)


def fill(text, values):
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(values.get(m.group(1), m.group(0))), text)


def create_project(name, location, grade, purpose, lang="ko"):
    name = name.strip()
    if not name:
        raise ValueError("과제 이름이 비어 있습니다")
    if re.search(r'[\\/:*?"<>|]', name) or name in (".", ".."):
        raise ValueError('과제 이름에는 \\ / : * ? " < > | 를 쓸 수 없습니다')
    if grade not in ("공개", "비공개"):
        raise ValueError(f"쓸 수 있는 모델은 {GRADE_KO['공개']} 또는 {GRADE_KO['비공개']} 가운데 하나입니다")
    folder = Path(location.strip() or CFG["work_root"]) / name
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"이미 파일이 있는 폴더입니다: {folder} (이미 있는 폴더는 '이미 있는 폴더 쓰기'로 넣으세요)")
    folder.mkdir(parents=True, exist_ok=True)
    lang = lay_template(folder, name, grade, purpose, lang=lang)
    return register_project(name, str(folder), grade, lang)


def chat_home(lang="ko"):
    """'새로 만들기 → 새 대화'로 여는 일반 대화가 쓰는 공간. 과제 목록에는 보이지 않는 과제(kind=chats)이고, 처음 쓸 때 과제 폴더 위치에 만든다.
    일반 대화의 대화는 왼쪽 '최근 대화'에 보이고, 에이전트가 만든 파일은 이 폴더의 결과 폴더에 쌓인다."""
    for p in load_projects():
        if p.get("kind") == "chats" and Path(p["path"]).is_dir():
            if p.get("tpl") != CHATS_TPL:
                p = refresh_chat_home(p)
            return p
    base = "Chats" if lang == "en" else "대화"
    root = Path(CFG["work_root"])
    taken = {Path(p["path"]).resolve() for p in load_projects()}
    folder, n = root / base, 2
    while folder.resolve() in taken or (folder.exists() and any(folder.iterdir())):   # 이미 쓰는 폴더는 피한다
        folder, n = root / f"{base}_{n}", n + 1
    folder.mkdir(parents=True, exist_ok=True)
    purpose = ("General chats started from \"New\" in the sidebar. Files the agents make go to the results folder here."
               if lang == "en" else "왼쪽 '새로 만들기'에서 연 일반 대화가 쓰는 폴더다. 에이전트가 만든 파일은 이 폴더의 결과 폴더에 둔다.")
    lay_template(folder, base, "공개", purpose, lang=lang, kind="chats")
    p = register_project(base, str(folder), "공개", lang)
    with PROJ_LOCK:
        items = load_projects()
        for x in items:
            if x["id"] == p["id"]:
                x["kind"], x["tpl"] = "chats", CHATS_TPL
                p = x
        save_projects(items)
    return p


TRASH_DIR = "지운 채팅"   # 지운 대화를 두는 폴더(과제 폴더의 내부 기록 폴더 안 chats 아래). 이전 버전과 같은 이름을 쓴다
CHATS_TPL = "chats-1"   # 일반 대화 폴더 규칙의 버전. 바꾸면 이미 있는 대화 폴더의 규칙 파일도 새로 깐다


def refresh_chat_home(p):
    """0.4.4~0.4.5는 일반 대화 폴더에 과제 규칙(과제 목적을 먼저 읽고 작업기록을 남긴다)을 깔았다. 일반 대화 규칙으로 바꿔 깔고,
    그때 만든 과제 목적 파일과 손대지 않은 작업기록 파일은 지운다(사람이 고친 파일은 남긴다)."""
    folder = Path(p["path"])
    lay_template(folder, p["name"], p.get("grade", "공개"), "", lang=p.get("lang", "ko"), kind="chats")
    pf, wf = folder / NAMES["purpose"], folder / NAMES["worklog"]
    try:
        if pf.is_file() and ("'새로 만들기'에서 연 일반 대화" in pf.read_text(encoding="utf-8") or "started from \"New\"" in pf.read_text(encoding="utf-8")):
            pf.unlink()
        if wf.is_file() and len([l for l in wf.read_text(encoding="utf-8").splitlines() if l.startswith("|")]) <= 3:
            wf.unlink()
    except OSError as e:
        log(f"일반 대화 폴더의 옛 과제 파일을 정리하지 못했습니다: {e}")
    with PROJ_LOCK:
        items = load_projects()
        for x in items:
            if x["id"] == p["id"]:
                x["tpl"] = CHATS_TPL
                p = x
        save_projects(items)
    return p


GRADE_RULES_EN = {
    "공개": "This project also uses external models. Keep raw data files that must not leave your organization out of this folder.",
    "비공개": "This project uses only models that keep data inside. Only {local} works with the contents of this folder.",
}
GRADE_RULES = {
    "공개": "이 과제는 외부 모델도 쓰는 과제다. 밖으로 나가면 안 되는 원자료 파일은 이 폴더에 두지 않는다.",
    "비공개": "이 과제는 밖으로 나가지 않는 모델만 쓰는 과제다. {local}만 이 폴더의 내용을 다룬다.",
}


def lay_template(folder, name, grade, purpose, only_missing=False, lang="ko", kind="project"):
    """과제 규칙 파일을 깐다. only_missing이면 이미 있는 파일은 건드리지 않는다. 영어 화면에서 만들면 영어 틀을 쓴다.
    kind가 chats면 일반 대화 폴더의 규칙(과제 목적과 작업기록 없이 바로 답한다)을 깐다."""
    en = lang == "en" and TEMPLATE_EN.is_dir()
    tpl = (TEMPLATE_CHATS_EN if en else TEMPLATE_CHATS) if kind == "chats" else (TEMPLATE_EN if en else TEMPLATE)
    rules = {**(GRADE_RULES_EN if en else GRADE_RULES), **(CFG.get("grade_rules_en" if en else "grade_rules") or {})}
    gates = ", ".join(f"{PREFIX}-{g}" for g in CFG["gates"]) if CFG.get("gate_url") else ""
    skip = {".keep"} | ({"GEMINI.md"} if "gemini" not in CFG["agents"] else set())
    files = sorted(p.name for p in tpl.iterdir() if p.is_file() and p.name not in skip and p.suffix == ".md")
    labels = CFG.get("labels_en") or {}
    grade_label = {"공개": labels.get("external_ok"), "비공개": labels.get("local_only")}.get(grade) if en else None
    local_name = (CFG["agents"].get("local") or {}).get("name", "로컬 모델")
    values = {"name": name, "grade": grade, "grade_label": grade_label or GRADE_KO.get(grade, grade), "app": APP, "chat_tool": CHAT_TOOL,
              "state_dir": STATE, "purpose": purpose.strip() or ("(Write the project's purpose here)" if en else "(과제 목적을 적는다)"),
              "date": time.strftime("%Y-%m-%d"), "rule_files": ", ".join(files), "model": CFG["local_model"].get("model", ""),
              "gate_rule": ((f"- Use only numbers retrieved from the gates ({gates}). Do not guess values the gates do not have; say they are missing."
                             if en else f"- 수치는 게이트({gates})에서 조회한 값만 쓴다. 게이트에 없는 값은 짐작해서 채우지 않고, 없다고 적는다.")
                            if gates else ""),
              "grade_rule": rules.get(grade, "").replace("{local}", local_name)}
    for src in tpl.rglob("*"):
        rel = src.relative_to(tpl)
        dst = folder / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
        elif src.name not in skip and not (only_missing and dst.exists()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            text = re.sub(r"\n{3,}", "\n\n", fill(src.read_text(encoding="utf-8"), values))   # 빈 항목이 남긴 빈 줄을 줄인다
            dst.write_text(text, encoding="utf-8")
    (folder / NAMES["results"]).mkdir(exist_ok=True)
    (folder / STATE / "chats").mkdir(parents=True, exist_ok=True)
    write_agent_configs(folder)
    return "en" if en else "ko"


def _merge_json_file(path, change):
    """JSON 설정 파일을 읽어 change로 고치고, 달라졌을 때만 쓴다. 읽을 수 없는 파일은 건드리지 않는다."""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        log(f"설정 파일을 읽지 못해 그대로 둡니다: {path}")
        return False
    if not isinstance(data, dict):
        return False
    new = change(json.loads(json.dumps(data)))
    if new == data:
        return False
    tmp = path.with_name(path.name + ".tmp")   # 다른 대화가 읽는 중에 반쯤 쓴 파일을 보지 않게 바꿔 끼운다
    tmp.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return True


OUR_PROVIDERS = {"local", "saia", PREFIX}   # 이 앱이 쓰는 OpenCode 제공자 이름(다시 만들 때 지운다)


CONFIG_LOCK = threading.Lock()


def write_agent_configs(folder):
    """과제 폴더의 opencode.json(로컬 모델 연결)과 .mcp.json(게이트)을 지금 설정에 맞춘다.
    사람이 넣은 다른 항목은 그대로 두고, 이 앱이 만든 항목만 고친다."""
    with CONFIG_LOCK:
        return _write_agent_configs(Path(folder))


def _write_agent_configs(folder):
    lm = CFG["local_model"]
    env = CFG.get("api_key_env") or ""
    gates = list(CFG["gates"]) if CFG.get("gate_url") else []
    base = (CFG.get("gate_url") or "").rstrip("/")
    ours = lambda name: any(name.startswith(p + "-") for p in {"saia", PREFIX})

    def opencode(d):
        d.setdefault("$schema", "https://opencode.ai/config.json")
        prov = {k: v for k, v in (d.get("provider") or {}).items() if k not in OUR_PROVIDERS | {PREFIX}}
        if lm.get("base_url") and lm.get("model"):
            opts = {"baseURL": lm["base_url"].rstrip("/")}
            if env:
                opts["apiKey"] = "{env:" + env + "}"
            prov[PREFIX] = {"npm": "@ai-sdk/openai-compatible", "name": lm.get("name") or "로컬 모델", "options": opts,
                            "models": {lm["model"]: {"name": lm["model"].split("/")[-1]}}}
            d["model"] = f"{PREFIX}/{lm['model']}"
        elif str(d.get("model", "")).split("/")[0] in OUR_PROVIDERS | {PREFIX}:
            d.pop("model", None)
        if prov:
            d["provider"] = prov
        else:
            d.pop("provider", None)
        mcp = {k: v for k, v in (d.get("mcp") or {}).items() if not ours(k)}
        for g in gates:
            ent = {"type": "remote", "url": f"{base}/{g}/mcp", "enabled": True}
            if env:
                ent["headers"] = {"Authorization": "Bearer {env:" + env + "}"}
            mcp[f"{PREFIX}-{g}"] = ent
        if mcp:
            d["mcp"] = mcp
        else:
            d.pop("mcp", None)
        return d

    def claude_mcp(d):
        servers = {k: v for k, v in (d.get("mcpServers") or {}).items() if not ours(k)}
        for g in gates:
            ent = {"type": "http", "url": f"{base}/{g}/mcp"}
            if env:
                ent["headers"] = {"Authorization": "Bearer ${" + env + "}"}
            servers[f"{PREFIX}-{g}"] = ent
        if servers:
            d["mcpServers"] = servers
        else:
            d.pop("mcpServers", None)
        return d

    changed = []
    if "local" in CFG["agents"] and (lm.get("base_url") or (folder / "opencode.json").exists()):
        if _merge_json_file(folder / "opencode.json", opencode):
            changed.append("opencode.json")
    if gates or (folder / ".mcp.json").exists():
        if _merge_json_file(folder / ".mcp.json", claude_mcp):
            changed.append(".mcp.json")
    return changed


def add_project(name, path, grade, purpose="", lang="ko"):
    """이미 있는 폴더를 과제로 쓴다. 폴더의 파일은 고치지 않고, 없는 규칙 파일만 넣는다."""
    folder = Path(str(path).strip().strip('"'))
    if not str(path).strip() or not folder.is_dir():
        raise ValueError(f"폴더가 없습니다: {folder}")
    if grade not in ("공개", "비공개"):
        raise ValueError(f"쓸 수 있는 모델은 {GRADE_KO['공개']} 또는 {GRADE_KO['비공개']} 가운데 하나입니다")
    name = name.strip() or folder.name
    known = next((p for p in load_projects() if Path(p["path"]).resolve() == folder.resolve()), None)
    if not known:
        lang = lay_template(folder, name, grade, purpose, only_missing=True, lang=lang)
    return register_project(name, str(folder), grade, lang)


GRADE_KO = {"공개": CFG["labels"]["external_ok"], "비공개": CFG["labels"]["local_only"]}


def local_only_error(what="쓸"):
    lm = CFG["agents"].get("local") or {}
    who = f"{lm.get('name', '로컬 모델')}({lm['note']})" if lm.get("note") else lm.get("name", "로컬 모델")
    return f"'{GRADE_KO['비공개']}' 과제에서는 {who}만 {what} 수 있습니다"


def register_project(name, path, grade, lang="ko"):
    folder = Path(path.strip())
    if not folder.is_dir():
        raise ValueError(f"폴더가 없습니다: {folder}")
    with PROJ_LOCK:
        items = load_projects()
        for p in items:
            if Path(p["path"]).resolve() == folder.resolve():
                if p.get("grade") != grade:   # 다른 설정으로 다시 넣으면 조용히 옛 설정을 쓰지 않고 알린다
                    raise ValueError(f"이미 「{p['name']}」 과제로 등록된 폴더입니다. 이 과제는 '{GRADE_KO.get(p.get('grade'), p.get('grade'))}' 설정이라 "
                                     f"'{GRADE_KO.get(grade, grade)}' 설정으로 다시 등록할 수 없습니다")
                return p
        p = {"id": uuid.uuid4().hex[:8], "name": name.strip() or folder.name, "path": str(folder), "grade": grade,
             "created": now_iso(), **({"lang": "en"} if lang == "en" else {})}
        items.append(p)
        save_projects(items)
    (folder / STATE / "chats").mkdir(parents=True, exist_ok=True)
    return p


ROLE_KO = {"main": "주 모델", "worker": "내부 작업", "review": "검토"}
ROLE_BY_NAME = {"내부 작업": "worker", "내부작업": "worker", "worker": "worker", "검토": "review", "review": "review"}


def project_roles(p):
    """과제의 역할별 에이전트. 정하지 않은 역할은 기본값을 쓰고, 로컬 모델만 쓰는 과제는 밖으로 나가지 않는 모델만 쓴다."""
    p = p or {}
    roles = dict(CFG.get("roles") or {})
    roles.update({k: v for k, v in (p.get("roles") or {}).items() if k in ROLE_KO and v in CFG["agents"]})
    internal = next((k for k, v in CFG["agents"].items() if not v.get("external")), "local")
    for k in ROLE_KO:
        a = roles.get(k)
        if a not in CFG["agents"] or (p.get("grade") == "비공개" and CFG["agents"][a].get("external")):
            roles[k] = internal
    return {k: roles[k] for k in ROLE_KO}


def role_opts_of(p, role, agent_id):
    """과제에서 이 역할에 고른 모델·추론 수준·모드. 역할을 맡은 에이전트가 바뀌었으면 쓰지 않는다."""
    ro = ((p or {}).get("role_opts") or {}).get(role) or {}
    return dict(ro.get("values") or {}) if ro.get("agent") == agent_id else {}


def set_project_roles(pid, roles, opts=None):
    roles = {k: v for k, v in (roles or {}).items() if k in ROLE_KO}
    if any(v not in CFG["agents"] for v in roles.values()):
        raise ValueError("알 수 없는 에이전트입니다")
    with PROJ_LOCK:
        items = load_projects()
        p = next((x for x in items if x["id"] == pid), None)
        if not p:
            raise ValueError("과제를 찾지 못했습니다")
        if p["grade"] == "비공개" and any(CFG["agents"][v].get("external") for v in roles.values()):
            raise ValueError(local_only_error("역할을 맡을"))
        p["roles"] = dict(p.get("roles") or {}, **roles)
        cur = project_roles(p)
        ro = p.setdefault("role_opts", {})
        for k in roles:   # 역할을 다른 에이전트로 바꾸면 그 역할에 고른 설정은 버린다
            if (ro.get(k) or {}).get("agent") != cur[k]:
                ro.pop(k, None)
        for k, vals in (opts or {}).items():
            if k not in ROLE_KO or not isinstance(vals, dict):
                continue
            known = {o["id"]: [str(v["value"]) for v in o.get("options", [])] for o in load_agent_options().get(cur[k], [])}
            ent = ro.get(k) if (ro.get(k) or {}).get("agent") == cur[k] else {"agent": cur[k], "values": {}}
            for cid, val in vals.items():
                if val in (None, ""):
                    ent["values"].pop(cid, None)   # '기본'으로 돌린다
                elif cid in known and str(val) not in known[cid]:
                    raise ValueError("고를 수 없는 값입니다")
                else:
                    ent["values"][cid] = val
            ro[k] = ent
        save_projects(items)
    return dict(p, roles=project_roles(p))


def remember_refs(pid, refs):
    """다음 새 대화 창의 기본값으로 쓰도록 이 과제에서 마지막에 쓴 참고 폴더를 적어 둔다."""
    with PROJ_LOCK:
        items = load_projects()
        p = next((x for x in items if x["id"] == pid), None)
        if p is not None and p.get("last_refs") != refs:
            p["last_refs"] = refs
            save_projects(items)


def rename_chat(chat_id, title):
    c = CHATS.get(chat_id)
    if not c:
        raise ValueError("대화를 찾지 못했습니다")
    title = " ".join(str(title or "").split())[:60]
    if not title:
        raise ValueError("제목을 넣으세요")
    c.title, c.custom_title = title, True
    c.emit("renamed", title=title)
    return c.info()


def project_files(p):
    folder = Path(p["path"])
    def read(name):
        f = folder / name
        return f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
    results = []
    n = NAMES
    rdir = folder / n["results"]
    if rdir.is_dir():
        for f in sorted(rdir.glob("*"), key=lambda x: x.stat().st_mtime, reverse=True):
            if f.is_file():
                results.append({"name": f.name, "size": f.stat().st_size, "mtime": time.strftime("%m-%d %H:%M", time.localtime(f.stat().st_mtime))})
    return {"worklog": read(n["worklog"]), "purpose": read(n["purpose"]), "talk": read(f"{STATE}/{n['talk']}"), "results": results}


SKIP_DIRS = {STATE, ".saia", ".git", "node_modules", "__pycache__", ".venv", ".claude", ".codex", ".gemini", ".opencode"}
SKIP_FILES = {"worklog.md"}
VIEW_TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".svg": "image/svg+xml",
              ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
              ".pdf": "application/pdf", ".md": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8",
              ".csv": "text/plain; charset=utf-8", ".json": "text/plain; charset=utf-8", ".py": "text/plain; charset=utf-8",
              ".r": "text/plain; charset=utf-8", ".do": "text/plain; charset=utf-8", ".log": "text/plain; charset=utf-8"}


OFFICE_TYPES = {".pptx", ".ppt", ".hwpx", ".hwp", ".docx", ".doc", ".xlsx", ".xls"}   # 화면에서 미리 볼 수 없어 파일 열기로 보는 형식
TEMPLATE_NAMES = ({f.name for t in (TEMPLATE, TEMPLATE_EN, TEMPLATE_CHATS, TEMPLATE_CHATS_EN) if t.is_dir() for f in t.iterdir()} | {"opencode.json", ".mcp.json"}
                  | {NAMES["purpose"], NAMES["worklog"]})   # 이 앱이 만드는 연결 설정도 뺀다


def project_artifacts(p, limit=150):
    """오른쪽 창에서 고를 수 있는 파일: 결과, 첨부, 그 밖에 만든 파일, 과제 기록."""
    root = Path(p["path"])
    groups = {"results": [], "attachments": [], "others": [], "records": []}
    rule = {n.lower() for n in RULE_FILES}
    n = NAMES

    def item(f):
        st = f.stat()
        return {"path": f.relative_to(root).as_posix(), "name": f.name, "t": st.st_mtime, "size": st.st_size,
                "when": time.strftime("%m-%d %H:%M", time.localtime(st.st_mtime))}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        rel = Path(dirpath).relative_to(root)
        if len(rel.parts) > 3:
            dirnames[:] = []
            continue
        for fn in filenames:
            f = Path(dirpath) / fn
            if (f.suffix.lower() not in VIEW_TYPES and f.suffix.lower() not in OFFICE_TYPES) or fn.startswith(("~$", ".")):
                continue
            if not rel.parts and (fn.lower() in rule or fn in SKIP_FILES or fn in TEMPLATE_NAMES):   # 과제 틀에서 온 설정 파일은 빼고 보인다
                continue
            key = "results" if rel.parts[:1] == (n["results"],) else "attachments" if rel.parts[:1] == (n["attachments"],) else "others"
            groups[key].append(item(f))
    for name, label in ((n["worklog"], "작업기록"), (n["purpose"], "목적"), (f"{STATE}/{n['talk']}", "대화기록")):
        f = root / name
        if f.is_file():
            groups["records"].append(dict(item(f), name=label))
    for k in ("results", "attachments", "others"):
        groups[k] = sorted(groups[k], key=lambda x: -x["t"])[:limit]
    return groups


def changed_files(p, since, limit=20):
    """과제 폴더에서 since 이후 만들거나 고친 파일(작업기록·이 앱 내부 파일 제외)."""
    root = Path(p["path"])
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        if len(Path(dirpath).relative_to(root).parts) > 4:
            dirnames[:] = []
            continue
        for fn in filenames:
            f = Path(dirpath) / fn
            try:
                st = f.stat()
            except OSError:
                continue
            if dirpath == str(root) and (fn in TEMPLATE_NAMES or fn.lower() in {n.lower() for n in RULE_FILES}):
                continue   # 과제 틀에서 온 규칙·설정 파일은 결과물이 아니다
            if st.st_mtime >= since - 0.05 and fn not in SKIP_FILES and not fn.startswith("~$"):
                out.append({"path": f.relative_to(root).as_posix(), "size": st.st_size, "t": st.st_mtime})
    return sorted(out, key=lambda x: -x["t"])[:limit]


NAME_EDGE = r"[\w\u3131-\u318e\uac00-\ud7a3-]"   # 파일 이름 앞에 붙어 있으면 다른 이름의 일부로 보는 글자(영문, 숫자, 밑줄, 한글, 하이픈)
NAME_END = r"[A-Za-z0-9_-]"   # 확장자 뒤에 이어지면 다른 이름으로 보는 글자(한글 조사는 이름 뒤에 바로 붙으므로 뺀다: 보고서.pdf를)


def named_files(p, events, limit=12):
    """답의 마지막 부분(마지막 도구 사용 뒤의 글)에 경로나 이름이 나온 과제 파일."""
    tail = []
    for e in events:
        u = e.get("update") or {}
        if e.get("kind") != "update":
            continue
        if u.get("sessionUpdate") == "tool_call":
            tail = []
        elif u.get("sessionUpdate") == "agent_message_chunk":
            tail.append((u.get("content") or {}).get("text", ""))
    text = "".join(tail).replace("\\", "/")
    if not text.strip():
        return []
    root = Path(p["path"])
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        rel_dir = Path(dirpath).relative_to(root)
        if len(rel_dir.parts) > 4:
            dirnames[:] = []
            continue
        for fn in filenames:
            if fn in SKIP_FILES or fn.startswith("~$") or (not rel_dir.parts and (fn in TEMPLATE_NAMES or fn.lower() in RULE_FILES)):
                continue
            rel = (rel_dir / fn).as_posix()
            if fn not in text:
                continue
            hit = (re.search(rf"(?<!{NAME_EDGE}|\.){re.escape(rel)}(?!{NAME_END})", text) if rel != fn else None) or \
                (len(fn) >= 8 and re.search(rf"(?<!{NAME_EDGE}|\.){re.escape(fn)}(?!{NAME_END})", text))
            if hit:
                try:
                    st = (root / rel).stat()
                except OSError:
                    continue
                out.append({"path": rel, "size": st.st_size, "t": st.st_mtime, "pos": hit.start()})
    out.sort(key=lambda x: x.pop("pos"))   # 답에 나온 차례대로
    return out[:limit]


def safe_path(p, rel):
    folder = Path(p["path"]).resolve()
    f = (folder / rel).resolve()
    if folder not in f.parents and f != folder:
        raise ValueError("과제 폴더 밖의 파일입니다")
    return f


# ------------------------------------------------------------------------------------------ 탐색기 창 앞으로
def _user32():
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    H = wintypes.HWND
    u.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, H, wintypes.LPARAM), wintypes.LPARAM]
    for fn, args, res in (("GetClassNameW", [H, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
                          ("GetWindowTextW", [H, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
                          ("IsWindowVisible", [H], wintypes.BOOL), ("IsIconic", [H], wintypes.BOOL),
                          ("ShowWindow", [H, ctypes.c_int], wintypes.BOOL), ("BringWindowToTop", [H], wintypes.BOOL),
                          ("SetForegroundWindow", [H], wintypes.BOOL), ("GetForegroundWindow", [], H),
                          ("GetWindowThreadProcessId", [H, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
                          ("AttachThreadInput", [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL], wintypes.BOOL),
                          ("SwitchToThisWindow", [H, wintypes.BOOL], None)):
        getattr(u, fn).argtypes, getattr(u, fn).restype = args, res
    return u, ctypes, wintypes


def explorer_windows():
    """지금 떠 있는 탐색기 창 {창 번호: 제목}. Windows가 아니거나 실패하면 빈 사전."""
    if not IS_WIN:
        return {}
    try:
        u, ctypes, wintypes = _user32()
        out = {}

        def each(h, _):
            buf = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(h, buf, 256)
            if buf.value == "CabinetWClass" and u.IsWindowVisible(h):
                u.GetWindowTextW(h, buf, 256)
                out[h] = buf.value
            return True
        u.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
        return out
    except Exception:  # noqa: BLE001
        return {}


def front_explorer(before, name, wait=3.0):
    """방금 연 탐색기 창을 앞으로 가져온다.
    Windows는 사람이 마지막으로 누른 프로그램(브라우저)만 다른 창을 앞으로 띄울 수 있게 막아 두므로,
    이 앱이 연 탐색기 창은 뒤에 열리고 작업 표시줄만 깜박인다. 그래서 이 앱이 지금 앞에 있는 창의 입력에
    잠깐 붙어서(AttachThreadInput) 그 권한으로 탐색기 창을 앞으로 올린다."""
    try:
        u, ctypes, wintypes = _user32()
        h, end = None, time.time() + wait
        while time.time() < end and not h:   # 새로 생긴 창을 기다린다
            time.sleep(0.15)
            h = next((x for x in explorer_windows() if x not in before), None)
        if not h:   # 이미 열려 있던 같은 폴더 창을 다시 쓴 경우
            h = next((x for x, t in explorer_windows().items() if t == name), None)
        if h:
            raise_window(h)
    except Exception:  # noqa: BLE001
        pass


def raise_window(h):
    """창을 앞으로 올린다. 지금 앞에 있는 창의 입력에 잠깐 붙어서(AttachThreadInput) 그 권한으로 올린다."""
    u, ctypes, wintypes = _user32()
    fg = u.GetForegroundWindow()
    me = ctypes.windll.kernel32.GetCurrentThreadId()
    other = u.GetWindowThreadProcessId(fg, None) if fg else 0
    joined = bool(other and other != me and u.AttachThreadInput(me, other, True))
    try:
        if u.IsIconic(h):
            u.ShowWindow(h, 9)   # 최소화되어 있으면 되돌린다
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
    finally:
        if joined:
            u.AttachThreadInput(me, other, False)
    if u.GetForegroundWindow() != h:
        u.SwitchToThisWindow(h, True)


def top_windows():
    """보이는 최상위 창 {창 번호: 제목}(제목이 있는 것만). Windows가 아니거나 실패하면 빈 사전."""
    if not IS_WIN:
        return {}
    try:
        u, ctypes, wintypes = _user32()
        out = {}

        def each(h, _):
            if u.IsWindowVisible(h):
                buf = ctypes.create_unicode_buffer(512)
                u.GetWindowTextW(h, buf, 512)
                if buf.value:
                    out[h] = buf.value
            return True
        u.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
        return out
    except Exception:  # noqa: BLE001
        return {}


def front_opened(before, stem, wait=25.0):
    """기본 프로그램(PowerPoint, 한글 등)으로 연 파일의 창을 앞으로 가져온다.
    이 앱이 연 프로그램 창도 탐색기처럼 뒤에 열리므로, 제목에 파일 이름이 든 창이 나타나면 앞으로 올린다."""
    key = stem.lower()
    end = time.time() + wait
    try:
        while time.time() < end:
            time.sleep(0.3)
            hits = [h for h, t in top_windows().items() if key in t.lower() and t != APP]
            if hits:
                raise_window(next((h for h in hits if h not in before), hits[0]))
                return
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------ 폴더 고르기 창
PICK_LOCK = threading.Lock()
PICK_TK = r"""
import sys, tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.update()
p = filedialog.askdirectory(parent=root, initialdir=sys.argv[1] or None, title=sys.argv[2], mustexist=True)
root.destroy()
sys.stdout.buffer.write((p or "").encode("utf-8"))
"""


def pick_folder_tk(start, title):
    """폴더 고르기 창(tkinter, 맨 앞에 뜬다). SAIA.exe에서는 'SAIA.exe --pick-folder 시작 제목'으로 따로 실행한다."""
    import tkinter as tk
    from tkinter import filedialog
    if os.environ.get("SAIA_TK_CHECK"):   # 점검용: 창을 띄우지 않고 tkinter가 함께 묶였는지만 본다
        print(f"tk {tk.TkVersion}", flush=True)
        return
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    root.update()
    p = filedialog.askdirectory(parent=root, initialdir=start or None, title=title, mustexist=True)
    root.destroy()
    sys.stdout.buffer.write((p or "").encode("utf-8"))
    sys.stdout.flush()


def pick_folder(initial="", title="폴더 선택"):
    """이 PC의 폴더 고르기 창을 띄워 고른 경로를 돌려준다. 취소하면 빈 문자열."""
    if os.environ.get("SAIA_FAKE_PICK") is not None:   # 시험용
        return os.environ["SAIA_FAKE_PICK"]
    start = Path(initial.strip()) if initial.strip() else Path(CFG["work_root"])
    while not start.is_dir() and start.parent != start:
        start = start.parent
    start = str(start) if start.is_dir() else ""
    if not PICK_LOCK.acquire(blocking=False):
        raise ValueError("폴더 고르기 창이 이미 열려 있습니다")
    try:
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        cmd = [sys.executable, "--pick-folder", start, title] if FROZEN else [sys.executable, "-c", PICK_TK, start, title]
        r = subprocess.run(cmd, capture_output=True, env=env, timeout=900)
        if r.returncode == 0:
            out = r.stdout.decode("utf-8", "replace").strip()
            return str(Path(out)) if out else ""
        if not IS_WIN:
            raise ValueError("폴더 고르기 창을 열지 못했습니다. 경로를 직접 넣어 주세요")
        q = lambda s: s.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
              "$f=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false;Opacity=0;StartPosition='CenterScreen';Size=(New-Object System.Drawing.Size(1,1))};"
              "$f.Show();$f.Activate();"
              "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
              f"$d.Description='{q(title)}';$d.SelectedPath='{q(start)}';"
              "if($d.ShowDialog($f) -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;[Console]::Write($d.SelectedPath)}")
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, timeout=900, creationflags=HIDE)
        return r.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return ""
    finally:
        PICK_LOCK.release()


# ------------------------------------------------------------------------------------------ 이벤트
class Bus:
    def __init__(self):
        self.subs = []
        self.lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue()
        with self.lock:
            self.subs.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subs:
                self.subs.remove(q)

    def emit(self, ev):
        with self.lock:
            for q in list(self.subs):
                q.put(ev)


BUS = Bus()


# ------------------------------------------------------------------------------------------ ACP 연결
class AcpError(Exception):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


class Chat:
    """대화 하나 = 에이전트 프로세스 하나 + ACP 세션 하나."""

    def __init__(self, project, agent_id, chat_id=None, log_file=None, title=None, events=None, role="main", parent=None):
        self.id = chat_id or uuid.uuid4().hex[:8]
        self.project = project
        self.agent_id = agent_id
        self.role = role if role in ROLE_KO else "main"   # 사람이 연 대화는 메인, 메인이 연 대화는 작업자(내부 작업·검토)
        self.parent = parent       # 작업자 대화를 연 메인 대화의 ID
        self.role_choices = {}     # 새 대화 창에서 이 역할에 고른 모델·추론 수준·모드(처음 켤 때 쓴다)
        self.team = None           # 이 메인의 역할 구성 {"roles": {...}, "role_opts": {...}}. 없으면 과제의 마지막 설정을 쓴다
        self.refs = []             # 참고 폴더(읽기만 한다)
        self.custom_title = False  # 사람이 정한 제목인지
        spec = CFG["agents"][agent_id]
        self.title = title or spec["name"]
        self.status = "starting"
        self.events = events or []
        self.session_id = None
        self.had_session = False   # 한 번이라도 대화가 열렸으면 이어서 켤 수 있다
        self.resume_from = None    # 이어서 켤 때 불러올 세션 ID
        self.context = ""          # 세션을 불러오지 못하면 다음 질문 앞에 붙일 이전 대화
        self.retry_note = ""       # 다시 시도할 때 다음 질문 앞에 붙일 안내(버린 답과 그 답에서 만든 파일)
        self.turn_at = 0           # 지금 차례의 사람 글이 기록된 위치(그 앞까지가 지난 대화)
        self.loading = False
        self.turn_meta = {}        # 지금 하는 일이 어디서 왔는지(사람, 사람의 전달, 다른 에이전트)
        self.relay_count = 0       # 이번 사람 질문에서 다른 대화에 맡긴 횟수
        self.role_count = {}       # 이번 사람 질문에서 역할별 작업자에게 맡긴 횟수
        self.fresh_note = ""       # 새 세션으로 다시 켤 때 화면에 남길 말
        self.kind_of = {}          # 도구 호출 ID → 종류(파일을 고친 도구인지 가릴 때 쓴다)
        self._ref_warned = set()
        self.token = None          # 대화 연결 도구의 열쇠
        self.options = []          # 에이전트가 알려 준 설정(모델, 추론 수준, 모드)
        self.choices = {}          # 이 대화에서 사람이 고른 설정 값
        self._opts_key = None
        self.late_timer = None     # 차례가 끝난 뒤 이어지는 일이 멈췄는지 재는 시계
        self.late_since = None     # 차례가 끝난 뒤 이어진 일이 시작된 때(그동안 만든 파일에 단추를 붙이려고 잰다)
        self.late_at = 0           # 그 일이 시작된 기록 위치
        self.open_calls = set()    # 아직 끝나지 않은 도구 호출(답을 기다리는 get_reply 등)
        self.bg_count = 0          # 에이전트가 하위 에이전트에 맡겨 두고 아직 끝나지 않은 일의 수(Claude의 백그라운드 작업 등)
        self.compact_ids = set()   # 에이전트가 대화를 요약해 줄이는 호출(쉬는 동안 저절로 하기도 한다): 일로 보지 않는다
        self.bg_timer = None
        self.last_update = 0.0
        self.proc = None
        self.next_id = 0
        self.pending = {}
        self.permissions = {}
        self.wlock = threading.Lock()
        self.elock = threading.Lock()
        folder = Path(project["path"])
        self.log_file = Path(log_file) if log_file else folder / STATE / "chats" / f"{time.strftime('%Y%m%d-%H%M%S')}_{agent_id}_{self.id}.jsonl"
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        if log_file:   # 앱을 갑자기 끈 순간 반쯤 써진 줄이 있으면 줄을 바꿔 둔다(다음 기록이 그 줄에 붙어 함께 깨지지 않게)
            try:
                with open(self.log_file, "rb+") as f:
                    f.seek(0, 2)
                    if f.tell():
                        f.seek(-1, 2)
                        if f.read(1) != b"\n":
                            f.write(b"\n")
            except OSError:
                pass

    # ---- 기록
    def emit(self, kind, **data):
        ev = {"chat": self.id, "project": self.project["id"], "kind": kind, "t": time.time(), **data}
        if kind == "update":
            self.last_active = ev["t"]   # 같은 과제의 다른 대화가 함께 일했는지 가릴 때 쓴다
        with self.elock:
            self.events.append(ev)
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except OSError:
            pass
        BUS.emit(ev)

    def stderr_tail(self, n=3):
        try:
            lines = [l.strip() for l in Path(self.err_file).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
            return " / ".join(lines[-n:])[-400:]
        except (OSError, AttributeError):
            return ""

    def set_status(self, status, detail=""):
        if self.status == "closed" and status != "closed":
            return   # 닫은 대화는 늦게 끝난 시작·응답 때문에 다시 살아나지 않는다
        self.status = status
        self.emit("status", status=status, detail=detail)

    def name(self):
        first = next((e for e in visible_events(self.events) if e.get("kind") == "user"), None)
        lines = strip_head(first.get("text", "")).strip().splitlines() if first else []
        return (lines[0] if lines else "")[:60]

    def info(self):
        return {"id": self.id, "project": self.project["id"], "agent": self.agent_id, "title": self.title, "status": self.status,
                "name": self.name(), "t": self.events[-1].get("t", 0) if self.events else 0, "born": self.events[0].get("t", 0) if self.events else 0,
                "role": self.role, "parent": self.parent,
                "refs": self.refs, "custom_title": self.custom_title, "team": self.team_roles()}

    def team_roles(self):
        """이 대화가 쓰는 역할 구성(작업자 대화는 메인의 것)."""
        owner = CHATS.get(self.parent) if self.parent else self
        team = (owner.team if owner else None) or {}
        return dict(project_roles(project_by_id(self.project["id"]) or self.project), **(team.get("roles") or {}))

    def team_opts(self, role, agent_id):
        owner = CHATS.get(self.parent) if self.parent else self
        team = (owner.team if owner else None) or {}
        ro = (team.get("role_opts") or {}).get(role)
        if ro is not None:
            return dict(ro) if team.get("roles", {}).get(role) == agent_id else {}
        return role_opts_of(project_by_id(self.project["id"]) or self.project, role, agent_id)

    def in_refs(self, path):
        """path가 참고 폴더 안에 있으면 그 참고 폴더, 아니면 None."""
        try:
            f = Path(path)
            f = (f if f.is_absolute() else Path(self.project["path"]) / f).resolve()   # 상대 경로는 과제 폴더 기준
        except (OSError, ValueError):
            return None
        for r in self.refs:
            rp = Path(r).resolve()
            if f == rp or rp in f.parents:
                return r
        return None

    def family(self):
        """메인과 그 메인이 연 작업자 대화는 한 식구다."""
        return self.parent or self.id

    def model_name(self):
        for o in self.visible_options():
            if o["category"] == "model":
                hit = next((x for x in o["options"] if str(x["value"]) == str(o["value"])), None)
                return hit["name"] if hit else str(o["value"] or "")
        return "" if CFG["agents"][self.agent_id].get("external") else (CFG["local_model"].get("model") or "").split("/")[-1]

    # ---- 프로세스
    def new_session(self, cwd, servers):
        for _ in range(3):
            try:
                return self.request("session/new", {"cwd": cwd, "mcpServers": servers}, timeout=180)
            except AcpError as e:
                text = str(e).lower()
                if not self.auth_methods or not (e.code == -32000 or "auth" in text or "login" in text or "로그인" in text):
                    raise
                self.wait_login()
        raise AcpError("로그인하지 못했습니다")

    def wait_login(self):
        """에이전트가 로그인을 요구하면 화면에 로그인 단추를 띄우고, 사람이 고르면 에이전트에게 로그인을 맡긴다."""
        methods = [m for m in self.auth_methods   # API 키·사용량 과금·게이트웨이 로그인은 보이지 않는다
                   if not re.search(r"api[-_ ]?key|api usage|console-login|gateway", f"{m.get('id')} {m.get('name')} {m.get('description', '')}", re.I)]
        if not methods:
            raise AcpError(f"이 에이전트는 API 키 로그인만 지원합니다. {APP} 밖에서 로그인해 두세요")
        self.auth_ev, self.auth_choice = threading.Event(), None
        self.set_status("auth")
        names = {"claude-ai-login": ("Claude 구독 계정으로 로그인", "새 창이 열리고 브라우저에서 로그인합니다"),
                 "claude-login": ("Claude로 로그인", "새 창이 열리고 그 창에서 로그인합니다")}
        self.emit("auth_required", methods=[{"id": m["id"], "name": names.get(m["id"], (m.get("name") or m["id"],))[0],
                                             "description": names.get(m["id"], (0, m.get("description", "")))[1]} for m in methods])
        if not self.auth_ev.wait(900):
            raise AcpError("로그인을 기다리다 시간이 지났습니다")
        if not self.auth_choice:
            raise AcpError("로그인을 취소했습니다")
        self.set_status("starting")
        method = next((m for m in methods if m["id"] == self.auth_choice), {})
        if method.get("type") == "terminal":   # 에이전트 명령을 새 창에서 열어 로그인한다
            self.emit("auth_progress", text="새 창에서 로그인을 진행합니다. 브라우저에서 로그인을 마치면 창이 닫히고 대화가 이어서 켜집니다")
            cmd = agent_command(self.agent_id)
            if not cmd:
                raise AcpError(f"{self.title} 실행 파일을 찾지 못했습니다")
            proc = open_login_window(self.agent_id, cmd + [str(a) for a in method.get("args") or []], cwd=self.project["path"])
            try:
                proc.wait(900)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise AcpError("로그인을 기다리다 시간이 지났습니다") from None
            if login_info(self.agent_id)["signed_in"] is False:
                self.emit("auth_progress", text="로그인이 끝나지 않았습니다. 다시 골라 주십시오")
                return
        else:
            self.emit("auth_progress", text="로그인을 시작했습니다. 브라우저 창이 열리면 로그인을 마치세요")
            self.request("authenticate", {"methodId": self.auth_choice}, timeout=900)
        self.emit("auth_done")

    def choose_login(self, method):
        if self.status != "auth" or not getattr(self, "auth_ev", None):
            raise ValueError("지금은 로그인을 기다리고 있지 않습니다")
        self.auth_choice = method
        self.auth_ev.set()

    def handoff_limit(self):
        """지난 대화를 글로 넘길 때의 최대 글자 수. 에이전트가 알려 온 문맥 크기(토큰)의 1/4을 글자 수로 잡아 3만~20만 자 사이로 둔다.
        문맥 크기를 모르면 3만 자."""
        for e in reversed(self.events):
            u = e.get("update") or {}
            if e.get("kind") == "update" and u.get("sessionUpdate") == "usage_update" and u.get("size"):
                try:
                    return max(30000, min(200000, int(u["size"]) // 4))
                except (TypeError, ValueError):
                    break
        return 30000

    def transcript(self, limit=None, events=None):
        """이전 대화(사람 글과 에이전트 답)만 글로 묶는다. 다시 시도로 버린 시도는 넣지 않는다.
        길면 오래된 글부터 통째로 덜어 낸다. 다른 대화에서 넘어온 글은 보낸 대화 이름을 붙여 사람 글과 구분한다."""
        limit = limit or self.handoff_limit()
        parts, cur = [], []
        def flush():
            if "".join(cur).strip():
                parts.append(f"{self.title}: " + "".join(cur).strip())
            cur.clear()
        for e in visible_events(self.events if events is None else events):
            if e.get("kind") == "user":
                flush()
                src = (e.get("meta") or {}).get("from")
                parts.append((f"{src} 대화가 보낸 글: " if src else "사용자: ") + str(e.get("text", "")))
            elif e.get("kind") == "update" and (e.get("update") or {}).get("sessionUpdate") == "agent_message_chunk":
                c = (e["update"].get("content") or {})
                if c.get("type") == "text":
                    cur.append(c.get("text", ""))
        flush()
        out, size = [], 0
        for part in reversed(parts):
            if size + len(part) + 2 > limit:
                if not out:   # 가장 최근 글 하나가 한도보다 길면 그 글의 뒷부분을 줄 단위로 남긴다
                    cut = part[-limit:]
                    nl = cut.find("\n")
                    out.append("(앞부분 줄임) " + (cut[nl + 1:] if 0 <= nl < 2000 else cut))
                break
            out.append(part)
            size += len(part) + 2
        text = "\n\n".join(reversed(out))
        if text and len(out) < len(parts):
            text = "(이보다 앞의 대화는 길어서 뺐다)\n\n" + text
        return text

    def start(self, resume=False):
        with RULES_LOCK:
            sync_rules()   # 기본 프로그램으로 고친 지침도 이 대화부터 실리게 한다
        cmd = agent_command(self.agent_id)
        if not cmd:
            raise AcpError(f"{self.title} 실행 파일을 찾지 못했습니다 ({CFG['agents'][self.agent_id]['cmd'][0]})")
        if self.agent_id == "local":
            if not CFG["local_model"].get("base_url") or not CFG["local_model"].get("model"):
                raise AcpError("로컬 모델의 서버 주소와 모델 이름을 아직 넣지 않았습니다. 모델 상태 창의 '로컬 모델 설정'에서 넣으세요")
            try:   # 과제 폴더의 opencode.json을 지금 설정에 맞춘다(서버 주소나 모델을 바꿨을 때)
                changed = write_agent_configs(self.project["path"])
                if changed:
                    log(f"{self.project['name']}: 로컬 모델 연결 설정을 맞췄습니다 ({', '.join(changed)})")
            except OSError as e:
                log(f"로컬 모델 연결 설정을 쓰지 못했습니다: {e}")
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.err_file = LOG_DIR / f"{self.agent_id}_{self.id}.stderr.log"
        err = open(self.err_file, "ab")
        flags = 0x08000000 if IS_WIN else 0   # CREATE_NO_WINDOW
        venv, made = project_venv(self.project)
        self.proc = subprocess.Popen(launch_args(cmd), cwd=self.project["path"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=err, env=agent_env(self.agent_id, venv), creationflags=flags)
        threading.Thread(target=self._reader, daemon=True).start()
        client_caps = {"fs": {"readTextFile": True, "writeTextFile": True}, "terminal": False}
        if CFG["agents"][self.agent_id].get("login") == "terminal":
            client_caps["auth"] = {"terminal": True}   # 로그인 명령을 이 앱이 새 창에서 대신 열어 준다
        res = self.request("initialize", {"protocolVersion": 1, "clientCapabilities": client_caps,
                                          "clientInfo": {"name": APP, "version": "1.0"}}, timeout=120)
        caps = (res or {}).get("agentCapabilities", {}) or {}
        self.auth_methods = [m for m in ((res or {}).get("authMethods") or []) if isinstance(m, dict) and m.get("id")]
        self.prompt_caps = caps.get("promptCapabilities") or {}
        mcp_caps = caps.get("mcpCapabilities") or {}
        mcp_http = bool(mcp_caps.get("http"))
        gates = gate_servers()
        servers = gates + [chat_server_entry(self)] + user_mcp_servers(self.agent_id)
        for i, s in enumerate(servers):
            if s.get("type") == "sse" and not mcp_caps.get("sse"):
                servers[i] = s = dict(s, type="http")   # SSE를 받지 않는 에이전트에는 http로 붙여 본다
            if s.get("type") == "http" and not mcp_http:   # http 연결을 지원하지 않는 에이전트(예: Gemini)는 표준 입출력 다리로 붙인다
                servers[i] = stdio_bridge(s)
        cwd = str(Path(self.project["path"]).resolve())
        self.cwd, self.servers, self.gate_count, self.venv = cwd, servers, len(gates), str(venv or "")
        fresh, self.fresh = getattr(self, "fresh", False), False   # 다시 시도: 세션을 불러오지 않고 새로 시작한다
        note = ""
        if resume and self.resume_from and caps.get("loadSession") and not fresh:
            try:
                migrate_session(self.agent_id, self.resume_from)
            except OSError as e:
                log(f"[{self.id}] 세션 기록 옮기기 실패: {e}")
            self.loading = True   # 불러오는 동안 에이전트가 다시 보내는 지난 대화는 화면에 다시 쌓지 않는다
            try:
                res = self.request("session/load", {"sessionId": self.resume_from, "cwd": cwd, "mcpServers": servers}, timeout=180)
                self.session_id = self.resume_from
                self._read_options(res)   # 이어 켜기에 성공하면 사람에게 달라지는 것이 없으므로 알리지 않는다
            except AcpError as e:
                log(f"[{self.id}] 세션 불러오기 실패: {e}")
            finally:
                self.loading = False
        if not self.session_id:
            res = self.new_session(cwd, servers)
            self.session_id = res["sessionId"]
            self._read_options(res)
            if fresh:
                note = self.fresh_note or ("이 질문부터 새로 시작했습니다" + (". 앞의 대화는 글로 넘깁니다" if self.context else ""))
                self.fresh_note = ""
            elif resume:
                self.context = self.transcript(events=self.events[:self.turn_at])
                note = "이전 대화를 이어 받지 못해, 앞의 대화를 다음 질문과 함께 글로 넘깁니다" if self.context else ""
        self.had_session = True
        self._apply_choices(new_chat=not resume)
        if made and self.project.get("kind") != "chats":   # 일반 대화는 폴더를 함께 쓰므로 가상환경을 만들었다고 따로 알리지 않는다
            note = (note + " · " if note else "") + "이 과제의 파이썬 가상환경을 만들었습니다"
        self.emit("ready", gates=len(gates), chat_tool=True, session=self.session_id, note=note, venv=str(venv or ""), retry=fresh,
                  detail="" if mcp_http else "표준 입출력 다리로 연결")
        self.set_status("idle")

    def _send(self, obj):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        with self.wlock:
            if not self.proc or self.proc.poll() is not None:
                raise AcpError("에이전트 프로세스가 종료되었습니다")
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def request(self, method, params, timeout=None):
        with self.wlock:
            self.next_id += 1
            rid = self.next_id
        box = {"ev": threading.Event()}
        self.pending[rid] = box
        try:
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        except AcpError:
            self.pending.pop(rid, None)
            raise
        if not box["ev"].wait(timeout):
            self.pending.pop(rid, None)
            raise AcpError(f"{method} 응답 없음")
        if "error" in box:
            e = box["error"]
            raise AcpError(f"{method} 오류: {e.get('message', e)}", code=e.get("code") if isinstance(e, dict) else None)
        return box.get("result")

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def respond(self, rid, result=None, error=None):
        msg = {"jsonrpc": "2.0", "id": rid}
        if error:
            msg["error"] = error
        else:
            msg["result"] = result
        self._send(msg)

    def _reader(self):
        out = self.proc.stdout
        while True:
            line = out.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8", "replace"))
            except json.JSONDecodeError:
                continue
            try:
                self._dispatch(msg)
            except Exception as e:  # noqa: BLE001
                log(f"[{self.id}] 처리 오류: {e}")
        code = self.proc.poll()
        for box in list(self.pending.values()):
            box["error"] = {"message": "에이전트 프로세스가 종료되었습니다"}
            box["ev"].set()
        if SHUTTING_DOWN.is_set():   # 앱을 끄면서 끈 것: 기록에 남기지 않는다
            return
        if self.status not in ("closed", "starting", "suspended"):   # 시작 중 실패는 시작한 쪽이 알린다
            if self.had_session:
                self.set_status("suspended", f"종료 코드 {code}")
            else:
                self.set_status("exited", f"종료 코드 {code}")

    def _dispatch(self, msg):
        if "method" not in msg:
            box = self.pending.pop(msg.get("id"), None)
            if box is not None:
                if "error" in msg:
                    box["error"] = msg["error"]
                else:
                    box["result"] = msg.get("result")
                box["ev"].set()
            return
        method, params, rid = msg["method"], msg.get("params") or {}, msg.get("id")
        if method == "session/update":
            u = params.get("update", {}) or {}
            if u.get("sessionUpdate") == "usage_update" and isinstance((u.get("_meta") or {}).get("_claude/rateLimit"), dict):
                note_usage(self.agent_id, claude_windows(u["_meta"]["_claude/rateLimit"]))   # 계정 사용량은 모델 상태 창에 보인다
            if u.get("sessionUpdate") == "config_option_update":
                self._read_options({"configOptions": u.get("configOptions")})
            elif u.get("sessionUpdate") == "current_mode_update":
                for o in self.options:
                    if o.get("_via") == "set_mode":
                        o["currentValue"] = u.get("currentModeId")
                self.emit_options()
            if not self.loading:
                if u.get("sessionUpdate") in ("tool_call", "tool_call_update") and u.get("toolCallId"):
                    tid = u["toolCallId"]
                    if u.get("kind"):
                        self.kind_of[tid] = u["kind"]
                    if u.get("status") in ("pending", "in_progress"):
                        self.open_calls.add(tid)
                    elif u.get("status") in ("completed", "failed"):
                        self.open_calls.discard(tid)
                        if u["status"] == "completed" and BG_RE.search(tool_text(u)):   # 도구가 일을 하위 에이전트에 넘기고 끝났다
                            self.bg_count += 1
                    if self.kind_of.get(tid) in ("edit", "delete", "move"):   # 위치는 나중 소식에 따로 오기도 한다(Claude)
                        for loc in u.get("locations") or []:
                            if isinstance(loc, dict) and loc.get("path"):
                                note_touch(self, loc["path"])
                                if self.in_refs(loc["path"]) and (tid, loc["path"]) not in self._ref_warned:
                                    self._ref_warned.add((tid, loc["path"]))
                                    (CHATS.get(self.family()) or self).emit("ref_touch", path=loc["path"], by=self.title)
                self.emit("update", update=u)
                tid = str(u.get("toolCallId", ""))
                if tid and (tid in self.compact_ids or _is_compact(u)):   # 대화 요약(Claude Code의 compact): 차례 밖에서 해도 '일하는 중'으로 돌리지 않는다
                    self.compact_ids.add(tid)
                    out = u.get("rawOutput") if isinstance(u.get("rawOutput"), dict) else {}
                    if out.get("preTokens") and out.get("postTokens"):
                        self.emit("compacted", pre=out["preTokens"], post=out["postTokens"], trigger=out.get("trigger") or "")
                    return
                late = u.get("sessionUpdate") in LATE_KINDS and not str(u.get("toolCallId", "")).startswith("mcp_startup")
                if late:
                    self.last_update = time.time()
                if late and self.status in ("idle", "background"):
                    self._late_work()
                elif late and self.late_timer:
                    self._late_quiet()
        elif method == "session/request_permission":
            self._permission(rid, params)
        elif method == "fs/read_text_file":
            self._fs_read(rid, params)
        elif method == "fs/write_text_file":
            self._fs_write(rid, params)
        elif rid is not None:
            self.respond(rid, error={"code": -32601, "message": f"지원하지 않는 요청: {method}"})

    def _fs_read(self, rid, params):
        try:
            f = Path(params["path"]).resolve() if self.in_refs(params["path"]) else safe_path(self.project, params["path"])
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            start = max(int(params.get("line") or 1) - 1, 0)
            limit = params.get("limit")
            text = "".join(lines[start:start + int(limit)] if limit else lines[start:])
            self.respond(rid, {"content": text})
        except Exception as e:  # noqa: BLE001
            self.respond(rid, error={"code": -32000, "message": str(e)})

    def _fs_write(self, rid, params):
        try:
            f = safe_path(self.project, params["path"])
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(params.get("content", ""), encoding="utf-8")
            self.emit("file", path=str(f.relative_to(Path(self.project["path"]).resolve())))
            note_touch(self, str(f))
            self.respond(rid, None)
        except Exception as e:  # noqa: BLE001
            self.respond(rid, error={"code": -32000, "message": str(e)})

    def _permission(self, rid, params):
        pid = uuid.uuid4().hex[:6]
        tool = params.get("toolCall") or {}
        paths = [l.get("path", "") for l in (tool.get("locations") or [])]
        rule = any(Path(x).name.lower() in RULE_FILES for x in paths if x)
        options = params.get("options") or []
        kind = tool.get("kind") or self.kind_of.get(tool.get("toolCallId"), "")
        hit = next((self.in_refs(x) for x in paths if x and self.in_refs(x)), None)
        if hit and kind in ("edit", "delete", "move"):   # 참고 폴더는 읽기만 한다
            rej = next((o for o in options if o.get("kind") == "reject_once"), None) or next((o for o in options if str(o.get("kind", "")).startswith("reject")), None)
            self.respond(rid, {"outcome": {"outcome": "selected", "optionId": rej["optionId"]} if rej else {"outcome": "cancelled"}})
            self.emit("ref_block", path=next(x for x in paths if x and self.in_refs(x)))
            return
        if rule:   # 규칙 파일은 매번 사람이 본다: '항상 허용'을 보여 주지 않는다
            options = [o for o in options if o.get("kind") != "allow_always"]
        self.permissions[pid] = rid
        self.set_status("waiting")
        self.emit("permission", pid=pid, tool=tool, options=options, rule=rule)

    # ---- 차례가 끝난 뒤에도 이어지는 일(예: Claude Code가 뒤에서 돌린 검증)
    def _late_work(self):
        """에이전트가 차례를 마쳤다고 알린 뒤에도 글이나 도구가 이어지면 '일하는 중'으로 돌려놓는다."""
        if self.status == "background":   # 하위 에이전트의 일 하나가 끝나 에이전트가 이어서 일한다
            self.bg_count = max(0, self.bg_count - 1)
        self.set_status("working", "작업을 이어서 하는 중")
        if self.late_since is None:
            self.late_since, self.late_at = time.time(), len(self.events)
        self.emit("late_start")
        self._late_quiet()

    def _late_quiet(self):
        wait = float(CFG.get("late_quiet_seconds", 15))
        if self.late_timer:
            self.late_timer.cancel()
        self.late_timer = threading.Timer(wait, self._late_done)
        self.late_timer.daemon = True
        self.late_timer.start()

    def _late_done(self):
        self.late_timer = None
        if self.open_calls and time.time() - self.last_update < float(CFG.get("late_open_max", 600)):
            self._late_quiet()   # 끝나지 않은 도구(답을 기다리는 get_reply 등)가 있으면 아직 일하는 중이다
            return
        if self.status == "working" and not self.permissions:
            self.open_calls.clear()
            self.emit("turn_end", stop="late")
            if self.late_since is not None:   # 답 뒤에 이어진 일에서 만든 파일에도 단추를 붙인다
                since, at = self.late_since, self.late_at
                self.late_since = None
                self.emit_files(at, since - 1)
            self.settle()

    def settle(self):
        """차례가 끝났을 때: 하위 에이전트에 맡긴 일이 남아 있으면 '하위 에이전트 작업 중', 없으면 대기."""
        if self.status in ("closed", "suspended", "exited"):
            return
        if self.bg_count > 0:
            self.set_status("background", "하위 에이전트가 작업하고 있습니다. 끝나면 이어서 답합니다")
            if self.bg_timer:
                self.bg_timer.cancel()
            self.bg_timer = threading.Timer(float(CFG.get("background_max", 1800)), self._bg_expire)
            self.bg_timer.daemon = True
            self.bg_timer.start()
        else:
            self.set_status("idle")

    def _bg_expire(self):
        self.bg_timer = None
        if self.status == "background":
            self.bg_count = 0
            self.set_status("idle", f"하위 에이전트 작업이 {int(float(CFG.get('background_max', 1800)) // 60)}분 넘게 끝나지 않아 대기로 바꿨습니다")

    # ---- 모델·추론 수준·모드
    def _read_options(self, res):
        res = res or {}
        if isinstance(res.get("configOptions"), list):
            new = [o for o in res["configOptions"] if isinstance(o, dict) and o.get("id")]
            if not new:
                return
            old = {o["id"]: o for o in self.options if not o.get("_via")}
            for o in new:   # 일부만 알려 주는 에이전트도 있어 id별로 합친다
                old[o["id"]] = o
            self.options = list(old.values())
        elif res.get("models") or res.get("modes"):   # 예전 방식(models·modes)만 주는 에이전트
            opts = []
            m = res.get("models") or {}
            if m.get("availableModels"):
                opts.append({"id": "__model", "name": "Model", "category": "model", "type": "select", "_via": "set_model",
                             "currentValue": m.get("currentModelId"),
                             "options": [{"value": x.get("modelId"), "name": x.get("name") or x.get("modelId")} for x in m["availableModels"]]})
            md = res.get("modes") or {}
            if md.get("availableModes"):
                opts.append({"id": "__mode", "name": "Mode", "category": "mode", "type": "select", "_via": "set_mode",
                             "currentValue": md.get("currentModeId"),
                             "options": [{"value": x.get("id"), "name": x.get("name") or x.get("id")} for x in md["availableModes"]]})
            self.options = opts
        else:
            return
        self.emit_options()

    @staticmethod
    def _category(o):
        cat = o.get("category")
        if cat:
            return cat
        key = str(o.get("id", "")).lower()
        if "model" in key:
            return "model"
        if any(k in key for k in ("effort", "thought", "reason", "think")):
            return "thought_level"
        return "mode" if "mode" in key else ""

    @staticmethod
    def _values(o):
        out = []
        for x in o.get("options") or []:
            if isinstance(x, dict) and isinstance(x.get("options"), list):   # 묶음
                out += [dict(y, group=x.get("name") or x.get("group")) for y in x["options"] if isinstance(y, dict)]
            elif isinstance(x, dict):
                out.append(x)
        return [{"value": x.get("value"), "name": x.get("name") or x.get("value"), "group": x.get("group")} for x in out]

    def visible_options(self):
        internal = not CFG["agents"][self.agent_id].get("external")
        out = []
        for o in self.options:
            cat = self._category(o)
            if o.get("type", "select") != "select" or cat not in ("model", "model_config", "thought_level", "mode"):
                continue
            if internal and cat in ("model", "model_config"):   # 로컬 모델은 서버 설정을 그대로 쓴다
                continue
            out.append({"id": o["id"], "name": o.get("name") or o["id"], "category": cat,
                        "value": self.choices.get(o["id"], o.get("currentValue")), "options": self._values(o)})
        return out

    def emit_options(self, force=False):
        if not self.options:   # 에이전트가 설정을 아직 알려 주지 않았으면 화면의 마지막 설정을 그대로 둔다
            return
        vis = self.visible_options()
        key = json.dumps(vis, ensure_ascii=False, sort_keys=True)
        if force or key != self._opts_key:
            self._opts_key = key
            self.emit("options", options=vis)
            try:
                save_agent_options(self.agent_id, vis)
            except OSError:
                pass

    def _apply(self, o, value):
        via = o.get("_via")
        if via == "set_model":
            self.request("session/set_model", {"sessionId": self.session_id, "modelId": value}, timeout=30)
            o["currentValue"] = value
        elif via == "set_mode":
            self.request("session/set_mode", {"sessionId": self.session_id, "modeId": value}, timeout=30)
            o["currentValue"] = value
        else:
            res = self.request("session/set_config_option", {"sessionId": self.session_id, "configId": o["id"], "value": value}, timeout=30)
            if isinstance((res or {}).get("configOptions"), list):
                self.options = [x for x in res["configOptions"] if isinstance(x, dict) and x.get("id")]
            else:
                o["currentValue"] = value

    def _apply_choices(self, new_chat=False):
        wanted = {}
        if new_chat:   # 새 대화는 이 에이전트에서 마지막으로 고른 모델·추론 수준으로 시작하고, 과제의 역할 설정이 있으면 그것을 먼저 쓴다
            wanted.update(load_choices().get(self.agent_id, {}))
            wanted.update(self.role_choices)
        wanted.update(self.choices)
        if not self.options:   # 세션을 불러올 때 설정을 알려 주지 않는 에이전트: 쓰던 값을 바로 보내 본다
            for cid, val in wanted.items():
                via = {"__model": "set_model", "__mode": "set_mode"}.get(cid)
                try:
                    self._apply({"id": cid, "_via": via}, val)
                except AcpError as e:
                    log(f"[{self.id}] 설정 {cid}={val} 적용 실패: {e}")
        for cid, val in wanted.items():
            o = next((x for x in self.options if x["id"] == cid), None)
            if not o or o.get("currentValue") == val or val not in [v["value"] for v in self._values(o)]:
                continue
            try:
                self._apply(o, val)
            except AcpError as e:
                log(f"[{self.id}] 설정 {cid}={val} 적용 실패: {e}")
        self.choices = {}
        self.emit_options()

    def current_values(self):
        return {o["id"]: o.get("currentValue") for o in self.options if o.get("id") and o.get("currentValue") is not None}

    def set_option(self, config_id, value):
        live = self.session_id and self.proc and self.proc.poll() is None and self.status in ("idle", "working", "waiting", "background")
        o = next((x for x in self.options if x["id"] == config_id), None)
        cat = self._category(o) if o else ""
        if o and value not in [v["value"] for v in self._values(o)]:
            raise ValueError("고를 수 없는 값입니다")
        self.emit("option_set", config=config_id, value=value)
        if cat in ("model", "model_config", "thought_level"):
            save_choice(self.agent_id, config_id, value)
        if live and o:
            self._apply(o, value)
            self.emit_options()
            return
        self.choices[config_id] = value   # 꺼져 있으면 다음에 켤 때 적용
        last = next((e["options"] for e in reversed(self.events) if e.get("kind") == "options"), [])
        vis = [dict(x, value=value) if x["id"] == config_id else x for x in last]
        self._opts_key = None
        self.emit("options", options=vis)

    def answer_permission(self, pid, option_id):
        rid = self.permissions.pop(pid, None)
        if rid is None:
            raise ValueError("이미 답한 요청입니다")
        outcome = {"outcome": "cancelled"} if not option_id else {"outcome": "selected", "optionId": option_id}
        self.respond(rid, {"outcome": outcome})
        self.emit("permission_answer", pid=pid, option=option_id or "cancelled")
        self.set_status("working")

    # ---- 대화
    def attach_blocks(self, files):
        """붙인 파일을 에이전트에게 넘길 내용으로 바꾼다. 그림은 그림으로(지원할 때), 나머지는 파일 위치로 넘긴다."""
        blocks = []
        for rel in files or []:
            f = safe_path(self.project, rel)
            if not f.is_file():
                continue
            mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if mime.startswith("image/") and (getattr(self, "prompt_caps", {}) or {}).get("image") and f.stat().st_size <= 8 * 1024 * 1024:
                blocks.append({"type": "image", "mimeType": mime, "data": base64.b64encode(f.read_bytes()).decode("ascii")})
            blocks.append({"type": "resource_link", "uri": f.resolve().as_uri(), "name": f.name, "mimeType": mime, "size": f.stat().st_size})
        return blocks

    def prompt(self, text, meta=None):
        if self.status in ("working", "waiting"):
            raise ValueError("에이전트가 아직 일하는 중입니다")
        resume = self.status == "suspended"
        booting = self.status in ("starting", "auth") and not self.had_session   # 새 대화가 켜지는 중: 글은 먼저 보이고 켜진 뒤에 보낸다
        if not resume and not booting and (not self.session_id or self.status in ("starting", "exited", "closed")):
            raise ValueError("에이전트가 준비되지 않았습니다")
        if self.late_timer:
            self.late_timer.cancel()
            self.late_timer = None
        self.turn_meta = meta or {}
        msg_id = self.turn_meta.get("msg_id")
        if not self.turn_meta.get("by_agent"):
            self.relay_count = 0
            self.role_count = {}
        self.turn_at = len(self.events)
        self.emit("user", text=text, meta=meta or {})
        start_at = len(self.events)
        t0 = time.time()
        if not booting:
            self.set_status("starting" if resume else "working")

        def turn_text():
            """맡긴 일의 답으로 돌려줄 글: 마지막 도구 사용 뒤에 쓴 글(최종 답). 없으면 이번 차례의 글 전체."""
            whole, tail = [], []
            for e in self.events[start_at:]:
                u = e.get("update") or {}
                if e.get("kind") != "update":
                    continue
                if u.get("sessionUpdate") == "tool_call":
                    tail = []
                elif u.get("sessionUpdate") == "agent_message_chunk":
                    s = (u.get("content") or {}).get("text", "")
                    whole.append(s)
                    tail.append(s)
            return "".join(tail).strip() or "".join(whole).strip()

        def run():
            try:
                if resume:   # 꺼진 대화: 에이전트를 다시 켜고 이전 대화를 이어 간다
                    self.proc, self.session_id, self.pending = None, None, {}
                    self.start(resume=True)
                    self.set_status("working")
                if booting:   # 켜는 중에 받은 첫 글: 켜지기(로그인 포함)를 기다렸다가 보낸다
                    end = time.time() + 900
                    while self.status in ("starting", "auth") and time.time() < end:
                        time.sleep(0.1)
                    if self.status != "idle" or not self.session_id:
                        raise ValueError("에이전트를 켜지 못해 이 글을 보내지 못했습니다. 글 아래의 다시 시도 단추로 다시 보낼 수 있습니다")
                    self.set_status("working")
                body = text
                cur = view_guide_version()
                if cur and not text.lstrip().startswith("/") and stale_view_guide(self.events, cur):   # 예전 화면 안내를 기억하는 에이전트에게 한 번 알린다
                    body = VIEW_GUIDE_NOTE.format(app=APP) + "\n\n" + body
                    self.emit("view_guide_note", version=cur)
                try:
                    dn = defs_note(self) if not text.lstrip().startswith("/") else ""
                    defs_before = defs_text(self)
                except Exception:   # noqa: BLE001  자료 정의를 읽지 못해도 글은 보낸다
                    dn, defs_before = "", None
                if dn:
                    body = dn + "\n\n" + body
                if self.retry_note:
                    body = self.retry_note + "\n\n" + body
                    self.retry_note = ""
                if self.context and not text.lstrip().startswith("/"):   # /compact 같은 명령은 그대로 보내고, 지난 대화는 다음 질문에 붙인다
                    body = ("[이전 대화]\n이 대화에서 앞서 나눈 대화다. 이어서 답한다.\n\n" + self.context + "\n[이전 대화 끝]\n\n" + body)
                    self.context = ""
                files = (meta or {}).get("files") or []
                if files:   # 어떤 에이전트든 알아보도록 글에도 파일 위치를 적는다
                    body += "\n\n[붙인 파일]\n" + "\n".join(f"- {x}" for x in files)
                res = self.request("session/prompt", {"sessionId": self.session_id,
                                                      "prompt": [{"type": "text", "text": body}] + self.attach_blocks(files)})
                stop = (res or {}).get("stopReason", "end_turn")
                self.open_calls.clear()
                try:   # 답 아래 근거 한 줄: 이 차례에 부른 자료 도구와 답(과 이번에 만든 파일)에 쓴 숫자를 대조해 남긴다
                    general = self.project.get("kind") == "chats"
                    others = [] if general else load_lookups(self.project, self.id)   # 같은 과제의 다른 대화가 한 조회
                    fl = []
                    for f in self.own_files(changed_files(self.project, t0), start_at, t0):
                        tx = file_text(Path(self.project["path"]) / f["path"])
                        if tx:
                            fl.append((f["path"], tx))
                    ev = evidence_for(self.events[start_at:], defs=defs_for_chat(self), before=self.events[:start_at],
                                      others=others, files=fl)
                    cache = ev.pop("_cache", []) if ev else []
                    if ev:
                        self.emit("evidence", **ev)
                    if cache and not general:
                        save_lookups(self.project, self.id, self.title, cache)
                except Exception as e:  # noqa: BLE001
                    log(f"근거를 정리하지 못했습니다: {e}")
                try:   # 이번 차례에 자료 정의가 바뀌었으면(에이전트가 요청을 받아 고친 경우 등) 바뀐 줄을 남긴다
                    defs_change(self, defs_before)
                except Exception as e:  # noqa: BLE001
                    log(f"자료 정의의 변경을 확인하지 못했습니다: {e}")
                self.emit("turn_end", stop=stop)
                self.emit_files(start_at, t0)
                self.settle()
                relay_done(self, msg_id, turn_text() or f"(답 없이 끝남: {stop})")   # 쉬는 상태가 된 뒤에 답을 돌려준다
            except Exception as e:  # noqa: BLE001
                self.emit("error", text=str(e) if not resume or self.session_id else f"다시 켜지 못했습니다: {e}")
                if self.status not in ("closed", "exited", "suspended"):
                    self.set_status("idle" if self.proc and self.proc.poll() is None else ("suspended" if self.had_session else "exited"))
                relay_done(self, msg_id, f"{self.title} 대화가 일을 마치지 못했습니다: {e}", ok=False)
        threading.Thread(target=run, daemon=True).start()

    def retry(self, at, text=None, files=None):
        """at번째 사람 글부터 다시 한다. 그 뒤의 대화는 화면에서 접어 두고, 에이전트는 새 세션에서 앞의 대화만 글로 받아 다시 답한다."""
        if self.status in ("working", "waiting", "starting", "auth"):
            raise ValueError("에이전트가 일하는 중입니다. 끝난 뒤에 다시 시도하세요")
        if self.status in ("closed", "exited"):
            raise ValueError("이 대화는 멈췄습니다. 새 대화를 여세요")
        vis = visible_events(self.events)
        users = [i for i, e in enumerate(vis) if e.get("kind") == "user"]
        try:
            at = int(at)
        except (TypeError, ValueError):
            raise ValueError("그런 글이 없습니다") from None
        if not 0 <= at < len(users):
            raise ValueError("그런 글이 없습니다")
        orig = vis[users[at]]
        meta = orig.get("meta") or {}
        if meta.get("from"):
            raise ValueError("다른 대화에서 넘어온 글은 다시 시도할 수 없습니다")
        text = orig.get("text", "") if text is None else str(text)
        if not text.strip():
            raise ValueError("보낼 글이 비어 있습니다")
        files = (meta.get("files") or []) if files is None else list(files)
        last = at == len(users) - 1
        made = []   # 버리는 대화에서 만든 파일(폴더에는 그대로 남는다)
        for e in vis[users[at]:]:
            if e.get("kind") == "artifacts":
                made += [f["path"] for f in e.get("files") or [] if f["path"] not in made]
        note = retry_note(made, text != orig.get("text", ""), last)
        ctx = self.transcript(events=vis[:users[at]])
        self.emit("branch", at=at)
        nmeta = {"files": files} if files else {}
        alive = not (self.status == "suspended" or not self.proc or self.proc.poll() is not None)
        self.retry_note = note
        if last:   # 마지막 질문: 같은 세션에서 다시 한다. 에이전트는 버린 답도 기억하고, 그 답을 돌아보며 고쳐 답한다
            if alive:
                self.emit("ready", gates=self.gate_count, chat_tool=True, session=self.session_id, venv=self.venv, retry=True,
                          note="같은 세션에서 이 질문을 다시 합니다. 에이전트는 버린 답을 기억하고 고쳐 답합니다")
            self.prompt(text, nmeta)   # 꺼진 대화면 지난 세션을 불러와 이어 간다(불러오지 못하면 지난 대화를 글로 넘긴다)
            return
        if not alive:
            self.fresh, self.context = True, ctx
            self.prompt(text, nmeta)
            return
        self.set_status("starting")

        def run():
            try:
                keep = self.current_values()
                res = self.new_session(self.cwd, self.servers)
                self.session_id = res["sessionId"]
                self._read_options(res)
                self.choices = dict(keep, **self.choices)   # 새 세션도 쓰던 모델·추론 수준·모드로 시작한다
                self._apply_choices(new_chat=False)
                self.context = ctx
                self.emit("ready", gates=self.gate_count, chat_tool=True, session=self.session_id, venv=self.venv, retry=True,
                          note="이 질문부터 새로 시작했습니다" + (". 앞의 대화는 글로 넘깁니다" if ctx else ""))
                self.set_status("idle")
                self.prompt(text, nmeta)
            except Exception as e:  # noqa: BLE001
                self.emit("error", text=f"다시 시도하지 못했습니다: {e}")
                if self.status not in ("closed", "exited", "suspended"):
                    self.set_status("idle")
        threading.Thread(target=run, daemon=True).start()

    def reset_session(self, note):
        """앞의 대화를 넘기지 않고 같은 대화에서 새 세션을 연다(검토를 맡길 때마다 앞의 검토를 잊게 한다)."""
        if not any(e.get("kind") == "user" for e in self.events):
            return   # 아직 일을 받은 적이 없으면 이미 새 세션이다
        self.context = ""
        if self.status == "suspended" or not self.proc or self.proc.poll() is not None:
            self.fresh, self.fresh_note = True, note   # 꺼져 있으면 다시 켤 때 새 세션으로 연다
            return
        keep = self.current_values()
        res = self.new_session(self.cwd, self.servers)
        self.session_id = res["sessionId"]
        self._read_options(res)
        self.choices = dict(keep, **self.choices)   # 새 세션도 쓰던 모델·추론 수준·모드로 시작한다
        self._apply_choices(new_chat=False)
        self.emit("ready", gates=self.gate_count, chat_tool=True, session=self.session_id, venv=self.venv, note=note)

    def emit_files(self, start_at, since):
        """차례가 끝날 때 파일 단추를 붙인다. files는 이 차례에 만들거나 고친 파일(오른쪽 목록의 결과물),
        named는 고치지 않았지만 답에 이름이 나온 과제 파일(다시 시도한 답이 앞서 만든 파일을 가리킬 때 등)이다."""
        files = self.own_files(changed_files(self.project, since), start_at, since)
        shown = set()
        for e in reversed(self.events[:start_at]):   # 같은 차례에서 이미 단추를 붙인 파일(답 뒤에 이어진 일)은 다시 붙이지 않는다
            if e.get("kind") == "user":
                break
            if e.get("kind") == "artifacts":
                shown |= {f["path"] for f in (e.get("files") or []) + (e.get("named") or [])}
        files = [f for f in files if f["path"] not in shown]
        have = shown | {f["path"] for f in files}
        named = [f for f in named_files(self.project, self.events[start_at:]) if f["path"] not in have]
        if files or named:
            self.emit("artifacts", files=files, named=named)

    def own_files(self, files, start_at, t0):
        """같은 과제의 다른 대화가 이번 차례 동안 함께 일했으면, 이 대화가 다룬 파일(도구 입력과 답에 이름이 나온 파일)만 남긴다."""
        others = [c for c in CHATS.values() if c is not self and c.project["id"] == self.project["id"]
                  and getattr(c, "last_active", 0) >= t0]
        if not others or not files:
            return files
        bits = []
        for e in self.events[start_at:]:
            u = e.get("update") or {}
            if e.get("kind") != "update":
                continue
            if u.get("sessionUpdate") in ("tool_call", "tool_call_update"):   # 도구의 출력(목록 등)은 보지 않는다
                bits.append(json.dumps([u.get("title"), u.get("rawInput"), u.get("locations")], ensure_ascii=False))
            elif u.get("sessionUpdate") == "agent_message_chunk":
                bits.append((u.get("content") or {}).get("text", ""))
        text = "".join(bits).replace("\\\\", "/").replace("\\", "/")
        return [f for f in files if Path(f["path"]).name in text or f["path"] in text]

    def cancel(self):
        self.bg_count = 0
        if self.status == "background":
            self.set_status("idle")
        for mid, m in list(RELAY.items()):
            if m["from"] != self.id or m["status"] != "pending":
                continue
            d = CHATS.get(m["to"])
            if d and d.status in ("working", "waiting"):   # 이미 받아서 일하는 작업자는 멈춘다
                d.cancel()
            else:   # 켜는 중이거나 로그인을 기다려 아직 넘기지 않은 일은 맡긴 일 자체를 취소한다
                if d and d.status == "background":
                    d.cancel()
                relay_done(d or self, mid, "사람이 멈춰서 맡긴 일을 취소했습니다", ok=False)
        for pid in list(self.permissions):
            try:
                self.answer_permission(pid, None)
            except Exception:  # noqa: BLE001
                pass
        if self.session_id:
            self.notify("session/cancel", {"sessionId": self.session_id})

    def close(self):
        for c in list(CHATS.values()):   # 메인을 닫으면 그 메인이 연 작업자 대화도 닫는다
            if c.parent == self.id and c.status != "closed":
                c.close()
        TOKENS.pop(self.token, None)
        if getattr(self, "auth_ev", None):   # 로그인을 기다리던 중이면 기다림을 끝낸다
            self.auth_choice = None
            self.auth_ev.set()
        self.status = "closed"
        self.emit("status", status="closed", detail="")
        self.stop()

    def stop(self):
        """프로세스만 끈다(이 앱을 끌 때). 기록에 '닫힘'을 남기지 않으므로 다음에 켜면 다시 나타난다."""
        if self.proc and self.proc.poll() is None:
            try:
                if IS_WIN:
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True, creationflags=HIDE)
                else:
                    self.proc.terminate()
            except OSError:
                pass


CHATS = {}
SHUTTING_DOWN = threading.Event()   # 앱을 끄는 중: 에이전트가 꺼지는 것을 대화 기록에 '꺼졌습니다'로 남기지 않는다


def stop_all():
    """앱을 끌 때 모든 에이전트를 끈다. 기록에는 아무것도 남기지 않으므로, 다음에 켜면 대화가 그대로 돌아와 이어서 쓸 수 있다."""
    SHUTTING_DOWN.set()
    for c in list(CHATS.values()):
        c.stop()


def retry_note(made, edited, same):
    """다시 시도할 때 질문 앞에 붙이는 안내. same은 같은 세션(마지막 질문)인지, made는 버린 대화에서 만든 파일."""
    head = "사람이 이 질문을 고쳐서 다시 보냈다." if edited else "사람이 이 질문을 다시 보냈다."
    head += (" 바로 앞의 답은 사람이 버렸다. 그 답을 돌아보고 더 나은 방향으로 다시 작업한다." if same
             else " 이 질문 뒤에 이어진 대화는 사람이 버렸다. 이 질문부터 다시 작업한다.")
    if made:
        head += ("\n버린 답에서 만든 파일이 과제 폴더에 그대로 있다. 이 파일을 그대로 답으로 내지 말고, 필요하면 참고만 한다."
                 " 새로 만드는 파일은 이 파일을 덮어쓰지 말고 새 이름으로 만든다.\n" + "\n".join(f"- {p}" for p in made[:20]))
    return "[다시 시도]\n" + head + "\n[다시 시도 끝]"


def visible_events(events):
    """다시 시도(branch)로 버린 앞의 시도를 빼고, 지금 이어지는 대화만 남긴다. 화면(index.html)의 규칙과 같다."""
    vis = []
    for e in events:
        if e.get("kind") == "branch":
            n, pos = -1, len(vis)
            for i, x in enumerate(vis):
                if x.get("kind") == "user":
                    n += 1
                    if n == e.get("at"):
                        pos = i
                        break
            vis = vis[:pos]
            continue
        vis.append(e)
    return vis


def read_log(f):
    try:
        lines = Path(f).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    evs = []
    for l in lines:   # 끄는 순간 반쯤 써진 줄이 있어도 나머지는 살린다
        try:
            evs.append(json.loads(l)) if l.strip() else None
        except json.JSONDecodeError:
            pass
    return evs


def chat_from_log(p, f, evs):
    """대화 기록 파일로 꺼진 대화를 만든다. 되살릴 수 없으면 None."""
    ready = [e for e in evs if e.get("kind") == "ready"]
    if not evs or not ready:
        return None
    opened = next((e for e in evs if e.get("kind") == "opened"), {})
    agent = (opened.get("agent") or f.stem.split("_")[1])
    if agent not in CFG["agents"] or (p["grade"] == "비공개" and CFG["agents"][agent].get("external")):
        return None
    c = Chat(p, agent, chat_id=evs[0].get("chat") or f.stem.rsplit("_", 1)[-1], log_file=f,
             title=opened.get("title"), events=evs, role=opened.get("role") or "main", parent=opened.get("parent"))
    c.resume_from = next((e.get("session") for e in reversed(ready) if e.get("session")), None)
    c.had_session, c.status = True, "suspended"
    c.team, c.refs, c.custom_title = opened.get("team"), list(opened.get("refs") or []), bool(opened.get("custom"))
    ren = next((e for e in reversed(evs) if e.get("kind") == "renamed"), None)
    if ren:
        c.title, c.custom_title = ren.get("title") or c.title, True
    last = next((e for e in reversed(evs) if e.get("kind") == "options"), None)
    if last:   # 이 대화가 쓰던 모델·추론 수준·모드는 다시 켤 때 그대로 적용한다
        c.choices = {o["id"]: o.get("value") for o in last.get("options", []) if o.get("id")}
    return c


def restore_chats():
    """이 앱을 다시 켜면, 닫지 않은 대화를 기록에서 되살린다(꺼진 상태로 두고, 글을 보내면 이어서 켠다)."""
    found = []
    for p in load_projects():
        d = Path(p["path"]) / STATE / "chats"
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.jsonl")):
            evs = read_log(f)
            statuses = [e.get("status") for e in evs if e.get("kind") == "status"]
            if statuses and statuses[-1] == "closed":
                continue
            c = chat_from_log(p, f, evs)
            if c:
                found.append((evs[0].get("t", 0), c))
    for _, c in sorted(found, key=lambda x: x[0]):   # 처음 연 순서대로
        CHATS[c.id] = c
    if found:
        log(f"닫지 않은 대화 {len(found)}개를 되살렸습니다(글을 보내면 이어서 켭니다)")


def strip_head(text):
    return re.sub(r"^\[[^\]]*\]\n(요청: [^\n]*\n)?\n?", "", str(text or ""))


_DIGESTS = {}   # 대화 기록 파일 → (바뀐 시각, 크기, 요약). 같은 파일을 목록과 검색에서 거듭 읽지 않게 둔다
_DIGEST_LOCK = threading.Lock()


def chat_digest(f):
    """대화 기록 파일 하나의 요약: 누가 어떤 이름으로 열었는지, 첫 질문, 질문 수, 마지막 시각, 검색에 쓸 글(질문과 답).
    파일이 바뀌지 않았으면 전에 읽은 요약을 그대로 쓴다. 대화를 시작하지 않은 기록이면 None."""
    try:
        st = f.stat()
    except OSError:
        return None
    with _DIGEST_LOCK:
        hit = _DIGESTS.get(str(f))
    if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return hit[2]
    evs = read_log(f)
    users = [e for e in evs if e.get("kind") == "user"]
    d = None
    if users and any(e.get("kind") == "ready" for e in evs):
        opened = next((e for e in evs if e.get("kind") == "opened"), {})
        agent = opened.get("agent") or (f.stem.split("_")[1] if f.stem.count("_") >= 2 else "")
        first = strip_head(users[0].get("text", "")).strip().splitlines()
        ren = next((e for e in reversed(evs) if e.get("kind") == "renamed"), None)
        texts, buf, size = [], [], 0
        for e in visible_events(evs):   # 지금 이어지는 대화의 질문과 답(다시 시도로 버린 답은 뺀다)
            k = e.get("kind")
            if k == "user" or k == "turn_end":
                if buf:
                    texts.append(("a", "".join(buf)))
                    buf = []
                if k == "user":
                    texts.append(("u", strip_head(e.get("text", ""))))
            elif k == "update":
                u = e.get("update") or {}
                if u.get("sessionUpdate") == "agent_message_chunk":
                    buf.append((u.get("content") or {}).get("text", ""))
        if buf:
            texts.append(("a", "".join(buf)))
        keep = []
        for w, t in texts:   # 아주 긴 대화도 검색용 글은 2백만 자까지만 둔다
            if size > 2_000_000:
                break
            keep.append((w, t))
            size += len(t)
        d = {"id": f.stem.rsplit("_", 1)[-1], "file": f.name, "agent": agent,
             "title": (ren or {}).get("title") or opened.get("title") or agent,
             "custom_title": (ren or {}).get("title") or (opened.get("title") if opened.get("custom") else ""),
             "first": (first[0] if first else "")[:80], "turns": len(users), "t": evs[-1].get("t", st.st_mtime),
             "role": opened.get("role") or "main", "parent": opened.get("parent") or "", "texts": keep}
    with _DIGEST_LOCK:
        _DIGESTS[str(f)] = (st.st_mtime, st.st_size, d)
    return d


def chat_row(p, d, open_ids):
    """화면 목록에 보낼 대화 한 줄(검색용 글은 빼고)."""
    return {"file": d["file"], "id": d["id"], "agent": d["agent"], "title": d["title"], "custom_title": d["custom_title"],
            "last": time.strftime("%m-%d %H:%M", time.localtime(d["t"])), "first": d["first"], "turns": d["turns"], "t": d["t"],
            "role": d["role"], "parent": d["parent"], "project": p["id"], "project_name": p["name"], "live": d["id"] in open_ids,
            "blocked": p["grade"] == "비공개" and bool(CFG["agents"].get(d["agent"], {}).get("external"))}


def past_chats(p):
    """닫았거나 화면에 없는 지난 대화 목록(최근 것부터)."""
    d = Path(p["path"]) / STATE / "chats"
    if not d.is_dir():
        return []
    open_ids = {c.id for c in CHATS.values() if c.status != "closed"}
    out = []
    for f in sorted(d.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True):
        if f.stem.rsplit("_", 1)[-1] in open_ids:
            continue
        dg = chat_digest(f)
        if dg:
            out.append(chat_row(p, dg, open_ids))
        if len(out) >= 40:
            break
    return out


def recent_chats(limit=60):
    """일반 대화(새로 만들기에서 연 대화)를 최근 것부터(왼쪽 '최근 대화'). 과제의 대화와 작업자 대화는 빼고, 열려 있는 대화도 넣는다."""
    open_ids = {c.id for c in CHATS.values() if c.status != "closed"}
    out = []
    for p in load_projects():
        if p.get("kind") != "chats":
            continue
        d = Path(p["path"]) / STATE / "chats"
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
            dg = chat_digest(f)
            if dg and dg["role"] not in ("worker", "review"):
                out.append(chat_row(p, dg, open_ids))
    out.sort(key=lambda x: x["t"], reverse=True)
    return out[:limit]


def search_chats(q, limit=50):
    """모든 과제의 대화에서 낱말을 찾는다. 낱말이 여럿이면 한 대화 안에 모두 있어야 한다.
    제목에 있는 것을 먼저, 그다음 최근 것부터 보이고, 찾은 곳의 앞뒤 글을 한 줄로 붙인다."""
    words = [w.lower() for w in str(q or "").split() if w.strip()][:8]
    if not words:
        return []
    open_ids = {c.id for c in CHATS.values() if c.status != "closed"}
    hits = []
    for p in load_projects():
        d = Path(p["path"]) / STATE / "chats"
        if not d.is_dir():
            continue
        for f in d.glob("*.jsonl"):
            dg = chat_digest(f)
            if not dg:
                continue
            name = dg["custom_title"] or dg["first"]
            low = [(w, t, t.lower()) for w, t in dg["texts"]]
            if not all(word in name.lower() or any(word in tl for _, _, tl in low) for word in words):
                continue
            snip, who = "", ""
            for w, t, tl in low:
                i = tl.find(words[0])
                if i >= 0:
                    a = max(0, i - 40)
                    part = re.sub(r"\*\*|`|^#+ |\n#+ |\n\s*[-*] |\|", " ", t[a:i + len(words[0]) + 80])   # 마크다운 표시는 빼고 글만
                    snip = ("…" if a else "") + re.sub(r"\s+", " ", part).strip() + "…"
                    who = w
                    break
            hits.append({**chat_row(p, dg, open_ids), "snippet": snip, "who": who,
                         "in_title": all(word in name.lower() for word in words)})
    hits.sort(key=lambda x: (not x["in_title"], -x["t"]))
    return hits[:limit]


def save_upload(project_id, name, data):
    """화면에서 붙인 파일을 과제 폴더의 '첨부'(영어 과제는 attachments)에 날짜를 붙여 저장한다."""
    p = project_by_id(project_id)
    if not p:
        raise ValueError("과제를 찾지 못했습니다")
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(str(name)).name).strip() or "붙인파일"
    raw = base64.b64decode(data.split(",", 1)[-1])
    if len(raw) > 30 * 1024 * 1024:
        raise ValueError("파일이 너무 큽니다(30MB까지)")
    d = Path(p["path"]) / NAMES["attachments"]
    d.mkdir(exist_ok=True)
    stem, suf = Path(name).stem, Path(name).suffix
    f = d / f"{time.strftime('%Y%m%d')}_{stem}{suf}"
    n = 2
    while f.exists():
        f = d / f"{time.strftime('%Y%m%d')}_{stem}_{n}{suf}"
        n += 1
    f.write_bytes(raw)
    return {"path": f.relative_to(Path(p["path"])).as_posix(), "name": f.name, "size": len(raw)}


# ------------------------------------------------------------------------------------------ 근거 한 줄
# 한 차례(사람의 글 하나와 그 답)가 끝나면, 그 사이에 부른 자료 도구(게이트와 내 도구의 MCP 서버)의 결과를 모아
# 출처·조회 시각·버전·조건·유의사항을 정리하고, 답에 쓴 숫자가 조회 결과에 있는지 대조한다. 결과는 "evidence" 사건으로 남긴다.
NUM_UNITS = {"조": 1e12, "억": 1e8, "천만": 1e7, "백만": 1e6, "만": 1e4, "천": 1e3}
# 숫자. 바로 앞의 「-」「−」「+」는 그 앞이 글자·숫자가 아닐 때만 부호로 본다(「-14.7%」는 음수, 「15-64」「g3-0.5」「DT-1」의 뒤 숫자는 숫자로 보지 않는다)
NUM_RX = re.compile(r"(?<![A-Za-z0-9_.,/:=?&#])(?<![A-Za-z0-9_.,)\]%][-−–+])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![A-Za-z0-9_])(?![-:/]\d)"
                    r"(?:\s*(조|억|천만|백만|만|천))?(?:\s*(%p|%))?")
NUM_STRIP = [re.compile(p, re.M | re.S) for p in (
    r"```.*?```", r"`[^`\n]*`",                                   # 코드
    r"<\s*(?:표|그림)\s*\d+\s*>", r"\[\s*(?:표|그림)\s*\d+\s*\]",   # 표·그림 번호
    r"^\s*\d+[.)]\s", r"주\s*\d+\)", r"\[m\d+\]",                  # 목록 번호, 주 번호, 기억 번호
    r"\d{4}[-./]\d{1,2}[-./]\d{1,2}", r"\d{1,2}:\d{2}(?::\d{2})?",  # 날짜, 시각
    r"https?://\S+")]
GATE_SKIP_KEYS = {"판", "시점", "적용된_조건", "질의", "딱지", "받은_인자", "인자", "_n", "법령"}
ID_KEY_RX = re.compile(r"(?i)(?:^|_)(?:id|ids|cd|code|codes|seq|no|key|de|date|prd_de)$|^c\d+$")   # 코드·번호·시점이 든 열쇠(게이트가 아닌 JSON)
META_TOOL_RX = re.compile(r"(?i)search|list|info|meta|valid|code|catalog|recipe|release|schema|describe|help|find")   # 표 구조·목록·설명을 주는 도구
TABLE_KEY_RX = re.compile(r"(?i)^(?:tbl_?id|table_?id|stat_?id)$")   # 조회 인자 가운데 통계표 번호(KOSIS의 tblId 등)
APPROX_RX = re.compile(r"(?:약|대략|거의|가량|정도|어림)\s*$")
AGE_LABEL_RX = re.compile(r"\s*(?:세|살)\s*(?:이상|이하|미만|초과)")
RANGE_TO_AGE_RX = re.compile(r"\s*[~∼〜–-]\s*\d+\s*(?:세|살)")      # 「15~64세」의 15
RANGE_FROM_RX = re.compile(r"\d\s*[~∼〜–-]\s*$")                       # 「15~64세」의 64(앞쪽)
AGE_UNIT_RX = re.compile(r"\s*(?:세|살)")
PER_BASE_RX = re.compile(r"\s*(?:명|인|가구|세대)?\s*당")             # 「100명당」 같은 비율의 기준
THRESHOLD_RX = re.compile(r"\s*(?:명|세|개|건|가구|원)?\s*(?:(?:을|를|이|가)?\s*(?:넘|웃돌|밑돌|상회|하회)|이상|이하|미만|초과|이내|안팎|내외|남짓"
                          r"|아래|밑으로|밑에|밑을|위로|위에|위를)")   # 「40%를 넘는다」「5,000만 명 아래로」 같은 기준선
ID_BEFORE_RX = re.compile(r"(?i)(?:기관|코드|번호|분류|항목|org\s*id|tbl\s*id|itm\s*id|obj\s*l\d|\bid)\s*[:=]?\s*[\"'(]?\s*$")   # 「기관 101」「orgId 101」
YEAR_RX = re.compile(r"(?<![\d,.])((?:19|20)\d{2})(?![\d,]|\.\d|\s*년대)")
DECADE_RX = re.compile(r"(?<![\d,.])((?:19|20)\d)0\s*년대")   # 「2060년대」: 시점을 2060~2069년으로 본다(「206x」)
YEAR_CELL_RX = re.compile(r"^\s*((?:19|20)\d{2})\s*(?:년)?(?:\s*[./\-]?\s*\d{1,2}\s*(?:월|분기|/\s*4|반기)?)?\s*$")
PERIOD_KEY_RX = re.compile(r"(?i)^\s*(?:시점|연도|년도|기간|기준\s*연도|기준\s*시점|year|period|time|prd_?de|yr)\s*$")
COND_KEY_RX = re.compile(r"(?i)^(?:조건|condition|conditions|filter|filters)$")
NUMERIC_STR_RX = re.compile(r"^\s*[-−+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:%p|%)?\s*$")
GENERIC_KEYS = {"값", "표", "value", "values", "data", "rows", "items", "결과", "result", "results", "셀", "수치", "n"}
UNIT_PAREN_RX = re.compile(r"[(（]\s*(?:명|%|세|원|천\s*원|백만\s*원|억\s*원|조\s*원|가구|개|건|천\s*명|만\s*명)\s*[)）]")
PARTICLE_RX = re.compile(r"(?:에서는|에서|에는|에도|으로|부터|까지|보다|이며|이고|입니다|이다|은|는|이|가|을|를|의|에|로|와|과|도|만)$")
PRIOR_MAX = 60          # 앞선 조회(같은 대화의 앞 차례, 같은 과제의 다른 대화)에서 대조에 쓰는 호출 수
LOOKUPS_NAME = "lookups.jsonl"   # 과제 폴더의 내부 기록 폴더에 남기는 조회 결과(값과 행 이름, 시점). 다른 대화의 답과 파일을 대조할 때 쓴다
FILE_EXTS = {".html", ".htm", ".md", ".markdown", ".txt", ".csv", ".tsv", ".json"}
FILE_MAX = 3 * 1024 * 1024


def _neg(t, start):
    """숫자 바로 앞에 부호(-, −)가 있으면 음수다(NUM_RX가 그 앞이 글자·숫자가 아닌 경우만 받는다)."""
    return start > 0 and t[start - 1] in "-−"


def _num_value(m, t=""):
    """정규식 맞춤에서 (값, 자릿수 단위, 퍼센트인가)를 낸다."""
    whole, dec, unit, pct = m.group(1), m.group(2) or "", m.group(3) or "", m.group(4) or ""
    v = float(whole.replace(",", "") + ("." + dec if dec else ""))
    mult = NUM_UNITS.get(unit, 1.0)
    return (-v if t and _neg(t, m.start()) else v) * mult, (10 ** -len(dec)) * mult, bool(pct)


def _plain_num(t, m):
    """결과 글의 숫자: 단위(만·억)는 곱하지 않고 적힌 값 그대로, 부호는 붙인다."""
    v = float(m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else ""))
    return -v if _neg(t, m.start()) else v


def _year(s):
    m = YEAR_RX.search(str(s or ""))
    return m.group(1) if m else ""


def _tokens(s):
    """항목 이름을 비교하려고 글을 낱말로 나눈다. 나이 구간(15~64세)을 맞춰 적고, 단위 괄호와 조사를 뗀다."""
    s = UNIT_PAREN_RX.sub(" ", str(s or ""))
    s = re.sub(r"(\d+)\s*[~∼〜–-]\s*(\d+)", r"\1-\2", s)
    out = set()
    for t in re.findall(r"\d+-\d+세|\d+세|[가-힣A-Za-z][가-힣A-Za-z0-9]*", s):
        if re.match(r"[가-힣]", t):
            t2 = PARTICLE_RX.sub("", t)
            t = t2 if len(t2) >= 2 else t
        else:
            t = t.lower()
        if len(t) >= 2 or re.search(r"\d", t):
            out.add(t)
    return out


# ---- 조회 결과를 칸(값, 행 이름, 표의 조건, 시점)으로 나눈다
def _text_cells(clean, per0=""):
    """글 결과(마크다운)의 숫자를 칸으로: 표는 행의 이름과 열 머리, 「시점」 열을 함께 적고, 그 밖의 줄은 줄 자체를 이름으로 쓴다.
    머리말과 「- **분류1**: 중위 추계」 같은 줄은 그 아래 표 전체의 조건으로 둔다."""
    t = clean
    for rx in NUM_STRIP[:2]:
        t = rx.sub(" ", t)
    cells, sec, lines, i = [], [], t.splitlines(), 0
    loose = []   # 표 밖의 줄에서 읽은 칸: 표가 있는 결과에서는 버린다(KOSIS가 결과 끝에 붙이는 「답변 형식」 안내문의 숫자·낱말이 대조에 섞이지 않게)
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("|"):
            j = i
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            cells += _table_cells([x.strip() for x in lines[i:j]], " ".join(sec), per0)
            i = j
            continue
        if s.startswith("#"):
            sec = [_md_plain(s.lstrip("#").strip())]
        elif re.match(r"^[-*]\s+\*\*[^*]+\*\*\s*[:：]", s):
            sec.append(_md_plain(s[1:].strip()))
        elif s:
            loose += _line_cells(s, " ".join(sec), per0)
        i += 1
    return cells or loose


def _line_cells(s, sec, per0):
    u = s
    for rx in NUM_STRIP[2:]:
        u = rx.sub(" ", u)
    label = re.sub(r"\s+", " ", _md_plain(NUM_RX.sub(" ", u))).strip()[:80]
    out = []
    for m in NUM_RX.finditer(u):
        years = YEAR_RX.findall(u[:m.start()])
        out.append((_plain_num(u, m), label, sec, years[-1] if years else per0))
    return out


def _table_cells(block, sec, per0):
    rows = [[_md_plain(c) for c in _cells(x)] for x in block]
    if not rows:
        return []
    head, body = rows[0], [r for r in rows[1:] if not _is_sep(r)]
    pcol = next((j for j, h in enumerate(head) if PERIOD_KEY_RX.match(h)), None)
    out = []
    for r in body:
        per = _year(r[pcol]) if pcol is not None and pcol < len(r) else ""
        if not per:
            per = next((_year(c) for j, c in enumerate(r) if YEAR_CELL_RX.match(c)), "")
        labs = {j for j, c in enumerate(r) if j != pcol and c and not NUMERIC_STR_RX.match(c) and not YEAR_CELL_RX.match(c)}
        lab = [r[j] for j in sorted(labs)]
        for j, c in enumerate(r):
            if j == pcol or j in labs or YEAR_CELL_RX.match(c):
                continue
            h = head[j] if j < len(head) else ""
            p = (_year(h) if YEAR_CELL_RX.match(h) else "") or per or per0
            rl = " · ".join(lab + ([h] if h and h.lower() not in GENERIC_KEYS and not YEAR_CELL_RX.match(h) else []))
            out += [(_plain_num(c, m), rl, sec, p) for m in NUM_RX.finditer(c)]
    return out


def _json_cells(obj, row=(), sec="", per="", skip=GATE_SKIP_KEYS, key_rx=None, depth=0):
    """JSON 결과의 숫자를 칸으로: 같은 묶음의 글 값(「가구원 수: 1인」)을 행 이름으로, 연도·시점 열쇠를 시점으로, 「조건」을 표의 조건으로 둔다."""
    if depth > 10 or obj is None or isinstance(obj, bool):
        return []
    lab = " · ".join(row[-4:])
    if isinstance(obj, (int, float)):
        return [(float(obj), lab, sec, per)]
    if isinstance(obj, str):
        return [(_plain_num(obj, m), lab, sec, per) for m in NUM_RX.finditer(obj)]
    if isinstance(obj, list):
        return [c for x in obj for c in _json_cells(x, row, sec, per, skip, key_rx, depth + 1)]
    if not isinstance(obj, dict):
        return []
    items = [(str(k), v) for k, v in obj.items() if str(k) not in skip and not (key_rx and key_rx.search(str(k)))]
    p, s2 = per, sec
    for k, v in ((str(k), v) for k, v in obj.items()):   # 시점은 대조에서 빼는 열쇠(「시점」「prd_de」)에서도 읽는다
        if PERIOD_KEY_RX.match(k) and isinstance(v, (str, int)) and _year(v):
            p = _year(v)
        elif COND_KEY_RX.match(k) and isinstance(v, str):
            s2 = (s2 + " " + v).strip()
    names = [v.strip() for k, v in items if isinstance(v, str) and not NUMERIC_STR_RX.match(v) and len(v) <= 40
             and not PERIOD_KEY_RX.match(k) and not COND_KEY_RX.match(k)]
    out = []
    for k, v in items:
        if PERIOD_KEY_RX.match(k) or COND_KEY_RX.match(k) or (isinstance(v, str) and not NUMERIC_STR_RX.match(v) and len(v) <= 40):
            continue
        kp = _year(k) if YEAR_CELL_RX.match(k) else p
        kl = list(row) + names + ([] if k.lower() in GENERIC_KEYS or YEAR_CELL_RX.match(k) else [k])
        out += _json_cells(v, tuple(kl), s2, kp, skip, key_rx, depth + 1)
    return out


def _nums_in(obj, skip=GATE_SKIP_KEYS, key_rx=None):
    """JSON 값 안의 숫자(조회 조건에 쓴 숫자를 빼는 데 쓴다)."""
    return [c[0] for c in _json_cells(obj, skip=skip, key_rx=key_rx)]


def _args_period(ri):
    """조회 인자에 한 해만 적혀 있으면(year=2020, startPrdDe=endPrdDe=2025) 그 해를 결과 전체의 시점으로 쓴다."""
    if not isinstance(ri, dict):
        return ""
    years = {_year(v) for k, v in ri.items() if re.search(r"(?i)year|연도|prd_?de|기준", str(k)) and isinstance(v, (str, int)) and _year(v)}
    return years.pop() if len(years) == 1 else ""


# ---- 답(과 파일)의 숫자: 대조할 숫자와 그 숫자의 시점·항목 이름
def _heading_year(t, ls):
    """숫자 위의 가장 가까운 머리말(# 또는 굵은 글씨만 있는 줄)에 연도가 하나만 있으면 그 해를 낸다."""
    lines = t[:ls].splitlines()
    for ln in reversed(lines[-40:]):
        s = ln.strip()
        if re.match(r"^(?:#{1,6}\s+\S|\*\*[^*]+\*\*\s*[:：]?$)", s):
            ys = set(YEAR_RX.findall(s))
            return (ys.pop() if len(ys) == 1 else ""), _md_plain(s.lstrip("#").strip())
    return "", ""


def _num_context(t, m):
    """숫자가 가리키는 시점과 항목 이름을 답에서 찾는다. 답의 표면 행 이름·열 머리를, 글이면 같은 문장의 앞부분을 본다."""
    ls = t.rfind("\n", 0, m.start()) + 1
    le = t.find("\n", m.end())
    le = len(t) if le < 0 else le
    line = t[ls:le]
    if line.lstrip().startswith("|"):
        top = ls
        while top > 0:
            p = t.rfind("\n", 0, top - 1) + 1
            if not t[p:top].lstrip().startswith("|"):
                break
            top = p
        hend = t.find("\n", top)
        head = [_md_plain(c) for c in _cells(t[top:hend if hend >= 0 else len(t)])]
        row = [_md_plain(c) for c in _cells(line)]
        col = line[:m.start() - ls].count("|") - (1 if line.lstrip().startswith("|") else 0)
        h = head[col] if 0 <= col < len(head) else ""
        # 열 머리의 연도를 먼저 본다. 행에 연도 칸이 있어도(「정점 연도 2040년」) 그 열의 값은 열 머리의 해를 가리킨다
        per = (_year(h) if YEAR_CELL_RX.match(h) else "") or next((_year(c) for c in row if YEAR_CELL_RX.match(c)), "")
        hy, htext = _heading_year(t, top)
        names = " ".join([c for c in row if c and not NUMERIC_STR_RX.match(c) and not YEAR_CELL_RX.match(c)] + [h])
        return per or hy, names, names + " " + htext
    pre = t[ls:m.start()]
    seg = re.split(r"(?<=[.?!。])\s+", pre)[-1]
    years = YEAR_RX.findall(seg)
    per = years[-1] if years else ""
    if not per and DECADE_RX.findall(seg):
        per = DECADE_RX.findall(seg)[-1] + "x"
    if not per:
        a = re.match(r"\s*(?:명|%p|%|세|배|원|가구)?\s*[(（]\s*((?:19|20)\d{2})\s*년?\s*[)）]", t[m.end():m.end() + 16])
        per = a.group(1) if a else ""
    if not per:   # 문장에 연도가 없으면 같은 줄(목록의 한 항목, 문단)의 앞 문장에 나온 마지막 연도를 이어 받는다
        line_years = YEAR_RX.findall(pre)
        per = line_years[-1] if line_years else ""
    hy, htext = _heading_year(t, ls)
    return per or hy, seg, seg + " " + htext


def answer_numbers(text, skip_values=()):
    """답에서 대조할 숫자를 고른다. 연도·날짜·번호·조건에 쓴 숫자·작은 정수·기준선은 결과가 아니므로 뺀다.
    숫자마다 시점(period)과 항목 이름을 찾을 글(ctx: 같은 문장, wide: 머리말까지)을 함께 낸다."""
    blank = lambda x: re.sub(r"[^\n]", " ", x.group(0))   # 지운 자리를 빈칸으로 채워 줄과 위치를 지킨다
    t = str(text or "")
    for rx in NUM_STRIP:
        t = rx.sub(blank, t)
    # 같은 숫자가 여러 번 나올 때 화면은 대조한 자리만 표시한다(occ). 화면이 보는 순서(코드와 링크 글은 건너뜀)로 자리를 센다
    light = re.sub(r"```.*?```|`[^`\n]*`|\[[^\]\n]*\]\([^)\n]*\)", blank, str(text or ""), flags=re.S)
    places = {}
    for m in NUM_RX.finditer(light):
        places.setdefault(("-" if _neg(light, m.start()) else "") + re.sub(r"\s+", "", m.group(0)), []).append(m.start())
    out, first = [], {}
    orig = str(text or "")   # 주 표시는 위에서 지웠으므로 원래 글에서 찾는다(지운 자리는 빈칸이라 위치가 같다)
    calc = _calc_notes(orig)
    for m in NUM_RX.finditer(t):
        whole, dec, unit, pct = m.group(1), m.group(2), m.group(3), m.group(4)
        n = float(whole.replace(",", ""))
        plain = not dec and not unit and not pct
        if plain and "," not in whole and 1900 <= n <= 2100:   # 연도
            continue
        if plain and DATE8_RX.fullmatch(whole):   # 「20261212」 같은 날짜
            continue
        if RANGE_APPROX_RX.match(t, m.end()) or (RANGE_HEAD_RX.search(t[max(0, m.start() - 12):m.start()]) and RANGE_TAIL_RX.match(t, m.end())):
            continue   # 「13~15 사이」처럼 어림으로 말한 범위
        if calc and _is_calc(orig, m, calc):
            continue   # 「−51.9%(주1)」처럼 주에 직접 계산했다고 밝힌 값(주가 붙은 열의 값 포함)
        if plain and n < 10:   # 가지 수, 사람 수 같은 작은 정수
            continue
        after = t[m.end():m.end() + 1]
        if plain and after in ("년", "월", "일", "시", "분", "차", "위", "번", "회", "장", "절"):
            continue
        if plain and n in skip_values:   # 조회 조건에 쓴 숫자(나이, 연도, 가구원 수, 기관 번호 등)
            continue
        if plain and ID_BEFORE_RX.search(t[max(0, m.start() - 14):m.start()]):   # 「기관 101」 같은 번호
            continue
        if plain and AGE_LABEL_RX.match(t, m.end()):   # 「65세 이상」 같은 나이 구간
            continue
        if plain and (RANGE_TO_AGE_RX.match(t, m.end()) or (RANGE_FROM_RX.search(t[max(0, m.start() - 8):m.start()]) and AGE_UNIT_RX.match(t, m.end()))):
            continue   # 「0~14세」「15~64세」 같은 나이 구간
        if PER_BASE_RX.match(t, m.end()) or THRESHOLD_RX.match(t, m.end()):
            continue   # 「100명당」의 기준 수, 「40%를 넘는다」「5,000만 명 아래로」의 기준선은 자료의 값이 아니다
        if plain and (re.search(r"(?:[×✕÷]|\s\*)\s*$", t[max(0, m.start() - 3):m.start()]) or re.match(r"\s*(?:[×✕÷]|\*\s)", t[m.end():m.end() + 3])):
            continue   # 「× 100으로 계산」 같은 계산식의 수
        key = ("-" if _neg(t, m.start()) else "") + re.sub(r"\s+", "", m.group(0))
        at = places.get(key, [])
        place = at.index(m.start()) if m.start() in at else None
        if key in first:
            if place is not None:
                out[first[key]]["occ"].append(place)
            continue
        first[key] = len(out)
        v, step, is_pct = _num_value(m, t)
        # 단위도 소수점도 없는 정수는 결과의 값과 그대로 같아야 한다. 「약 99명」처럼 어림을 밝힌 것만 반올림으로 본다
        exact = plain and not APPROX_RX.search(t[max(0, m.start() - 6):m.start()]) and t[m.end():m.end() + 1] != "여"
        per, ctx, wide = _num_context(t, m)
        cw = COUNTER_RX.match(t, m.end())
        out.append({"text": ("-" if _neg(t, m.start()) else "") + m.group(0).strip(), "key": key, "v": v, "step": step,
                    "pct": is_pct, "exact": exact, "period": per, "ctx": ctx, "wide": wide, "occ": [] if place is None else [place],
                    "num": whole.replace(",", "") + ("." + dec if dec else ""), "word": [x for x in (unit, pct, cw.group(1) if cw else "") if x]})
    return out


def _clean_tool_text(body):
    """게이트가 아닌 도구의 글 결과에서 안내문(인용 블록, 🚨 지시)을 뺀다."""
    keep = []
    for ln in str(body or "").splitlines():
        s = ln.strip()
        if s.startswith(">") or "🚨" in s:
            continue
        keep.append(ln)
    return "\n".join(keep)


def _md_plain(s):
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(s))
    return re.sub(r"`[^`]*`|\*\*|__", "", s).strip()


def _text_summary(clean):
    """결과를 한 줄로: 첫 제목(없으면 첫 줄)과 마크다운 표의 행 수."""
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    rows = [ln for ln in lines if ln.startswith("|") and not re.fullmatch(r"\|[\s:|-]+\|?", ln)]
    head = next((ln for ln in lines if ln.startswith("#")), "") or next(
        (ln for ln in lines if not set(ln) <= set("-—=_*|: ") and not ln.startswith("|")), "")
    head = _md_plain(re.sub(r"^#+\s*", "", head))
    n = max(0, len(rows) - 1)
    return (head[:130] + (f" · 표 {n}행" if n else "")).strip(" ·")


def _text_source(clean):
    """결과 글에 「출처: …」 줄이 있으면 그 이름(링크·코드 표시를 뺀 앞부분)을 낸다."""
    m = re.search(r"출처\W{0,4}[:：]\**\s*(.+)", clean)
    if not m:
        return ""
    src = re.split(r"\s+[—–|]\s+", _md_plain(m.group(1)))[0].strip(" ,·")
    return src[:80]


def _fmt_num(t):
    return f"{t:,.0f}" if float(t).is_integer() else f"{t:,}"


def _tool_text(upd):
    parts = []
    for c in upd.get("content") or []:
        inner = c.get("content") if isinstance(c, dict) else None
        if isinstance(inner, dict) and inner.get("type") == "text":
            parts.append(inner.get("text") or "")
    if not parts and upd.get("rawOutput") is not None:
        ro = upd["rawOutput"]
        parts.append(ro if isinstance(ro, str) else json.dumps(ro, ensure_ascii=False))
    return "\n".join(parts)


def _known_servers():
    names = {f"{PREFIX}-{g}" for g in CFG.get("gates") or []}
    names |= {t["name"] for t in load_tools() if t.get("kind") == "mcp"}
    return names


def _call_server(call, known):
    """자료 도구 호출이면 (서버, 도구)를 낸다. 이 앱의 대화 연결 도구와 시작 알림은 뺀다."""
    if str(call.get("toolCallId") or "").startswith("mcp_startup."):
        return None
    name, title = str(call.get("name") or ""), str(call.get("title") or "")
    server = tool = ""
    if name.startswith("mcp__") and "__" in name[5:]:
        server, tool = name[5:].split("__", 1)
    else:
        m = re.match(r"^\s*(?:Tool:\s*)?([A-Za-z0-9_.-]+?)\s*(?::\s*|/|__|\.)([A-Za-z0-9_-]+)\s*$", title)
        if m and (m.group(1) in known or m.group(1).startswith(PREFIX + "-")):
            server, tool = m.group(1), m.group(2)
        ri = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
        if not server and ri.get("server") and ri.get("tool"):
            server, tool = str(ri["server"]), str(ri["tool"])
    if not server or server == CHAT_TOOL:
        return None
    return server, tool


def _gate_call(data, per0=""):
    """게이트 공통 형식(답에 쓸 것·기록)의 결과에서 출처·조회 시각·버전·조건·유의사항·대조할 칸을 꺼낸다."""
    ans, rec = data.get("답에 쓸 것") or {}, (data.get("기록") or {}).get("입력과 계산") or {}
    raw = rec.get("원_응답") if isinstance(rec.get("원_응답"), dict) else {}
    src = str(ans.get("출처") or "")
    name, _, when = src.partition(", 조회 ")
    when = re.sub(r"\s*\(.*?\)\s*$", "", when).strip()
    ver = [str(rec.get(k)) for k in ("게이트판", "서버판") if rec.get(k)]
    pan = raw.get("판") if isinstance(raw.get("판"), dict) else {}
    ver += [f"{k} {str(v).split(' · ')[0]}" for k, v in pan.items() if isinstance(v, str) and not re.search(r"읽은|시각|간격", k)]
    val = ans.get("값")
    cond = val.get("조건") if isinstance(val, dict) and val.get("조건") else ""
    if not cond:
        args = rec.get("인자") or {}
        cond = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in args.items()) if isinstance(args, dict) else ""
    if isinstance(val, dict) and isinstance(val.get("표"), list):
        rows = val["표"]
        result = f"표 {len(rows)}행" + (": " + " · ".join(f"{v}" for v in rows[0].values()) if rows and isinstance(rows[0], dict) else "")
    else:
        result = json.dumps(val, ensure_ascii=False)[:120] if val is not None else ""
    notes = ans.get("유의사항") or []
    per = per0 or _args_period(rec.get("인자"))
    return {"gate": True, "source": name.strip() or src, "time": when, "version": " · ".join(ver[:6]), "cond": str(cond)[:200],
            "result": result[:160], "notes": [str(x) for x in (notes if isinstance(notes, list) else [notes])][:5],
            "cells": _json_cells(val, per=per) + _json_cells(raw, per=per)}


def _collect_calls(events, known):
    """사건에서 자료 도구 호출을 모아 정리한다(출처·조회 시각·버전·조건·유의사항·대조할 칸). 글 조각도 함께 낸다."""
    calls, order, text = {}, [], []
    for e in events:
        if e.get("kind") != "update":
            continue
        u = e.get("update") or {}
        t = u.get("sessionUpdate")
        if t == "agent_message_chunk" and (u.get("content") or {}).get("type") == "text":
            text.append(u["content"].get("text") or "")
        elif t in ("tool_call", "tool_call_update") and u.get("toolCallId"):
            c = calls.setdefault(u["toolCallId"], {"toolCallId": u["toolCallId"], "t": e.get("t")})
            if u["toolCallId"] not in order:
                order.append(u["toolCallId"])
            for k in ("name", "title", "kind", "rawInput", "status"):
                if u.get(k) is not None:
                    c[k] = u[k]
            body = _tool_text(u)
            if body:
                c["text"] = body
    out, skip = [], set()
    for cid in order:
        c = calls[cid]
        sv = _call_server(c, known)
        body = c.get("text") or ""
        data = None
        try:
            data = json.loads(body) if body.lstrip().startswith("{") else None
        except ValueError:
            data = None
        if not sv and not (isinstance(data, dict) and "답에 쓸 것" in data):
            continue
        server, tool = sv or ("", str(c.get("title") or ""))
        ri = c.get("rawInput") if isinstance(c.get("rawInput"), dict) else {}
        per0 = _args_period(ri)
        if isinstance(data, dict) and "답에 쓸 것" in data:
            info = _gate_call(data, per0)
            if not info["time"] and c.get("t"):
                info["time"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(c["t"]))
        else:
            clean = body if data is not None else _clean_tool_text(body)
            named = "" if data is not None else _text_source(clean)
            info = {"gate": False, "source": named or server, "named": bool(named),
                    "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(c.get("t") or time.time())),
                    "version": "", "cond": ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in ri.items())[:200],
                    "result": (" ".join(body.split()) if data is not None else _text_summary(clean))[:160], "notes": [],
                    "cells": _json_cells(data, skip=set(), key_rx=ID_KEY_RX, per=per0) if data is not None else _text_cells(clean, per0)}
        if ri:
            skip |= set(_nums_in(ri, set()))
        info.update(id=cid, server=server, tool=tool, status=c.get("status") or "", meta=bool(META_TOOL_RX.search(tool or "")))
        if info["meta"]:   # 통계설명자료, 표 설명, 검색 결과: 표 칸으로 대조하지 않고 글에서 「31개」처럼 숫자와 단위를 함께 찾는다
            info["mtext"] = re.sub(r"(?<=\d),(?=\d{3})", "", " ".join(body.split()))[:300000]
            info["cells"] = []
        info["table"] = next((str(v) for k, v in ri.items() if TABLE_KEY_RX.match(str(k)) and isinstance(v, (str, int))), "")
        out.append(info)
    return out, skip, "".join(text)


# ---- 같은 과제의 앞선 조회(다른 대화 포함): 차례가 끝날 때 값을 준 호출의 칸을 남기고, 다음 답과 파일을 대조할 때 쓴다
def lookups_file(project):
    return Path(project["path"]) / STATE / LOOKUPS_NAME


def save_lookups(project, chat_id, title, calls):
    """이번 차례의 자료 호출(목록·설명을 주는 호출 제외)을 과제의 조회 기록에 더한다. 커지면 최근 것만 남긴다."""
    rows = []
    for c in calls:
        if c.get("meta") or not c.get("cells"):
            continue
        labels, idx, cells = [], {}, []
        for v, row, sec, per in c["cells"][:6000]:
            key = (row, sec)
            if key not in idx:
                idx[key] = len(labels)
                labels.append([row, sec])
            cells.append([v, idx[key], per])
        rows.append({"chat": chat_id, "title": title, "server": c["server"], "tool": c["tool"], "source": c["source"],
                     "named": bool(c.get("gate") or c.get("named")), "table": c.get("table") or "", "time": c.get("time") or "",
                     "cond": c.get("cond") or "", "labels": labels, "cells": cells})
    if not rows:
        return
    f = lookups_file(project)
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    if f.stat().st_size > 30 * 1024 * 1024:   # 오래된 기록은 정리한다
        keep = f.read_text(encoding="utf-8").splitlines()[-300:]
        f.write_text("\n".join(keep) + "\n", encoding="utf-8")


def load_lookups(project, exclude_chat, limit=PRIOR_MAX):
    """과제의 조회 기록에서 다른 대화가 한 조회를 최근 것부터 limit개 읽는다."""
    f = lookups_file(project)
    if not f.exists():
        return []
    out = []
    for ln in reversed(f.read_text(encoding="utf-8").splitlines()):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("chat") == exclude_chat:
            continue
        labels = r.get("labels") or []
        cells = [(float(v), labels[i][0], labels[i][1], per) for v, i, per in r.get("cells") or [] if 0 <= i < len(labels)]
        out.append({"gate": False, "named": r.get("named"), "server": r.get("server") or "", "tool": r.get("tool") or "",
                    "source": r.get("source") or "", "table": r.get("table") or "", "time": r.get("time") or "",
                    "cond": r.get("cond") or "", "chat": r.get("title") or "", "meta": False, "cells": cells})
        if len(out) >= limit:
            break
    return out


# ---- 파일(이번 차례에 만들거나 고친 결과물)의 글
def file_text(path):
    """결과 파일에서 사람이 읽는 글을 꺼낸다. HTML은 스크립트·스타일을 빼고 표는 마크다운 표 꼴로, CSV는 표 꼴로 바꾼다."""
    p = Path(path)
    if p.suffix.lower() not in FILE_EXTS or not p.is_file() or p.stat().st_size > FILE_MAX:
        return ""
    raw = p.read_text(encoding="utf-8", errors="replace")
    ext = p.suffix.lower()
    if ext in (".html", ".htm"):
        s = re.sub(r"(?is)<(script|style|svg\b[^>]*>\s*<defs)[^>]*>.*?</\1>|<!--.*?-->", " ", raw)
        s = re.sub(r"(?is)<t([dh])\b([^>]*?)\bcolspan\s*=\s*[\"']?(\d+)[\"']?([^>]*)>(.*?)</t\1\s*>",   # 여러 열에 걸친 칸은 그 수만큼 되풀이해 열 자리를 맞춘다
                   lambda x: f"<t{x[1]}{x[2]}{x[4]}>{x[5]}</t{x[1]}>" * max(1, min(int(x[3]), 20)), s)
        s = re.sub(r"(?is)<tr\b[^>]*>", "\n| ", s)
        s = re.sub(r"(?is)</t[dh]\s*>", " | ", s)
        s = re.sub(r"(?is)<h[1-6]\b[^>]*>", "\n## ", s)
        s = re.sub(r"(?is)<(?:br|/p|/div|/li|/h[1-6]|/tr|/table|/caption|/figcaption|/section)\b[^>]*>", "\n", s)
        s = html_lib.unescape(re.sub(r"(?s)<[^>]+>", " ", s))
        return "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines() if ln.strip())
    if ext in (".csv", ".tsv"):
        sep = "\t" if ext == ".tsv" else ","
        import csv
        rows = list(csv.reader(raw.splitlines(), delimiter=sep))
        return "\n".join("| " + " | ".join(c.replace("|", "/") for c in r) + " |" for r in rows if r)
    return raw


# ---- 대조
def _pool(calls):
    """모든 호출의 칸을 값 순서로 늘어놓는다(찾기를 빠르게)."""
    items = sorted((cell[0], ci, k) for ci, c in enumerate(calls) if not c.get("meta") for k, cell in enumerate(c.get("cells") or []))
    return [x[0] for x in items], items


def _label_tokens(calls):
    """행 이름에 나오는 낱말 가운데 많은 행에 두루 쓰이지 않는 것(항목을 가리키는 낱말)."""
    labels = {cell[1] for c in calls if not c.get("meta") for cell in c.get("cells") or [] if cell[1]}
    df = {}
    for lab in labels:
        for tk in _tokens(lab):
            df[tk] = df.get(tk, 0) + 1
    lim = max(2, 0.4 * len(labels))
    return {tk for tk, n in df.items() if n <= lim}


def _judge(n, calls, pool, names):
    """숫자 하나를 대조한다. 같은 값이 있는 칸 가운데 시점과 항목 이름이 답과 맞는 칸을 고른다.
    맞는 칸이 있으면 ok, 값은 같지만 시점이나 항목이 답과 다르면 weak(우연히 같거나 계산한 값일 수 있음), 없으면 찾지 못함."""
    keys, items = pool
    mults = (1.0, 100.0) if n["pct"] else (1.0, 1e3, 1e4, 1e6, 1e8, 1e12)
    tol = 1e-9 * max(1.0, abs(n["v"])) if n.get("exact") else n["step"] / 2 * (1 + 1e-9)
    ctx, wide = _tokens(n.get("ctx")), _tokens(n.get("wide"))
    best = None
    for m in mults:
        a, b = bisect.bisect_left(keys, (n["v"] - tol) / m - 1e-12), bisect.bisect_right(keys, (n["v"] + tol) / m + 1e-12)
        for v, ci, k in items[a:b]:
            if m != 1.0 and v == 0:   # 0은 단위를 바꾸지 않고만 맞춘다(인구성장률 0.00 등)
                continue
            d = abs(v * m - n["v"])
            if d > tol:
                continue
            c = calls[ci]
            _, row, sec, per = c["cells"][k]
            pconf = 1 if n.get("period") and per and not _per_match(n["period"], per) else 0
            rt = _tokens(row)
            over = 2 * len(rt & wide) + len(_tokens(sec) & wide)
            key = (pconf, -over, c.get("meta", False), c.get("prior", False), m != 1.0, d, ci, k)
            if best is None or key < best[0]:
                best = (key, ci, k, v, rt)
    if not best:
        return None
    (pconf, _o, *_), ci, k, v, rt = best
    _, row, sec, per = calls[ci]["cells"][k]
    named = ctx & names
    weak = "시점" if pconf else ("항목" if named and not (rt & named) and not (_tokens(sec) & named) else "")
    return {"ci": ci, "from": _fmt_num(v), "ref": " · ".join(x for x in (row, per) if x), "weak": weak}


def _per_match(a, b):
    """답이 가리키는 시점 a와 칸의 시점 b가 맞는가. a가 「206x」(2060년대)면 그 10년 안의 해와 맞는다."""
    return a == b or (a.endswith("x") and str(b).startswith(a[:-1]))


DATE8_RX = re.compile(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])")
RANGE_WORDS = r"(?:사이|안팎|정도|수준|내외|범위)"
RANGE_APPROX_RX = re.compile(r"\s*(?:%p|%|명|세)?\s*[~∼]\s*[\d.,]+\s*(?:%p|%|명|세)?\s*(?:의|에서)?\s*" + RANGE_WORDS)   # 범위의 앞 숫자
RANGE_HEAD_RX = re.compile(r"[\d.,]\s*(?:%p|%|명|세)?\s*[~∼]\s*$")
RANGE_TAIL_RX = re.compile(r"\s*(?:%p|%|명|세)?\s*(?:의|에서)?\s*" + RANGE_WORDS)   # 범위의 뒤 숫자
CALC_NOTE_RX = re.compile(r"(?m)^\s*(?:\*\s*)?주\s*(\d*)\s*[):：]\s*(.*)$")


def _calc_notes(t):
    """「주1) 이 정리에서 직접 계산한 값입니다」처럼 직접 계산했다고 밝힌 주의 번호들. 번호 없는 「주:」는 ""."""
    return {m.group(1) for m in CALC_NOTE_RX.finditer(t) if re.search(r"직접\s*계산|계산한\s*값|계산해\s*구한|계산식", m.group(2))}


def _is_calc(t, m, calc):
    """숫자 바로 뒤에 계산을 밝힌 주 표시(「(주1)」)가 있거나, 표에서 그 열의 머리에 그런 주 표시가 있는가."""
    a = re.match(r"\s*(?:%p|%|명|세|배)?\s*[(（]?\s*주\s*(\d*)\s*[)）]", t[m.end():m.end() + 14])
    if a and a.group(1) in calc:
        return True
    ls = t.rfind("\n", 0, m.start()) + 1
    line = t[ls:t.find("\n", m.end()) if t.find("\n", m.end()) >= 0 else len(t)]
    if not line.lstrip().startswith("|"):
        return False
    top = ls
    while top > 0:
        p = t.rfind("\n", 0, top - 1) + 1
        if not t[p:top].lstrip().startswith("|"):
            break
        top = p
    head = _cells(t[top:t.find("\n", top) if t.find("\n", top) >= 0 else len(t)])
    col = line[:m.start() - ls].count("|") - 1
    h = head[col] if 0 <= col < len(head) else ""
    b = re.search(r"[(（]?\s*주\s*(\d*)\s*[)）]", h)
    return bool(b and b.group(1) in calc)


COUNTER_RX = re.compile(r"\s*(개월|개국|개|건|종|가지|명|세|회|곳|배|가구|원)")
COUNT_WORDS = {"개", "건", "종", "가지", "곳"}


def _doc_marks(marks, nums, docs):
    """자료 표에서 찾지 못한 숫자(값만 같은 것 포함)를 설명 자료(목록·설명을 주는 호출)의 글에서 찾는다.
    「31개」처럼 단위 낱말까지 같아야 하고, 단위가 없는 숫자는 찾지 않는다(번호·코드와 헷갈리므로). 개수를 세는 숫자는 표에서 찾았더라도 글을 먼저 본다. docs: [(이번 차례 호출 순번 또는 None, 도구 이름, 글)]"""
    for mk, n in zip(marks, nums):
        if not n.get("word") or not docs:
            continue
        if mk["ok"] and not any(w in COUNT_WORDS for w in n["word"]):   # 「31개」처럼 개수를 세는 숫자는 설명 자료의 글을 먼저 본다(자료 표의 우연히 같은 값보다)
            continue
        ws = [r"(?:개|건|종|가지|곳)" if w in COUNT_WORDS else re.escape(w) for w in n["word"]]   # 개수를 세는 말은 서로 바꿔 쓴다(28개 = 28건)
        rx = re.compile(r"(?<![\d.])" + re.escape(n["num"]) + r"(?![\d.])\s*" + r"\s*".join(ws))
        for ci, tool, text in docs:
            hit = rx.search(text)
            if hit:
                mk.pop("weak", None)
                mk.pop("prior", None)
                mk.pop("call", None)
                mk.update({"ok": True, "doc": tool, "from": hit.group(0), "ref": ""})
                if ci is not None:
                    mk["call"] = ci
                break
    return marks


def _marks(nums, calls, pool, names, cur_n):
    """숫자마다 대조 결과를 낸다. 이번 차례의 호출은 call, 앞선 조회는 prior(앞선 조회 목록의 순번)로 가리킨다."""
    out = []
    for n in nums:
        r = _judge(n, calls, pool, names)
        mk = {"text": n["text"], "key": n["key"], "ok": bool(r) and not r["weak"], "occ": n.get("occ", [])}
        if r:
            mk.update({"from": r["from"], "ref": r["ref"]})
            if r["weak"]:
                mk["weak"] = r["weak"]
            if r["ci"] < cur_n:
                mk["call"] = r["ci"]
            else:
                mk["prior"] = r["ci"] - cur_n
        out.append(mk)
    return out


def evidence_for(events, known=None, defs=None, before=None, others=None, files=None):
    """한 차례의 사건에서 근거 묶음을 만든다. 자료 도구도 숫자도 없으면 None.
    before: 같은 대화의 앞 차례 사건, others: 같은 과제의 다른 대화가 한 조회(load_lookups), files: [(경로 이름, 글)] 이번 차례의 결과 파일."""
    known = _known_servers() if known is None else known
    out, skip, answer = _collect_calls(events, known)
    prior, docs = [], [(i, c["tool"], c["mtext"]) for i, c in enumerate(out) if c.get("mtext")]
    if before:
        pc, ps, _ = _collect_calls(before, known)
        prior += [dict(c, chat="") for c in pc if not c["meta"] and c.get("cells")][-PRIOR_MAX:]
        docs += [(None, c["tool"], c["mtext"]) for c in pc if c.get("mtext")][-PRIOR_MAX:]
        skip |= ps
    prior += [c for c in (others or []) if c.get("cells")]
    for c in prior:
        c["prior"] = True
    calls = out + prior
    pool = _pool(calls)
    names = _label_tokens(calls)
    nums = answer_numbers(answer, skip)
    fchecks = []
    for name, text in files or []:
        fn = answer_numbers(text, skip)
        if fn:
            fchecks.append((name, _doc_marks(_marks(fn, calls, pool, names, len(out)), fn, docs)))
    if not out and not nums and not fchecks:
        return None
    marks = _doc_marks(_marks(nums, calls, pool, names, len(out)), nums, docs)
    # 앞선 조회는 실제로 맞춘 것만 근거에 남긴다(순번을 다시 매긴다)
    used = sorted({m["prior"] for _, ms in fchecks for m in ms if "prior" in m} | {m["prior"] for m in marks if "prior" in m})
    remap = {j: i for i, j in enumerate(used)}
    for m in marks + [m for _, ms in fchecks for m in ms]:
        if "prior" in m:
            m["prior"] = remap[m["prior"]]
    prior_used = [{k: prior[j].get(k, "") for k in ("server", "tool", "source", "table", "time", "cond", "chat")}
                  | {"named": bool(prior[j].get("gate") or prior[j].get("named"))} for j in used]
    cache = [dict(c) for c in out]
    for c in out:
        c.pop("cells", None)
        c.pop("mtext", None)
    proj = defs_checks(out, defs) if defs is not None and out else None
    ev = {"calls": out, "nums": marks, "sources": _sources(out), "time": max((c["time"] for c in out if c["time"]), default=""),
          "matched": sum(1 for m in marks if m["ok"]), "weak": sum(1 for m in marks if m.get("weak")),
          "unmatched": sum(1 for m in marks if not m["ok"] and not m.get("weak"))}
    if prior_used:
        ev["prior"] = prior_used
        ev["psources"] = [s for s in _sources(prior_used) if s not in ev["sources"]]
    if fchecks:
        ev["files"] = [{"path": name, "ok": sum(1 for m in ms if m["ok"]), "weak": sum(1 for m in ms if m.get("weak")),
                        "no": sum(1 for m in ms if not m["ok"] and not m.get("weak")),
                        "nums": sorted(ms, key=lambda m: (m["ok"], not m.get("weak")))[:200]} for name, ms in fchecks]
    if proj is not None:
        ev["defs"] = proj
    ev["_cache"] = cache   # 부른 쪽이 과제의 조회 기록에 남기고 지운다
    return ev


def _sources(calls):
    """출처는 보고서의 출처 줄처럼: 출처 이름마다 자료를 가져온 통계표 번호를 괄호로 붙인다(표 구조·목록을 본 호출의 표 번호는 넣지 않는다)."""
    named = {c["server"] for c in calls if c.get("gate") or c.get("named")}
    tables = {}
    for c in calls:
        if c["source"] and (c.get("gate") or c.get("named") or c["server"] not in named):
            ids = tables.setdefault(c["source"], [])
            if c.get("table") and not c.get("meta") and c["table"] not in ids:
                ids.append(c["table"])
    return [name + (f"({', '.join(ids)})" if ids else "") for name, ids in tables.items()]


# ------------------------------------------------------------------------------------------ 자료 정의(과제마다 하나)
# 과제 폴더의 definitions.md에 그 과제가 쓰기로 한 자료와 버전, 용어, 단위와 표기를 적는다. 연구자가 정하고, 과제의 모든 대화에 함께 보낸다.
DEFS_NAME = "definitions.md"
DEFS_MAX = 8000   # 대화에 함께 보내는 글자 수의 상한(넘으면 앞부분만 보내고 나머지는 파일을 읽게 한다)
DEFS_TEMPLATE = {"ko": "# 자료 정의\n\n## 쓰는 자료와 버전\n\n| 자료 | 버전 | 표 |\n|---|---|---|\n\n## 용어\n\n## 단위와 표기\n",
                 "en": "# Data definitions\n\n## Data and versions\n\n| Data | Version | Tables |\n|---|---|---|\n\n## Terms\n\n## Units and notation\n"}
DEFS_COLS = {"ko": ("자료", "버전", "표"), "en": ("Data", "Version", "Tables")}
_COL_NAME = ("자료", "이름", "자료원", "출처", "data", "source", "name")
_COL_REL = ("버전", "version")
_COL_TAB = ("표", "통계표", "tables", "table")
_BULLET_RX = re.compile(r"^[-*+]\s+")


def _defs_sec(head):
    h = head.lower()
    if "쓰는 자료" in h or h in ("자료", "data") or h.startswith("data and"):
        return "data"
    if "용어" in h or h.startswith("term"):
        return "terms"
    if "단위" in h or "표기" in h or h.startswith("unit") or "notation" in h:
        return "notation"
    return None


def _cells(line):
    t = line.strip()
    t = t[1:] if t.startswith("|") else t
    t = t[:-1] if t.endswith("|") else t
    return [c.strip() for c in t.split("|")]


def _is_sep(cells):
    return any(cells) and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c)


def _blank(v):
    return not str(v or "").strip() or bool(re.fullmatch(r"[-–—·]+", str(v).strip()))


def _table_ids(v):
    """표 칸(또는 「표:」 뒤)의 글에서 표 번호만 꺼낸다. 괄호 안 설명과 따옴표는 뺀다."""
    v = re.sub(r"[(（][^)）]*[)）]", " ", str(v or "")).replace("`", " ")
    return [x for x in re.split(r"[,\s;、]+", v) if x and not _blank(x)]


def _defs_cols(cells):
    low = [c.strip().lower() for c in cells]
    find = lambda keys: next((i for i, c in enumerate(low) if c in keys), None)
    name = find(_COL_NAME)
    return {"name": 0 if name is None else name, "release": find(_COL_REL), "tables": find(_COL_TAB), "n": len(cells)}


def _defs_scan(lines):
    """definitions.md를 줄 단위로 읽는다. 「쓰는 자료와 버전」의 표 줄은 자료로, 그 밖의 줄은 설명으로 둔다.
    pos에는 자료 칸 머리말, 첫 표의 머리 줄과 열, 마지막 줄, 자료 줄마다의 위치를 담는다(add_defs가 쓴다)."""
    out = {"data": [], "terms": [], "notation": [], "notes": [], "count": 0}
    pos = {"head": None, "thead": None, "tcols": None, "tlast": None, "rows": []}
    sec, cols, first = None, None, False
    for i, ln in enumerate(lines):
        t = ln.strip()
        if t.startswith("#"):
            sec, cols = _defs_sec(t.lstrip("#").strip()), None
            if sec == "data" and pos["head"] is None:
                pos["head"] = i
            continue
        if not t.startswith("|"):
            cols = None
        if not t:
            continue
        if t.startswith("|") and sec == "data":
            cells = _cells(t)
            if cols is None:   # 표의 머리 줄
                cols, first = _defs_cols(cells), pos["thead"] is None
                if first:
                    pos.update(thead=i, tcols=cols)
            elif not _is_sep(cells):
                get = lambda k: cells[cols[k]] if cols.get(k) is not None and cols[k] < len(cells) else ""
                if not _blank(get("name")):
                    d = {"name": get("name"), "release": "" if _blank(get("release")) else get("release"), "tables": _table_ids(get("tables"))}
                    out["data"].append(d)
                    out["count"] += 1
                    pos["rows"].append({"i": i, "cols": cols, "d": d})
            if first:
                pos["tlast"] = i
            continue
        out["count"] += 1
        if not sec:
            continue
        item = _BULLET_RX.sub("", t)
        out["notes" if sec == "data" else sec].append(item)
    return out, pos


def defs_has_table(text):
    """「쓰는 자료와 버전」 머리말 아래에 자료 표(머리 줄)가 있는가. 비어 있는 표도 있는 것으로 본다."""
    _, pos = _defs_scan(str(text or "").splitlines())
    return pos["thead"] is not None


def parse_defs(text):
    """definitions.md를 읽는다. 「쓰는 자료와 버전」의 자료는 그 아래 표(머리 줄 「| 자료 | 버전 | 표 |」, 영어 과제는 「| Data | Version | Tables |」)에 한 줄씩 적는다.
    앱은 이 표만 근거와 대조하고, 표 밖에 적은 설명과 용어, 단위와 표기는 에이전트에게 그대로 보낸다."""
    return _defs_scan(str(text or "").splitlines())[0]


def _defs_project(pid):
    p = project_by_id(pid)
    if not p:
        raise ValueError("과제를 찾지 못했습니다")
    if p.get("kind") == "chats":
        raise ValueError("자료 정의는 과제에서만 쓸 수 있습니다")
    return p


def _defs_lang(p, text=""):
    if re.search(r"^#+\s*(?:Data|Terms|Units)", text or "", re.M):
        return "en"
    if re.search(r"^#+\s*(?:쓰는 자료|용어|단위)", text or "", re.M):
        return "ko"
    return "en" if p.get("lang") == "en" else "ko"


def defs_file(p):
    return Path(p["path"]) / DEFS_NAME


def defs_info(pid):
    p = _defs_project(pid)
    f = defs_file(p)
    text = _read(f) if f.exists() else ""
    lang = _defs_lang(p, text)
    edit = "\n".join(_defs_with_table(text.splitlines(), lang)).strip("\n") + "\n" if f.exists() else DEFS_TEMPLATE[lang]
    return {"exists": f.exists(), "text": text if f.exists() else DEFS_TEMPLATE[lang], "edit": edit, "parsed": parse_defs(text), "path": str(f),
            "no_table": bool(text.strip()) and not defs_has_table(text)}


def save_defs(pid, text):
    p = _defs_project(pid)
    defs_file(p).write_text(str(text).replace("\r\n", "\n"), encoding="utf-8")
    return defs_info(pid)


def _norm_name(s):
    return re.sub(r"[\s()（）「」『』\[\]·,._\-]", "", str(s or "")).lower()


def _defs_with_table(lines, lang):
    """「쓰는 자료와 버전」 머리말과 그 아래 자료 표가 없으면 만든다."""
    lines = list(lines)
    _, pos = _defs_scan(lines)
    if pos["head"] is None:
        lines += ["", "## 쓰는 자료와 버전" if lang == "ko" else "## Data and versions"]
        pos["head"] = len(lines) - 1
    if pos["thead"] is None:   # 표가 없으면 머리말 바로 아래에 만든다
        at = pos["head"] + 1
        lines[at:at] = ["", "| " + " | ".join(DEFS_COLS[lang]) + " |", "|---|---|---|"]
        if at + 3 < len(lines) and lines[at + 3].strip():
            lines.insert(at + 3, "")
    return lines


def add_defs(pid, items):
    """근거에서 고른 자료를 「쓰는 자료와 버전」의 표에 더한다. 이름이 같은 줄이 있으면 표 번호를 보태고, 버전이 비어 있으면 채운다."""
    p = _defs_project(pid)
    f = defs_file(p)
    text = _read(f) if f.exists() else DEFS_TEMPLATE[_defs_lang(p)]
    lang = _defs_lang(p, text)
    lines = _defs_with_table(text.splitlines(), lang)
    cell = lambda v: str(v or "").replace("|", "/").strip()

    def row(cols, d):
        cs = [""] * max(cols["n"], 1)
        for k, v in (("name", d["name"]), ("release", d["release"]), ("tables", ", ".join(d["tables"]))):
            if cols.get(k) is not None and cols[k] < len(cs):
                cs[cols[k]] = cell(v)
        return "| " + " | ".join(cs) + " |"

    added = 0
    for it in items or []:
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        rel, tabs = str(it.get("release") or "").strip(), [str(x).strip() for x in (it.get("tables") or []) if str(x).strip()]
        _, pos = _defs_scan(lines)
        hit = next((r for r in pos["rows"] if _norm_name(r["d"]["name"]) == _norm_name(name)), None)
        if hit:
            d = hit["d"]
            new = {"name": d["name"], "release": d["release"] or rel, "tables": d["tables"] + [x for x in tabs if x not in d["tables"]]}
            if new == d:
                continue
            lines[hit["i"]] = row(hit["cols"], new)
        else:
            lines.insert(pos["tlast"] + 1, row(pos["tcols"], {"name": name, "release": rel, "tables": tabs}))
        added += 1
    f.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    info = defs_info(pid)
    info["added"] = added
    return info


def defs_for_chat(chat):
    """대화가 속한 과제의 자료 정의: 일반 대화면 None, 과제인데 파일이 없으면 빈 정의."""
    proj = getattr(chat, "project", None) or {}
    if not proj.get("path") or proj.get("kind") == "chats":
        return None
    f = Path(proj["path"]) / DEFS_NAME
    text = _read(f) if f.exists() else ""
    return {"exists": f.exists(), "text": text, "parsed": parse_defs(text)}


def _defs_hash(text):
    return hashlib.sha1(str(text or "").encode("utf-8")).hexdigest()[:12]


def defs_note(chat):
    """자료 정의가 있고 이 대화가 아직 받지 못한 내용이면, 보낼 글 앞에 붙일 안내를 낸다(바뀌면 다시 보낸다).
    이 대화의 차례 안에서 바뀐 내용(defs_change)은 에이전트가 이미 아는 것으로 본다."""
    d = defs_for_chat(chat)
    if not d:
        return ""
    last = next((e.get("hash") for e in reversed(chat.events) if e.get("kind") in ("defs_note", "defs_change")), None)
    if not d["exists"] or not d["text"].strip():   # 비어 있으면 앱이 읽는 틀을 대화마다 한 번 보낸다(정의를 적어 달라는 요청을 받았을 때 이 꼴로 쓰게)
        if last in ("empty", ""):
            return ""
        chat.emit("defs_note", hash="empty", empty=True)
        lang = _defs_lang(chat.project)
        return ("[과제 자료 정의: definitions.md]\n이 과제의 자료 정의(definitions.md)는 아직 비어 있다. 사람이 자료 정의를 적어 달라고 할 때만 쓰고, "
                "그때 아래 틀의 제목을 그대로 쓴다. 쓰는 자료는 「쓰는 자료와 버전」 아래 표에 한 줄씩 적는다(앱이 이 표로 조회를 대조한다). "
                "그 밖의 설명은 표 밖이나 다른 제목 아래에 적는다.\n\n" + DEFS_TEMPLATE[lang].strip() + "\n[자료 정의 끝]")
    h = _defs_hash(d["text"])
    if last == h:
        return ""
    chat.emit("defs_note", hash=h)
    body = d["text"].strip()
    more = len(body) > DEFS_MAX
    return ("[과제 자료 정의: definitions.md]\n이 과제의 자료 정의다. 자료를 조회하거나 계산할 때 여기 적힌 자료와 버전, 용어, 단위와 표기를 따른다. "
            "정의와 다르게 조회하거나 계산해야 하면 답에서 그렇게 밝힌다. 이 파일은 사람이 정한다. 사람이 고쳐 달라고 할 때만 고치고, "
            "그때 「쓰는 자료와 버전」의 자료는 그 아래 표(머리 줄 「| 자료 | 버전 | 표 |」, 영어 과제는 「| Data | Version | Tables |」)에 한 줄씩 적는다(앱이 이 표를 근거와 대조한다).\n\n" + body[:DEFS_MAX]
            + ("\n\n(나머지는 definitions.md 파일에 있다)" if more else "")
            + ("" if defs_has_table(d["text"]) else "\n\n(이 파일에는 앱이 읽는 「쓰는 자료와 버전」 표가 아직 없다)") + "\n[자료 정의 끝]")


def defs_text(chat):
    """차례를 시작할 때 자료 정의의 글을 적어 둔다. 일반 대화면 None, 파일이 없으면 빈 글."""
    d = defs_for_chat(chat)
    return None if d is None else (d["text"] if d["exists"] else "")


def defs_change(chat, before):
    """이번 차례에 자료 정의가 바뀌었으면 더한 줄과 뺀 줄을 사건으로 남긴다. 누가 고쳤든 대화에 드러낸다."""
    if before is None:
        return None
    now = defs_text(chat)
    if now is None or now == before:
        return None
    a, b = [x for x in before.splitlines() if x.strip()], [x for x in now.splitlines() if x.strip()]
    added, removed = [], []
    for op in difflib.ndiff(a, b):
        if op.startswith("+ "):
            added.append(op[2:])
        elif op.startswith("- "):
            removed.append(op[2:])
    if not added and not removed:
        return None
    ev = {"hash": _defs_hash(now) if now.strip() else "", "added": added[:40], "removed": removed[:40],
          "more": max(0, len(added) - 40) + max(0, len(removed) - 40)}
    if now.strip() and not defs_has_table(now):
        ev["no_table"] = True   # 앱이 대조에 쓰는 자료 표가 없다: 화면에 알리고 고쳐 달라는 요청을 넣을 수 있게 한다
    chat.emit("defs_change", **ev)
    return ev


def _defs_entry(c, data):
    keys = [k for k in (_norm_name(c.get("source")), _norm_name(c.get("server"))) if k]
    for d in data:
        n = _norm_name(d["name"])
        if n and any(n in k or k in n for k in keys):
            return d
    return None


def defs_checks(calls, defs):
    """이번 조회를 과제의 자료 정의와 맞춰 본다: 목록에 없는 자료, 고정한 버전과 다른 버전, 목록에 없는 표. 더할 수 있는 자료도 모은다.
    줄마다 ok는 True(맞음), False(다름), None(조회 결과에 버전 정보가 없어 확인하지 못함)이다."""
    data = (defs.get("parsed") or {}).get("data") or []
    checks, add = [], {}

    def note(ok, text):
        if not any(x["text"] == text for x in checks):
            checks.append({"ok": ok, "text": text})

    def want(name, release="", table=""):
        a = add.setdefault(name, {"name": name, "release": release, "tables": []})
        a["release"] = a["release"] or release
        if table and table not in a["tables"]:
            a["tables"].append(table)

    for c in calls:
        if c.get("meta"):
            continue
        rel = (c.get("version") or "").split(" · ")[0].strip() if c.get("gate") else ""
        d = _defs_entry(c, data)
        if d is None:
            if not (c.get("gate") or c.get("named")):   # 출처 이름이 없는 호출(서버 이름만 있음)은 목록에 더하지 않는다
                continue
            if data:
                note(False, f"{c['source']}: 과제 자료 목록에 없는 자료입니다")
            want(c["source"], rel, c.get("table") or "")
            continue
        if not d["release"] and not (c.get("table") and d["tables"]):
            note(True, f"{d['name']}: 과제 자료 목록에 있습니다")
        if d["release"]:
            if not c.get("version"):
                note(None, f"버전 {d['release']}: 조회 결과에 버전 정보가 없어 확인하지 못했습니다")
            elif d["release"] in c["version"]:
                note(True, f"버전 {d['release']}: 과제에 고정한 버전과 같습니다")
            else:
                note(False, f"버전: 과제는 {d['release']}, 이번 조회는 {rel or c['version']}")
        if c.get("table") and d["tables"]:
            if c["table"] in d["tables"]:
                note(True, f"표 {c['table']}: 과제 자료 목록에 있습니다")
            else:
                note(False, f"표 {c['table']}는 과제 자료 목록에 없습니다")
                want(d["name"], "", c["table"])
    parsed = defs.get("parsed") or {}
    has = bool(defs.get("exists") and (parsed.get("count") or any(parsed.get(k) for k in ("data", "terms", "notation", "notes"))))
    return {"has": has, "checks": checks, "add": list(add.values())}


def view_guide():
    """에이전트에게 주는 openui-lang 문법 안내(web/view-guide.md). tools/viewlib/build.mjs가 SAIA 부품 목록(library.mjs)으로 만든다."""
    try:
        text = (WEB / "view-guide.md").read_text(encoding="utf-8")
    except OSError:
        raise ValueError("화면 문법 안내 파일(view-guide.md)을 찾지 못했습니다") from None
    return re.sub(r"^<!--.*?-->\s*", "", text, flags=re.S)


def view_guide_version():
    """화면 문법 안내의 버전. 안내 내용이 바뀌면(업데이트) 달라진다."""
    try:
        return hashlib.sha256((WEB / "view-guide.md").read_bytes()).hexdigest()[:12]
    except OSError:
        return ""


def stale_view_guide(events, current):
    """이 대화의 에이전트가 마지막으로 받은 화면 안내가 지금 안내와 다르면 True. 받은 적이 없으면 False.
    차례마다 본다. 앱이 적어 둔 버전(view_guide, view_guide_note)이 있으면 그 버전을, 없이 도구만 부른 차례(0.4.0 전)는 옛 버전으로 본다."""
    seen, turn_v, turn_old = None, None, False
    def close():
        nonlocal seen
        if turn_v is not None:
            seen = turn_v
        elif turn_old:
            seen = ""
    for e in events:
        k = e.get("kind")
        if k == "user":
            close()
            turn_v, turn_old = None, False
        elif k in ("view_guide", "view_guide_note"):
            turn_v = e.get("version") or ""
        elif k == "update":
            u = e.get("update") or {}
            if u.get("sessionUpdate") in ("tool_call", "tool_call_update") and "chat_view_guide" in str(u.get("title") or ""):
                turn_old = True
    close()
    return seen is not None and seen != current


VIEW_GUIDE_NOTE = ("[앱 알림]\n{app}가 업데이트되어 답 안의 화면(openui-lang)에 쓰는 부품 이름과 인자 순서가 바뀌었다. "
                   "이 대화에서 전에 받은 chat_view_guide 안내와 그 안내대로 쓴 화면은 더 이상 맞지 않는다. "
                   "이번에 화면을 그린다면 먼저 chat_view_guide로 새 안내를 받고, 그 안내에 있는 부품만 쓴다.\n[앱 알림 끝]")


VIEW_PAGE = """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="saia-view" content="{digest}">
<title>{title}</title>
<!-- {app}에서 저장한 화면입니다. 글은 OpenUI의 언어 처리 부분(@openuidev/lang-core, MIT, https://openui.com)으로 읽고 {app}의 부품으로 그립니다. 인터넷 없이 열립니다. -->
<style>{css}</style>
<style>body{{margin:0;padding:24px;background:#f6f6f5}}html[data-theme=dark] body{{background:#121212}}#root{{max-width:980px;margin:0 auto}}</style>
</head><body class="saia-saved"><div id="root"></div>
<script>{lang_js}</script>
<script>{render_js}</script>
<script>{h2i_js}</script>
<script>
(function(){{
  const code={code},lang="{lang}",el=document.getElementById("root"),L=window.SaiaLang,res=L.createParser(L.schema,"Card").parse(code);
  let theme="light",width=0;
  const draw=()=>{{width=el.clientWidth;SaiaView.render(el,res,{{lang,theme,width}})}};
  draw();new ResizeObserver(()=>{{if(Math.abs(el.clientWidth-width)>3)draw()}}).observe(el);
  // {app} 오른쪽 창에서 열었을 때: 앱이 부탁하면 그림(PNG), 붙여 넣기용 표, 코드를 내주고, 앱의 밝기 설정을 따른다
  const post=m=>{{if(parent!==window)parent.postMessage(Object.assign({{oui:1}},m),"*")}};
  addEventListener("message",async e=>{{
    if(e.source!==parent||parent===window)return;const d=e.data||{{}};if(!d.oui)return;
    if(d.theme&&d.theme!==theme){{theme=d.theme;document.documentElement.dataset.theme=theme;draw()}}
    if(d.cmd==="code")post({{type:"code",req:d.req,data:code}});
    if(d.cmd==="tables")post({{type:"tables",req:d.req,data:SaiaView.tables()}});
    if(d.cmd==="png"){{const t=theme;try{{if(t!=="light"){{theme="light";document.documentElement.dataset.theme="light";draw()}}   // 그림 파일은 밝은 바탕으로 남긴다
      el.classList.add("saia-capture");post({{type:"png",req:d.req,data:await htmlToImage.toPng(el,{{pixelRatio:2,backgroundColor:"#ffffff",width:el.scrollWidth,height:el.scrollHeight}})}})}}
      catch(err){{post({{type:"png",req:d.req,error:String(err&&err.message||err)}})}}
      finally{{el.classList.remove("saia-capture");if(t!=="light"){{theme=t;document.documentElement.dataset.theme=t;draw()}}}}}}
  }});
  post({{type:"ready",saved:1}});
}})();
</script></body></html>
"""


def save_view(project_id, code, png=None):
    """대화에 그린 openui-lang 화면을 결과 폴더에 저장한다. png(화면이 만든 그림의 data URL)가 오면 그림 파일로,
    없으면 인터넷 없이 열리는 HTML 한 파일로 저장한다. 같은 화면을 HTML로 이미 저장했으면 그 파일을 알려 준다."""
    p = project_by_id(project_id)
    if not p:
        raise ValueError("과제를 찾지 못했습니다")
    code = str(code or "")
    if not code.strip() or len(code) > 2_000_000:
        raise ValueError("저장할 화면이 없습니다")
    m = re.search(r'CardHeader\(\s*"((?:[^"\\]|\\.)*)"', code)
    title = (m.group(1).replace('\\"', '"') if m else "") or "화면"
    stem = re.sub(r"[^\w\s-]", "", title, flags=re.U).strip().replace(" ", "_")[:50].strip("_") or "화면"
    d = Path(p["path"]) / NAMES["results"]
    d.mkdir(exist_ok=True)
    ext = "png" if png else "html"
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]
    rel = lambda f: {"path": f.relative_to(Path(p["path"])).as_posix(), "name": f.name, "size": f.stat().st_size}
    if not png:
        mark = f'<meta name="saia-view" content="{digest}">'
        for old in sorted(d.glob("*.html")):
            try:
                with old.open(encoding="utf-8", errors="ignore") as fh:
                    if mark in fh.read(600):
                        return {**rel(old), "existing": True}
            except OSError:
                pass
    f = d / f"{time.strftime('%Y%m%d')}_{stem}.{ext}"
    n = 2
    while f.exists():
        f = d / f"{time.strftime('%Y%m%d')}_{stem}_{n}.{ext}"
        n += 1
    if png:
        m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=\s]+)", str(png))
        data = base64.b64decode(m.group(1)) if m else b""
        if not data.startswith(b"\x89PNG") or len(data) > 40_000_000:
            raise ValueError("화면을 그림으로 만들지 못했습니다")
        f.write_bytes(data)
        return rel(f)
    web = lambda name: (WEB / name).read_text(encoding="utf-8").replace("</script", "<\\/script")
    page = VIEW_PAGE.format(title=html_lib.escape(title), app=APP, digest=digest, lang="ko" if re.search(r"[가-힣]", code) else "en",
                            css=(WEB / "view.css").read_text(encoding="utf-8"), lang_js=web("view-lang.js"), render_js=web("view-render.js"),
                            h2i_js=web("html-to-image.js"),
                            code=json.dumps(code, ensure_ascii=False).replace("</", "<\\/"))   # 글 안의 </script>가 페이지를 끊지 않게
    f.write_text(page, encoding="utf-8")
    return rel(f)


def child_logs(d, chat_id):
    """d 폴더에서 chat_id 메인이 연 작업자 대화의 기록 파일."""
    out = []
    for f in d.glob("*.jsonl"):
        opened = next((e for e in read_log(f)[:3] if e.get("kind") == "opened"), {})
        if opened.get("parent") == chat_id:
            out.append(f)
    return out


def delete_chat(project_id, chat_id):
    """대화를 목록에서 지운다. 기록 파일은 지우지 않고 과제 폴더의 내부 기록 폴더 안 'chats\\지운 채팅'으로 옮긴다. 메인이면 그 작업자 대화도 함께 옮긴다."""
    p = project_by_id(project_id)
    if not p or not re.fullmatch(r"\w+", str(chat_id or "")):
        raise ValueError("대화를 찾지 못했습니다")
    c = CHATS.get(chat_id)
    if c and c.status != "closed":
        c.close()
    d = Path(p["path"]) / STATE / "chats"
    files = list(d.glob(f"*_{chat_id}.jsonl"))
    if not files:
        raise ValueError("대화 기록을 찾지 못했습니다")
    bin_ = d / TRASH_DIR
    bin_.mkdir(exist_ok=True)
    kids = child_logs(d, chat_id)
    for f in files + kids:
        f.replace(bin_ / f.name)
    CHATS.pop(chat_id, None)
    for f in kids:
        CHATS.pop(f.stem.rsplit("_", 1)[-1], None)
    return str((bin_ / files[0].name).relative_to(Path(p["path"])))


def move_chat(chat_id, target_id):
    """일반 대화를 과제로 옮긴다. 대화 기록(그 대화가 일을 맡긴 작업자 대화 포함)과, 그 대화에서 만든 결과 파일과 붙인 파일을
    과제 폴더의 같은 자리로 옮긴다(같은 이름이 있으면 _2를 붙인다). 에이전트 세션은 작업 폴더에 묶여 있으므로, 옮긴 대화를 다시 열 때
    세션을 불러오지 못하면 앞의 대화를 글로 넘겨 새 세션에서 이어 간다."""
    src = next((x for x in load_projects() if x.get("kind") == "chats"), None)
    dst = project_by_id(target_id)
    if not src or not re.fullmatch(r"\w+", str(chat_id or "")):
        raise ValueError("옮길 대화를 찾지 못했습니다")
    if not dst or dst.get("kind") == "chats":
        raise ValueError("옮길 과제를 찾지 못했습니다")
    c = CHATS.get(chat_id)
    if c and c.status in ("working", "waiting", "starting", "auth"):
        raise ValueError("에이전트가 일하는 중입니다. 끝난 뒤에 옮기세요")
    d = Path(src["path"]) / STATE / "chats"
    logs = list(d.glob(f"*_{chat_id}.jsonl"))
    if not logs:
        raise ValueError("대화 기록을 찾지 못했습니다")
    opened = next((e for e in read_log(logs[0]) if e.get("kind") == "opened"), {})
    if dst["grade"] == "비공개" and CFG["agents"].get(opened.get("agent") or "", {}).get("external"):
        raise ValueError(f"외부 모델과 나눈 대화는 '{GRADE_KO['비공개']}' 과제로 옮길 수 없습니다")
    if c and c.status != "closed":
        c.close()
        time.sleep(0.3)   # 끄면서 남기는 마지막 줄까지 기록에 쓰인 뒤에 옮긴다
    kids = child_logs(d, chat_id)
    root_s, root_d = Path(src["path"]), Path(dst["path"])
    rels = []
    for f in logs[:1] + kids:   # 이 대화와 작업자가 만든 파일, 사람이 붙인 파일
        for e in read_log(f):
            if e.get("kind") == "artifacts":
                rels += [x.get("path") for x in e.get("files") or [] if isinstance(x, dict)]
            elif e.get("kind") == "user":
                rels += [x if isinstance(x, str) else (x or {}).get("path") for x in (e.get("meta") or {}).get("files") or []]
    renamed, moved = {}, []
    for rel in dict.fromkeys(r for r in rels if r):
        a = (root_s / rel).resolve()
        if root_s.resolve() not in a.parents or not a.is_file() or STATE in a.relative_to(root_s.resolve()).parts:
            continue
        b, n = root_d / rel, 2
        while b.exists():
            b = (root_d / rel).with_name(f"{Path(rel).stem}_{n}{Path(rel).suffix}")
            n += 1
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(a), str(b))
        new = b.relative_to(root_d).as_posix()
        moved.append(new)
        if new != Path(rel).as_posix():
            renamed[rel] = new
    out_dir = root_d / STATE / "chats"
    out_dir.mkdir(parents=True, exist_ok=True)

    def fix(e):   # 과제 id와 바뀐 파일 이름을 고쳐 적는다
        if "project" in e:
            e["project"] = dst["id"]
        if e.get("kind") == "artifacts":
            for x in e.get("files") or []:
                if isinstance(x, dict) and x.get("path") in renamed:
                    x["path"] = renamed[x["path"]]
        if e.get("kind") == "user" and (e.get("meta") or {}).get("files"):
            e["meta"]["files"] = [renamed.get(x, x) if isinstance(x, str) else x for x in e["meta"]["files"]]
        return e
    for f in logs[:1] + kids:
        lines = []
        for l in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                lines.append(json.dumps(fix(json.loads(l)), ensure_ascii=False))
            except json.JSONDecodeError:
                lines.append(l)
        target = out_dir / f.name
        if target.exists():
            raise ValueError("같은 이름의 대화 기록이 과제에 이미 있습니다")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        f.unlink()
        CHATS.pop(f.stem.rsplit("_", 1)[-1], None)
    try:   # 일반 대화에서 한 조회는 과제의 조회 기록에 없으므로, 옮길 때 넣어 같은 과제의 다른 대화도 대조에 쓰게 한다
        calls, _, _ = _collect_calls(read_log(out_dir / logs[0].name), _known_servers())
        save_lookups(dst, chat_id, opened.get("title") or "", calls)
    except Exception as e:  # noqa: BLE001
        log(f"옮긴 대화의 조회를 과제 기록에 넣지 못했습니다: {e}")
    return {"project": dst["id"], "file": logs[0].name, "moved": moved}


def trashed_chats(p):
    """지운 대화 목록(최근에 지운 것부터)."""
    d = Path(p["path"]) / STATE / "chats" / TRASH_DIR
    if not d.is_dir():
        return []
    out = []
    for f in sorted(d.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)[:100]:
        evs = read_log(f)
        users = [e for e in evs if e.get("kind") == "user"]
        opened = next((e for e in evs if e.get("kind") == "opened"), {})
        first = strip_head(users[0].get("text", "")).strip().splitlines() if users else []
        out.append({"file": f.name, "agent": (opened.get("agent") or f.stem.split("_")[1]), "turns": len(users),
                    "first": (first[0] if first else "이름 없는 대화")[:80],
                    "last": time.strftime("%m-%d %H:%M", time.localtime(evs[-1].get("t", f.stat().st_mtime) if evs else f.stat().st_mtime))})
    return out


def restore_chat(project_id, name):
    """지운 대화를 다시 목록으로 되돌린다."""
    p = project_by_id(project_id)
    if not p or not re.fullmatch(r"[\w-]+\.jsonl", str(name or "")):
        raise ValueError("대화를 찾지 못했습니다")
    d = Path(p["path"]) / STATE / "chats"
    src = d / TRASH_DIR / name
    if not src.is_file():
        raise ValueError("지운 대화에 그런 기록이 없습니다")
    if (d / name).exists():
        raise ValueError("같은 이름의 대화 기록이 이미 있습니다")
    src.replace(d / name)
    for k in child_logs(d / TRASH_DIR, Path(name).stem.rsplit("_", 1)[-1]):   # 메인과 함께 지운 작업자 대화도 되돌린다
        if not (d / k.name).exists():
            k.replace(d / k.name)
    return {"ok": True, "file": name}


def purge_chat(project_id, name):
    """지운 대화를 완전히 지운다. 지운 대화 폴더의 기록 파일과, 그 대화와 함께 지운 작업자 대화의 기록을 지운다.
    대화에서 만든 결과 파일과 붙인 파일은 과제 폴더에 그대로 둔다."""
    p = project_by_id(project_id)
    if not p or not re.fullmatch(r"[\w-]+\.jsonl", str(name or "")):
        raise ValueError("대화를 찾지 못했습니다")
    bin_ = Path(p["path"]) / STATE / "chats" / TRASH_DIR
    src = bin_ / name
    if not src.is_file():
        raise ValueError("지운 대화에 그런 기록이 없습니다")
    kids = child_logs(bin_, src.stem.rsplit("_", 1)[-1])
    for f in [src] + kids:
        f.unlink()
    return {"ok": True, "removed": 1 + len(kids)}


def trash_many(fn, project_id, names):
    """지운 대화 여러 개를 한꺼번에 되살리거나(restore_chat) 완전히 지운다(purge_chat). 하나가 안 되어도 나머지는 하고, 안 된 것은 이유와 함께 알린다."""
    done, failed = [], []
    for n in names if isinstance(names, list) else []:
        try:
            fn(project_id, n)
            done.append(n)
        except (ValueError, OSError) as e:
            failed.append({"file": str(n), "error": str(e)})
    return {"ok": not failed, "done": done, "failed": failed}


def reopen_chat(project_id, name):
    p = project_by_id(project_id)
    if not p:
        raise ValueError("과제를 찾지 못했습니다")
    if not re.fullmatch(r"[\w-]+\.jsonl", name or ""):
        raise ValueError("기록 파일 이름이 올바르지 않습니다")
    f = Path(p["path"]) / STATE / "chats" / name
    cid = f.stem.rsplit("_", 1)[-1]
    if cid in CHATS and CHATS[cid].status != "closed":
        return CHATS[cid]
    c = chat_from_log(p, f, read_log(f))
    if not c:
        raise ValueError(f"이 대화는 다시 열 수 없습니다(시작하지 못했거나 '{GRADE_KO['비공개']}' 과제의 외부 에이전트입니다)")
    CHATS[c.id] = c
    c.emit("status", status="suspended", detail="")   # 다시 연 대화는 다음에 이 앱을 켤 때도 돌아온다
    return c


def clean_setup(p, setup):
    """새 대화 창에서 받은 제목·역할·참고 폴더를 고른다."""
    setup = setup or {}
    title = " ".join(str(setup.get("title") or "").split())[:60]
    roles = {k: v for k, v in (setup.get("roles") or {}).items() if k in ROLE_KO and v in CFG["agents"]}
    if p["grade"] == "비공개" and any(CFG["agents"][v].get("external") for v in roles.values()):
        raise ValueError(local_only_error())
    opts = {}
    for k, vals in (setup.get("role_opts") or {}).items():
        if k in ROLE_KO and isinstance(vals, dict):
            opts[k] = {cid: v for cid, v in vals.items() if v not in (None, "")}
    refs = []
    for r in setup.get("refs") or []:
        rp = Path(str(r)).expanduser()
        if not rp.is_absolute() or not rp.is_dir():
            raise ValueError(f"참고 폴더를 찾지 못했습니다: {r}")
        if rp.resolve() == Path(p["path"]).resolve() or Path(p["path"]).resolve() in rp.resolve().parents:
            raise ValueError("과제 폴더 안의 폴더는 참고 폴더로 넣지 않아도 됩니다")
        if str(rp) not in refs:
            refs.append(str(rp))
    return title, roles, opts, refs


def open_chat(project_id, agent_id, role="main", parent=None, setup=None):
    p = project_by_id(project_id)
    if not p:
        raise ValueError("과제를 찾지 못했습니다")
    agent_id = (agent_id)
    if agent_id not in CFG["agents"]:
        raise ValueError("알 수 없는 에이전트입니다")
    if p["grade"] == "비공개" and CFG["agents"][agent_id].get("external"):
        raise ValueError(local_only_error())
    if not agent_command(agent_id):
        spec = CFG["agents"][agent_id]
        raise ValueError(spec.get("install") or f"{spec['name']} 실행 파일({spec['cmd'][0]})을 찾지 못했습니다")
    chat = Chat(p, agent_id, role=role, parent=parent)
    owner = CHATS.get(parent) if parent else None
    if setup is not None and chat.role == "main":   # 새 대화 창에서 정한 제목·역할·참고 폴더
        title, roles, opts, refs = clean_setup(p, setup)
        roles = {**project_roles(p), **roles, "main": agent_id}
        given = set(opts)
        for k in ROLE_KO:   # 고르지 않은 역할은 과제에서 마지막에 쓴 설정을 그대로 가져온다
            if k not in given:
                opts[k] = role_opts_of(p, k, roles[k])
        chat.team = {"roles": roles, "role_opts": opts}
        chat.refs = refs
        if title:
            chat.title, chat.custom_title = title, True
        try:   # 다음 새 대화 창의 기본값으로 남긴다(못 남겨도 대화는 연다)
            set_project_roles(project_id, roles, {k: {**{cid: None for cid in role_opts_of(p, k, roles[k])}, **opts[k]} for k in given})
        except ValueError:
            pass
        remember_refs(project_id, refs)
    elif owner:
        chat.refs = list(owner.refs)   # 작업자 대화는 메인의 참고 폴더를 같이 쓴다
    chat.role_choices = chat.team_opts(chat.role, agent_id) if chat.role != "main" or chat.team else role_opts_of(p, chat.role, agent_id)
    if chat.role != "main":
        chat.title = f"{CFG['agents'][agent_id]['name']} · {ROLE_KO[chat.role]}"
    if not chat.custom_title:
        same = [c for c in CHATS.values() if c.project["id"] == project_id and c.agent_id == agent_id and c.role == chat.role
                and c.status != "closed" and not c.custom_title]
        if same:
            chat.title = f"{chat.title} {len(same) + 1}"
    CHATS[chat.id] = chat
    chat.emit("opened", agent=agent_id, title=chat.title, role=chat.role, parent=parent, custom=chat.custom_title,
              team=chat.team, refs=chat.refs)

    def boot():
        try:
            chat.start()
            if chat.status == "closed":   # 켜는 동안 사람이 닫았으면 마저 끈다
                chat.stop()
        except Exception as e:  # noqa: BLE001
            if chat.status == "closed":
                chat.stop()
                return
            time.sleep(0.3)
            tail = chat.stderr_tail()
            chat.emit("error", text=f"시작하지 못했습니다: {e}" + (f" · 에이전트 오류 출력: {tail}" if tail else ""))
            chat.set_status("exited", "")
    threading.Thread(target=boot, daemon=True).start()
    return chat


def talk_log(project, head, body):
    en = project.get("lang") == "en"
    talk = Path(project["path"]) / STATE / NAMES["talk"]
    first = "" if talk.exists() else ("# Conversation log\n\nText passed between chats, in order.\n" if en
                                      else "# 대화기록\n\n대화 사이에 넘긴 글을 순서대로 남긴다.\n")
    with open(talk, "a", encoding="utf-8") as f:
        f.write(f"{first}\n## {now_iso()} · {head}\n\n{body.strip()}\n")


LATE_KINDS = {"agent_message_chunk", "agent_thought_chunk", "tool_call", "tool_call_update", "plan"}


def _is_compact(u):
    """에이전트가 대화를 요약해 줄이는 도구 호출인가(Claude Code는 쉬는 동안에도 저절로 한다)."""
    meta = ((u.get("_meta") or {}).get("claudeCode") or {}) if isinstance(u.get("_meta"), dict) else {}
    return meta.get("toolName") == "compact" or str(u.get("title") or "") == "Compact conversation"
# 도구가 일을 하위 에이전트(백그라운드)에 넘기고 먼저 끝났다는 알림(예: Claude의 Workflow·Task·Bash 백그라운드 실행)
BG_RE = re.compile(r"(launched|running|started) in (the )?background|async agent launched", re.I)


def tool_text(u):
    """도구 소식에 든 글(결과 내용과 원래 출력)."""
    out = []
    for c in u.get("content") or []:
        if isinstance(c, dict) and isinstance(c.get("content"), dict):
            out.append(str(c["content"].get("text", "")))
    if u.get("rawOutput") is not None:
        out.append(str(u["rawOutput"])[:2000])
    return "\n".join(out)
RELAY = {}    # 맡긴 일 하나 = 보낸 대화, 받은 대화, 답
TOKENS = {}   # 대화 연결 도구의 열쇠 → 대화 ID


def deliver(src, dst, text, note="", by_agent=False):
    """src 대화의 글을 dst 대화에 보낸다. 사람이 '전달'을 누를 때와 에이전트가 맡길 때 함께 쓴다."""
    if src.project["id"] != dst.project["id"]:
        raise ValueError("같은 과제 안의 대화에만 보낼 수 있습니다")
    if src.id == dst.id:
        raise ValueError("자기 자신에게는 보낼 수 없습니다")
    if src.project["grade"] == "비공개" and CFG["agents"][dst.agent_id].get("external"):
        raise ValueError(f"'{GRADE_KO['비공개']}' 과제의 글은 외부 에이전트로 보낼 수 없습니다")
    if dst.status not in ("idle", "suspended", "background"):
        raise ValueError(f"{dst.title} 대화가 일하는 중이라 지금은 보낼 수 없습니다")
    head = f"[{src.title}에서 {'맡긴 일' if by_agent else '넘어온 글'}]"
    body = head + "\n" + (f"요청: {note}\n\n" if note else "\n") + text
    mid = uuid.uuid4().hex[:6]
    RELAY[mid] = {"from": src.id, "to": dst.id, "from_title": src.title, "to_title": dst.title, "by_agent": by_agent,
                  "status": "pending", "reply": "", "ev": threading.Event()}
    talk_log(src.project, f"{src.title} → {dst.title}" + (" (에이전트가 맡김)" if by_agent else ""),
             (f"요청: {note}\n\n" if note else "") + text)
    try:
        dst.prompt(body, meta={"from": src.title, "from_chat": src.id, "note": note, "msg_id": mid, "by_agent": by_agent})
    except Exception:
        RELAY.pop(mid, None)
        raise
    return mid


ROLE_GUIDE = {
    "worker": ("[내부 작업 안내]\n맡긴 일만 처리한다. 결과는 요청에 적힌 파일 이름과 형식으로 저장하고, 답에는 처리한 건수, 만든 파일, "
               "처리하지 못했거나 확인이 필요한 항목을 적는다. 작업기록은 맡긴 대화가 남기므로 따로 남기지 않는다."),
    "review": ("[검토 안내]\n검토 요청이다. 파일은 읽기만 하고 고치지 않는다. 결과물을 사람의 원래 요청에 비추어 확인하고, "
               "지적은 「반드시 고칠 것」과 「참고」로 나누어 답한다. 고칠 것이 없으면 없다고 답한다. 작업기록은 남기지 않는다."),
}


def deliver_when_ready(src, dst, text, note="", role=None, fresh=False):
    """작업자 대화가 켜질 때까지 기다렸다가 일을 맡긴다. 그동안 맡긴 쪽은 get_reply로 답을 기다린다."""
    body = f"[{src.title}에서 맡긴 일]\n" + (f"요청: {note}\n\n" if note else "\n") + text + ("\n\n" + ROLE_GUIDE[role] if role in ROLE_GUIDE else "")
    mid = uuid.uuid4().hex[:6]
    RELAY[mid] = {"from": src.id, "to": dst.id, "from_title": src.title, "to_title": dst.title, "by_agent": True,
                  "status": "pending", "reply": "", "ev": threading.Event()}
    talk_log(src.project, f"{src.title} → {dst.title} (에이전트가 맡김)", (f"요청: {note}\n\n" if note else "") + text)

    def run():
        end = time.time() + float(CFG.get("worker_start_wait", 300))
        while dst.status in ("starting", "auth") and time.time() < end and RELAY[mid]["status"] == "pending":   # 처음 켜는 중이거나 로그인을 기다리는 중
            time.sleep(0.3)
        if RELAY[mid]["status"] != "pending":   # 기다리는 동안 사람이 멈췄다
            return
        if dst.status not in ("idle", "suspended", "background"):
            why = ("로그인을 기다리고 있습니다. 사람에게 그 대화에서 로그인해 달라고 하세요" if dst.status == "auth"
                   else f"켜지지 않았습니다(지금 {STATUS_KO.get(dst.status, dst.status)})")
            relay_done(dst, mid, f"{dst.title} 대화가 {why}", ok=False)
            return
        try:
            if fresh:
                dst.reset_session("새 검토를 시작했습니다. 앞의 검토 내용은 넘기지 않습니다")
            if RELAY[mid]["status"] != "pending":   # 넘기기 직전에 한 번 더 확인한다
                return
            dst.prompt(body, meta={"from": src.title, "from_chat": src.id, "note": note, "msg_id": mid, "by_agent": True, "role": role})
        except Exception as e:  # noqa: BLE001
            relay_done(dst, mid, f"{dst.title} 대화에 일을 맡기지 못했습니다: {e}", ok=False)
    threading.Thread(target=run, daemon=True).start()
    return mid


TOUCH = {}         # (과제 ID, 파일) → (마지막으로 고친 대화 ID, 시각)
TOUCH_SEEN = set()


def note_touch(chat, path):
    """대화가 파일을 고쳤다고 적는다. 다른 메인(과 그 작업자)이 최근에 같은 파일을 고쳤으면 두 대화에 알린다."""
    try:
        root = Path(chat.project["path"]).resolve()
        f = Path(path)
        rel = (f if f.is_absolute() else root / f).resolve().relative_to(root).as_posix()
    except (ValueError, OSError):
        return
    if rel.startswith(STATE + "/") or rel in SKIP_FILES:
        return
    key, now = (chat.project["id"], rel), time.time()
    prev = TOUCH.get(key)
    TOUCH[key] = (chat.id, now)
    other = CHATS.get(prev[0]) if prev and prev[0] != chat.id else None
    if not other or other.status == "closed" or other.family() == chat.family():
        return
    if now - prev[1] > float(CFG.get("touch_window", 600)) and other.status not in ("working", "waiting", "starting"):
        return
    seen = (key, frozenset((chat.id, other.id)))
    if seen in TOUCH_SEEN:
        return
    TOUCH_SEEN.add(seen)
    for a, b in ((chat, other), (other, chat)):   # 작업자 대화가 고쳤으면 그 메인에게 알린다(사람이 보는 대화)
        target = CHATS.get(a.family()) or a
        target.emit("conflict", path=rel, other=b.title, other_id=b.id, by="" if target is a else a.title)


def relay_done(dst, mid, reply, ok=True):
    m = RELAY.get(mid or "")
    if not m or m["status"] != "pending":
        return
    m["status"], m["reply"] = ("done" if ok else "error"), reply
    m["ev"].set()
    if m["by_agent"]:
        talk_log(dst.project, f"{dst.title} → {m['from_title']} (답)", reply)
        dst.emit("relay_reply", to=m["from_title"])


def forward(src_id, dst_id, text, note=""):
    src, dst = CHATS.get(src_id), CHATS.get(dst_id)
    if not src or not dst:
        raise ValueError("대화를 찾지 못했습니다")
    deliver(src, dst, text, note)
    return True


# ------------------------------------------------------------------------------------------ 대화끼리 일 주고받기(대화 연결 도구)
STATUS_KO = {"auth": "로그인 기다리는 중", "idle": "대기 중", "working": "일하는 중", "waiting": "사람의 허락을 기다리는 중", "starting": "켜는 중",
             "background": "하위 에이전트 작업 중",
             "suspended": "꺼져 있음(일을 맡기면 다시 켬)", "exited": "멈춤"}
CHAT_INSTRUCTIONS = (f"{APP} 과제의 다른 대화와 일을 주고받는 연결이다. 같은 과제의 다른 에이전트에게 일을 맡길 때는 이 도구를 쓰고, "
                     "opencode, codex, claude, agy 같은 에이전트 프로그램을 명령으로 직접 실행하지 않는다. "
                     "다른 대화가 맡긴 일을 처리하는 중에는 그 일을 또 다른 대화에 넘기지 않는다. "
                     "일을 맡긴 뒤에는 답이 올 때까지 같은 일을 따로 하지 않고, 받는 대화가 만들거나 고치는 파일을 열거나 시험하지 않는다. "
                     "다만 검토를 맡긴 동안에는 같은 결과 파일을 스스로 점검해도 된다(검토가 끝날 때까지 결과 파일은 고치지 않는다). "
                     "답을 받은 뒤에 마지막 파일을 확인하고, 그다음에 작업기록을 적는다. "
                     "작업기록은 add_worklog 도구로 남기고 작업기록 파일(worklog.md)을 직접 고치지 않는다(여러 대화가 함께 고치면 앞의 기록이 지워질 수 있다). "
                     "같은 과제의 다른 메인 대화가 만든 파일은 읽기만 하고, 고쳐야 하면 새 이름으로 저장한다. "
                     f"다른 대화의 진행 상황을 알려고 {STATE} 폴더의 파일을 읽지 않는다. "
                     "답에서 표, 그래프, 핵심 수치를 화면으로 보이면 이해가 쉬울 때는 chat_view_guide 도구로 문법을 받아 "
                     "```openui-lang 블록을 답에 넣는다. 사람이 보관할 결과는 지금처럼 결과 폴더의 파일로 만든다.")
CHAT_TOOLS = [
    {"name": "list_chats", "description": f"같은 {APP} 과제에 열려 있는 다른 대화(에이전트)의 이름과 상태를 본다. 다른 대화에 일을 맡기기 전에 쓴다.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "send_to_chat",
     "description": (f"같은 {APP} 과제의 다른 대화에 일을 맡기고 답을 기다린다. 받는 대화의 화면에 맡긴 일로 보이고, 주고받은 글은 과제의 대화기록에 남는다. "
                     "다른 에이전트 프로그램을 명령으로 직접 실행하지 말고 이 도구를 쓴다. 답이 wait_seconds 안에 오지 않으면 message_id를 알려 주므로 get_reply로 이어서 기다린다."),
     "inputSchema": {"type": "object", "properties": {
         "chat": {"type": "string", "description": "받을 대화의 이름(예: Codex) 또는 ID"},
         "request": {"type": "string", "description": "맡길 일. 받는 쪽이 이 글만 보고 일할 수 있게 쓴다"},
         "note": {"type": "string", "description": "맡기는 일의 한 줄 요약(선택)"},
         "wait_seconds": {"type": "integer", "description": "답을 기다릴 시간(초). 최대 50, 기본 40"}},
         "required": ["chat", "request"]}},
    {"name": "get_reply", "description": ("send_to_chat이나 ask_role로 맡긴 일의 답을 기다려 받는다. 답이 오기 전에는 맡긴 일을 따로 하거나 "
                                          "받는 대화가 고치는 파일을 열거나 시험하지 말고, 이 도구로 계속 기다린다."),
     "inputSchema": {"type": "object", "properties": {
         "message_id": {"type": "string", "description": "send_to_chat이나 ask_role이 알려 준 message_id"},
         "wait_seconds": {"type": "integer", "description": "기다릴 시간(초). 최대 50, 기본 40"}},
         "required": ["message_id"]}},
    {"name": "chat_view_guide", "description": (f"답 안에 표, 그래프, 핵심 수치, 다음 질문 단추를 보고서 모양의 화면으로 그려 보일 때 쓰는 문법(openui-lang)을 받는다. "
                                                "그린 화면은 답의 ```openui-lang 블록에 쓰고, {APP} 대화가 그 블록을 화면으로 그린다(그림·표 번호, 단위, 주, 출처를 붙인다). "
                                                "처음 쓰기 전에 한 번 받으면 되고, 블록 밖은 평소처럼 마크다운으로 쓴다."),
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "add_worklog", "description": ("과제의 작업기록 파일(worklog.md) 표 맨 아래에 한 줄을 덧붙인다. 그 파일을 직접 고치지 말고 이 도구를 쓴다. "
                                            f"날짜·시각과 작업자(에이전트와 모델 이름)는 {APP}가 채운다."),
     "inputSchema": {"type": "object", "properties": {
         "did": {"type": "string", "description": "한 일(한 줄)"},
         "files": {"type": "string", "description": "만든 파일. 여러 개면 쉼표로 구분한다. 없으면 비워 둔다"}},
         "required": ["did"]}},
]


def local_kind(a):
    """밖으로 나가지 않는 모델을 소개할 때 붙이는 말. 이름과 같으면 붙이지 않는다."""
    kind = CFG["labels"].get("local_kind") or ""
    return "" if a.get("external") or not kind or kind == a["name"] else kind


def agent_label(agent_id):
    a = CFG["agents"][agent_id]
    return a["name"] + (f"({local_kind(a)})" if local_kind(a) else "")


def chat_tools(chat):
    """대화마다 줄 도구 목록. 메인에게는 과제 역할에 맞춘 ask_role을 더한다."""
    tools = list(CHAT_TOOLS)
    if chat.role == "main" and load_memory()["enabled"]:
        tools += MEMORY_TOOLS
    if chat.role == "main":
        r = chat.team_roles()
        tools.insert(2, {"name": "ask_role", "description": (
            f"이 과제에서 역할을 정해 둔 작업자 대화에 일을 맡기고 답을 기다린다. 과제 설정에 따라 role=\"내부 작업\"을 맡는 모델은 "
            f"{agent_label(r['worker'])}, role=\"검토\"를 맡는 모델은 {agent_label(r['review'])}이다. 작업자 대화가 없으면 {APP}가 열어 준다. "
            "검토는 맡길 때마다 앞의 검토를 넘기지 않고 새로 시작한다. 답이 wait_seconds 안에 오지 않으면 message_id를 알려 주므로 get_reply로 이어서 기다린다. "
            "검토를 맡길 때는 wait_seconds를 5로 주어 바로 돌아온 뒤 스스로 점검하고, 점검을 마치면 get_reply로 검토 답을 받는다. "
            f"설치된 내 도구(스킬): 내부 작업에는 {', '.join(tools_of(r['worker'])) or '없음'}, 검토에는 {', '.join(tools_of(r['review'])) or '없음'}. "
            "필요한 도구가 작업자에게 없으면 그 일은 맡기지 말고 직접 하거나 사람에게 알린다."),
            "inputSchema": {"type": "object", "properties": {
                "role": {"type": "string", "enum": ["내부 작업", "검토"], "description": "맡길 역할"},
                "request": {"type": "string", "description": "맡길 일. 받는 쪽이 이 글만 보고 일할 수 있게 입력 파일, 출력 파일의 이름과 형식, 확인 방법을 적는다. 검토는 사람의 원래 요청과 결과 파일의 경로만 적는다"},
                "note": {"type": "string", "description": "맡기는 일의 한 줄 요약(선택)"},
                "wait_seconds": {"type": "integer", "description": "답을 기다릴 시간(초). 최대 50, 기본 40"}},
                "required": ["role", "request"]}})
    return tools


def memory_note(chat):
    """기억 쓰기가 켜져 있으면, 기억해 달라는 요청을 에이전트 자체의 기억 파일이 아니라 remember 도구로 남기게 한다."""
    if chat is None or chat.role != "main" or not load_memory()["enabled"]:
        return ""
    return (" 사용자가 앞으로도 지켜 달라고 하거나 기억해 달라고 하면 remember 도구로 사용자의 기억에 남긴다. "
            "에이전트 자체의 기억 파일이나 다른 파일에 따로 적지 않는다. 기억을 고치거나 지워 달라고 하면 update_memory, forget 도구를 쓴다.")


def chat_instructions(chat):
    text = CHAT_INSTRUCTIONS + memory_note(chat)
    if chat.project.get("kind") == "chats":
        text += (" 이 대화는 과제 밖의 일반 대화다. 과제 목적 파일 없이 사람의 질문에 바로 답한다. "
                 "이 폴더는 여러 일반 대화가 함께 쓰므로 다른 대화가 만든 파일은 고치지 않고, 작업기록(add_worklog)은 남기지 않는다.")
    if chat.project.get("kind") != "chats":
        text += (" 자료를 조회해 결과 파일(보고서, HTML 등)을 만들면 표와 그림마다 보고서처럼 아래에 출처 줄(자료 이름, 통계표 번호, 조회 날짜)을 적고, "
                 "직접 계산한 값은 무엇을 어떻게 계산했는지 주에 밝힌다.")
        text += (f" 과제 폴더에 {DEFS_NAME}(자료 정의)가 있으면 쓰는 자료와 버전, 용어, 단위와 표기는 그 파일을 따르고, "
                 "정의와 다르게 조회하거나 계산해야 하면 답에서 밝힌다. 자료 정의는 사람이 정한다. 사람이 고쳐 달라고 할 때만 고치고, "
                 "그때 「쓰는 자료와 버전」의 자료는 그 아래 표(머리 줄 「| 자료 | 버전 | 표 |」, 영어 과제는 「| Data | Version | Tables |」)에 한 줄씩 적는다. 답에 맞추려고 스스로 고치지 않는다.")
    if chat.refs:
        text += (" 참고 폴더: " + ", ".join(chat.refs) + ". 참고 폴더의 파일은 읽기만 하고 고치거나 지우지 않는다. "
                 "만든 결과는 과제 폴더에 저장한다.")
    if chat.role != "main":
        return text + " 이 대화는 메인 대화가 연 작업자 대화다. 맡은 일만 처리해 답하고, 작업기록은 남기지 않는다."
    r = chat.team_roles()
    desc = lambda a: (CFG["agents"][a]["name"] + "(" + (local_kind(CFG["agents"][a]) + ", " if local_kind(CFG["agents"][a]) else "")
                      + "설치된 내 도구: " + (", ".join(tools_of(a)) or "없음") + ")")
    wa = CFG["agents"][r["worker"]]
    extra = f"과 {CFG['labels']['local_kind']}이 필요한 작업" if not wa.get("external") and CFG["labels"].get("local_kind") else ""
    return text + (f" 이 과제에서 내부 작업을 맡는 모델은 {desc(r['worker'])}, 검토를 맡는 모델은 {desc(r['review'])}이다. "
                   "필요한 도구가 작업자에게 없으면 그 일은 맡기지 말고 직접 하거나 사람에게 알린다. "
                   f"양이 많은 반복 작업(수백 건 이상의 분류, 태깅, 요약 등){extra}은 ask_role(role=\"내부 작업\")로 맡긴다. "
                   "맡길 때는 입력 파일, 출력 파일의 이름과 형식, 확인 방법을 함께 적고, 받은 결과는 건수와 표본을 확인한 뒤 쓴다. "
                   "결과 파일을 만드는 작업은 마무리하기 전에 ask_role(role=\"검토\", wait_seconds=5)로 한 번 검토를 맡긴다. "
                   "검토 요청에는 사람의 원래 요청과 결과 파일의 경로만 적고, 작업 과정이나 자신의 판단은 적지 않는다. "
                   "검토가 진행되는 동안 같은 결과 파일을 스스로 점검한다. 이때 결과 파일은 고치지 않는다. "
                   "스스로 점검을 마치면 get_reply로 검토 답을 받고, 두 점검의 「반드시 고칠 것」을 합쳐 반영한다. "
                   "두 점검의 판단이 다른 곳은 어느 쪽을 따랐는지, 반영하지 않은 것은 무엇인지 사람에게 알린다. "
                   "짧은 질문이나 간단한 작업은 맡기지 않고 직접 한다.")


def chat_server_entry(chat):
    TOKENS.pop(chat.token, None)
    chat.token = uuid.uuid4().hex
    TOKENS[chat.token] = chat.id
    return {"type": "http", "name": CHAT_TOOL, "url": f"http://127.0.0.1:{int(CFG['port'])}/mcp",
            "headers": [{"name": "Authorization", "value": f"Bearer {chat.token}"}]}


# ------------------------------------------------------------------------------------------ 설정 목록 미리 받기
class _OptionProbe(Chat):
    """대화 없이 설정 목록만 읽어 저장하는 데 쓰는 껍데기(Chat의 읽기·저장 방식을 그대로 쓴다)."""
    def __init__(self, agent_id):   # noqa: D107  Chat의 초기화는 하지 않는다
        self.agent_id, self.options, self.choices, self._opts_key = agent_id, [], {}, None

    def emit(self, kind, **data):
        pass


PROBING = set()
PROBE_LOCK = threading.Lock()


def probe_options(agent_id):
    """새 대화 창에 모델·추론 수준·모드를 보이려고, 설정 목록을 받은 적 없는 에이전트를 잠깐 켜서 목록만 받는다.
    대화는 하지 않으므로 사용량을 쓰지 않는다. 받으면 화면에 알린다."""
    with PROBE_LOCK:
        if agent_id in PROBING or load_agent_options().get(agent_id):
            return
        cmd = agent_command(agent_id)
        if not cmd or login_info(agent_id).get("signed_in") is False:
            return
        if agent_id == "local" and not (CFG["local_model"].get("base_url") and CFG["local_model"].get("model")):
            return
        PROBING.add(agent_id)

    def run():
        proc, got = None, queue.Queue()
        try:
            d = ROOT / "runtime" / "probe"
            d.mkdir(parents=True, exist_ok=True)
            if agent_id == "local":
                write_agent_configs(d)
            proc = subprocess.Popen(launch_args(cmd), cwd=str(d), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env=agent_env(agent_id), creationflags=HIDE)

            def reader():
                for raw in proc.stdout:
                    try:
                        got.put(json.loads(raw))
                    except ValueError:
                        pass
            threading.Thread(target=reader, daemon=True).start()

            def call(rid, method, params, timeout):
                proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n").encode("utf-8"))
                proc.stdin.flush()
                end = time.time() + timeout
                while time.time() < end:
                    try:
                        m = got.get(timeout=1)
                    except queue.Empty:
                        continue
                    if m.get("id") == rid and "method" not in m:
                        return m.get("result")
                return None
            call(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
                                   "clientInfo": {"name": APP, "version": "1.0"}}, 120)
            res = call(2, "session/new", {"cwd": str(d.resolve()), "mcpServers": []}, 120)
            if res:
                pr = _OptionProbe(agent_id)
                pr._read_options(res)
                opts = load_agent_options().get(agent_id)
                if opts:
                    BUS.emit({"kind": "agent_options", "agent": agent_id, "options": opts, "t": time.time()})
                    log(f"{CFG['agents'][agent_id]['name']}의 설정 목록을 받았습니다(모델·추론 수준·모드)")
        except Exception as e:  # noqa: BLE001
            log(f"{agent_id} 설정 목록을 미리 받지 못했습니다: {e}")
        finally:
            if proc and proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
            with PROBE_LOCK:
                PROBING.discard(agent_id)
    threading.Thread(target=run, daemon=True).start()


def stdio_bridge(s):
    auth = next((h["value"] for h in s.get("headers", []) if h.get("name", "").lower() == "authorization"), "")
    other = {h["name"]: h["value"] for h in s.get("headers", []) if h.get("name", "").lower() != "authorization"}
    args = ["--bridge", s["url"]] if FROZEN else [str(RES / "saia_bridge.py"), s["url"]]
    return {"name": s["name"], "command": sys.executable, "args": args,
            "env": [{"name": "SAIA_BRIDGE_AUTH", "value": auth}, {"name": "SAIA_BRIDGE_HEADERS", "value": json.dumps(other)},
                    {"name": "PYTHONIOENCODING", "value": "utf-8"}]}


def find_chat(caller, name):
    others = [c for c in CHATS.values() if c.project["id"] == caller.project["id"] and c.id != caller.id and c.status != "closed"
              and c.role == "main"]   # 작업자 대화는 그 메인이 ask_role로만 부른다
    key = str(name).strip().lower()
    for c in others:
        if c.id == str(name).strip() or c.title.lower() == key:
            return c
    cand = [c for c in others if key in (c.agent_id, CFG["agents"][c.agent_id]["name"].lower())]
    if len(cand) == 1:
        return cand[0]
    if cand:
        raise ValueError(f"'{name}' 대화가 여러 개입니다: " + ", ".join(c.title for c in cand) + ". 이름이나 ID로 하나를 고르세요")
    raise ValueError(f"'{name}' 대화를 찾지 못했습니다. list_chats로 이름을 확인하세요")


def tool_list_chats(caller):
    rows = []
    for c in CHATS.values():
        if c.project["id"] != caller.project["id"] or c.id == caller.id or c.status == "closed" or c.role != "main":
            continue
        blocked = caller.project["grade"] == "비공개" and CFG["agents"][c.agent_id].get("external")
        can = c.status in ("idle", "suspended", "background") and not blocked
        rows.append(f"- {c.title} (ID {c.id}): {STATUS_KO.get(c.status, c.status)}{'' if can else ' · 지금은 맡길 수 없음'}")
    if not rows:
        return "같은 과제에 열려 있는 다른 대화가 없습니다. 필요하면 사람에게 대화를 열어 달라고 하세요."
    return "같은 과제의 다른 대화:\n" + "\n".join(rows)


def tool_send(caller, args):
    if caller.turn_meta.get("by_agent"):
        raise ValueError("다른 대화가 맡긴 일을 처리하는 중에는 그 일을 또 다른 대화에 넘길 수 없습니다. 맡은 일은 직접 처리해 답하세요.")
    limit = int(CFG.get("relay_limit", 3))
    if caller.relay_count >= limit:
        raise ValueError(f"사람 질문 하나에 다른 대화에 맡길 수 있는 횟수({limit}번)를 다 썼습니다. 지금까지 받은 결과로 답하세요.")
    dst = find_chat(caller, args.get("chat", ""))
    request = str(args.get("request", "")).strip()
    if not request:
        raise ValueError("맡길 일(request)이 비어 있습니다")
    note = str(args.get("note", "")).strip()
    mid = deliver(caller, dst, request, note, by_agent=True)
    caller.relay_count += 1
    caller.emit("relay_sent", to=dst.title, to_id=dst.id, note=note, msg=mid)
    return wait_reply(mid, args.get("wait_seconds"))


def tool_ask_role(caller, args):
    if caller.role != "main":
        raise ValueError("작업자 대화는 다른 작업자를 부를 수 없습니다. 맡은 일은 직접 처리해 답하세요.")
    if caller.turn_meta.get("by_agent"):
        raise ValueError("다른 대화가 맡긴 일을 처리하는 중에는 그 일을 또 다른 대화에 넘길 수 없습니다. 맡은 일은 직접 처리해 답하세요.")
    role = ROLE_BY_NAME.get(str(args.get("role", "")).strip())
    if role not in ("worker", "review"):
        raise ValueError("role은 \"내부 작업\" 또는 \"검토\"입니다")
    ko, limit = ROLE_KO[role], int((CFG.get("role_limits") or {}).get(role, 3))
    if caller.role_count.get(role, 0) >= limit:
        raise ValueError(f"사람 질문 하나에 {ko} 대화에 맡길 수 있는 횟수({limit}번)를 다 썼습니다. 지금까지 받은 결과로 답하세요.")
    request = str(args.get("request", "")).strip()
    if not request:
        raise ValueError("맡길 일(request)이 비어 있습니다")
    note = str(args.get("note", "")).strip()
    agent = caller.team_roles()[role]
    child = next((c for c in CHATS.values() if c.parent == caller.id and c.role == role and c.agent_id == agent
                  and c.status not in ("closed", "exited")), None)
    if child and child.status == "auth":
        raise ValueError(f"{child.title} 대화가 로그인을 기다리고 있습니다. 사람에게 그 대화에서 로그인해 달라고 하세요.")
    if child and child.status not in ("idle", "suspended", "background"):
        raise ValueError(f"{child.title} 대화가 앞서 맡긴 일을 아직 하고 있습니다. get_reply로 앞의 답을 먼저 받으세요.")
    if not child:
        child = open_chat(caller.project["id"], agent, role=role, parent=caller.id)
    mid = deliver_when_ready(caller, child, request, note, role=role, fresh=(role == "review"))
    caller.role_count[role] = caller.role_count.get(role, 0) + 1
    caller.emit("relay_sent", to=child.title, to_id=child.id, role=role, note=note, msg=mid)
    return wait_reply(mid, args.get("wait_seconds"))


WORKLOG_LOCK = threading.Lock()


def tool_add_worklog(caller, args):
    """작업기록 파일에 한 줄을 덧붙인다. 여러 대화가 동시에 남겨도 이 앱이 한 줄씩 차례로 쓴다."""
    if caller.project.get("kind") == "chats":   # 일반 대화는 작업기록을 남기지 않는다(과제로 옮기면 그 과제의 규칙을 따른다)
        return ("General chats do not keep a work log. It starts once the chat is moved into a project." if caller.project.get("lang") == "en"
                else "일반 대화에서는 작업기록을 남기지 않습니다. 과제로 옮기면 그때부터 남깁니다.")
    clean = lambda x: " ".join(str(x or "").split()).replace("|", "/")
    did, files = clean(args.get("did")), clean(args.get("files")) or "-"
    if not did:
        raise ValueError("한 일(did)이 비어 있습니다")
    model = caller.model_name()
    who = CFG["agents"][caller.agent_id]["name"] + (f"({model})" if model else "")
    en = caller.project.get("lang") == "en"
    f = Path(caller.project["path"]) / NAMES["worklog"]
    row = f"| {time.strftime('%Y-%m-%d %H:%M')} | {who} | {did} | {files} |"
    with WORKLOG_LOCK:
        if not f.exists():
            f.write_text("# Work log\n\n| Date and time | Worker | What was done | Files made |\n|---|---|---|---|\n" if en else
                         "# 작업기록\n\n| 날짜·시각(KST) | 작업자 | 한 일 | 만든 파일 |\n|---|---|---|---|\n", encoding="utf-8")
        data = f.read_bytes()
        nl = b"\r\n" if b"\r\n" in data else b"\n"
        with open(f, "ab") as h:
            h.write((b"" if not data or data.endswith(b"\n") else nl) + row.encode("utf-8") + nl)
    return ("Added one line to the work log: " if en else "작업기록에 한 줄을 남겼습니다: ") + row


def wait_reply(mid, secs=None):
    m = RELAY.get(str(mid).strip())
    if not m:
        raise ValueError("그런 message_id가 없습니다")
    try:
        secs = max(1, min(int(secs or 40), 50))
    except (TypeError, ValueError):
        secs = 40
    m["ev"].wait(secs)
    if m["status"] == "done":
        return f"{m['to_title']} 대화의 답:\n\n{m['reply']}"
    if m["status"] == "error":
        raise ValueError(m["reply"])
    d = CHATS.get(m["to"])
    st = STATUS_KO.get(d.status, d.status) if d else "알 수 없음"
    return (f"{m['to_title']} 대화가 아직 답하지 않았습니다(지금 {st}). get_reply(message_id=\"{mid}\")로 이어서 기다리세요. "
            "그동안 맡긴 일을 따로 하거나 받는 대화가 고치는 파일을 열지 마세요. 답을 받은 뒤에 마지막 파일을 확인하세요.")


def mcp_handle(chat, m):
    rid, method, params = m.get("id"), m.get("method"), m.get("params") or {}
    if rid is None:
        return None   # 알림에는 답하지 않는다

    def ok(result):
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    if method == "initialize":
        return ok({"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}},
                   "serverInfo": {"name": CHAT_TOOL, "version": "1.0"}, "instructions": chat_instructions(chat)})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": chat_tools(chat)})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        try:
            if name == "list_chats":
                text = tool_list_chats(chat)
            elif name == "send_to_chat":
                text = tool_send(chat, args)
            elif name == "get_reply":
                text = wait_reply(args.get("message_id", ""), args.get("wait_seconds"))
            elif name == "ask_role":   # 작업자 대화가 부르면 tool_ask_role이 까닭을 알려 거절한다
                text = tool_ask_role(chat, args)
            elif name == "add_worklog":
                text = tool_add_worklog(chat, args)
            elif name in ("remember", "update_memory", "forget"):
                text = tool_memory(chat, name, args)
            elif name == "chat_view_guide":
                text = view_guide()
                if chat is not None:
                    chat.emit("view_guide", version=view_guide_version())   # 이 대화의 에이전트가 받은 안내의 버전
            else:
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"없는 도구: {name}"}}
            return ok({"content": [{"type": "text", "text": text}], "isError": False})
        except Exception as e:  # noqa: BLE001
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"지원하지 않는 요청: {method}"}}


# ------------------------------------------------------------------------------------------ 웹 서버
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                b = CFG["brand"]
                logos = [WEB / "saia-mark.svg", WEB / "saia-mark-dark.svg", WEB / "saia-icon.svg", WEB / "saia-icon-256.png"] + [PROFILE_DIR / b[k] for k in ("logo", "logo_dark", "icon") if b.get(k)]
                ver = str(int(max((p.stat().st_mtime for p in logos if p.is_file()), default=0)))   # 로고가 바뀌면 브라우저가 새로 받게
                if b.get("icon") and app_icon():   # 설정 묶음의 앱 아이콘(.ico, 크기별 그림)을 탭과 앱 창 아이콘으로
                    icons = f'<link rel="icon" href="/brand-icon?v={ver}">'
                elif b.get("logo"):   # 설정 묶음의 로고를 탭 아이콘으로
                    icons = f'<link rel="icon" href="/brand-logo?icon=1&v={ver}">'
                else:   # 크기별 그림을 주어 작업 표시줄에서도 흐리지 않게 한다
                    icons = "".join(f'<link rel="icon" type="image/png" sizes="{n}x{n}" href="/saia-icon-{n}.png?v={ver}">'
                                    for n in (16, 32, 48, 64, 96, 128, 192, 256) if (WEB / f"saia-icon-{n}.png").is_file())
                    icons += f'<link rel="apple-touch-icon" href="/saia-icon-192.png?v={ver}">'
                data = ((WEB / "index.html").read_text(encoding="utf-8").replace("__V__", APP_VERSION).replace("__ICONS__", icons).replace("__LOGOV__", ver).replace("__APP__", b["name"])
                        .replace("__SUBTITLE__", b.get("subtitle", "")).replace("__LSP__", PREFIX).encode("utf-8"))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
            elif re.fullmatch(r"/[\w.-]+\.(svg|png|ico|css|js|html)", u.path) and (WEB / u.path[1:]).is_file():
                data = (WEB / u.path[1:]).read_bytes()
                if u.path.endswith(".html"):
                    data = data.replace(b"__V__", APP_VERSION.encode())   # 화면 창이 부르는 스크립트에 버전 번호를 붙여, 새 버전에서 옛 사본을 쓰지 않게 한다
                ctype = {"svg": "image/svg+xml", "png": "image/png", "ico": "image/x-icon", "css": "text/css; charset=utf-8",
                         "js": "text/javascript; charset=utf-8", "html": "text/html; charset=utf-8"}[u.path.rsplit(".", 1)[1]]
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=3600")
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/api/state":
                agents = {k: {"name": v["name"], "note": v.get("note", ""), "mark": v.get("mark") or v["name"][:1], "external": bool(v.get("external")),
                              "use": agent_in_use(k)} for k, v in CFG["agents"].items()}
                self._json({"projects": [dict(p, roles=project_roles(p)) for p in load_projects()], "agents": agents, "work_root": CFG["work_root"],
                            "brand": CFG["brand"], "labels": {**CFG["labels"], "grades": GRADE_KO}, "state_dir": STATE,
                            "labels_en": {**CFG["labels_en"], "grades": {"공개": CFG["labels_en"].get("external_ok"), "비공개": CFG["labels_en"].get("local_only")}},
                            "chats": [c.info() for c in CHATS.values() if c.status != "closed"], "role_names": ROLE_KO, "max_files": MAX_FILES,
                            "agent_options": load_agent_options(), "version": APP_VERSION})
            elif u.path == "/api/update":
                self._json(check_update())
            elif u.path == "/api/tools":
                self._json(tools_state())
            elif u.path == "/api/rules":
                with RULES_LOCK:
                    sync_rules()   # 밖에서(기본 프로그램으로) 고친 지침도 반영한다
                info = rules_info((q.get("lang") or ["ko"])[0])
                info["file_texts"] = {f.name: _read(f) for f in rule_files()}
                self._json(info)
            elif u.path == "/api/local":
                self._json(local_settings())
            elif u.path == "/brand-icon":   # 설정 묶음의 앱 아이콘(없으면 기본 아이콘)
                path = app_icon() or (WEB / "saia.ico")
                data = path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "image/x-icon")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=3600")
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/brand-logo":   # ?dark=1이면 어두운 화면용(따로 없으면 같은 그림), ?icon=1이면 바탕 있는 앱 아이콘
                dark, b = q.get("dark", [""])[0] == "1", CFG["brand"]
                icon = q.get("icon", [""])[0] == "1"
                if b.get("logo"):   # 설정 묶음의 로고
                    name = (b.get("logo_dark") if dark else "") or b["logo"]
                    cands, default = [PROFILE_DIR / name, ROOT / name], WEB / "saia-mark.svg"
                else:
                    cands, default = [], WEB / ("saia-icon.svg" if icon else "saia-mark-dark.svg" if dark else "saia-mark.svg")
                path = next((p for p in cands if p.is_file()), default)
                data = path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "image/svg+xml")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/api/project/trash":
                p = project_by_id(q.get("id", [""])[0])
                self._json(trashed_chats(p) if p else [])
            elif u.path == "/api/check":
                self._json(check_all())
            elif u.path == "/api/chat/events":
                c = CHATS.get(q.get("id", [""])[0])
                self._json(c.events if c else [])
            elif u.path == "/api/project/artifacts":
                p = project_by_id(q.get("id", [""])[0])
                self._json(project_artifacts(p) if p else {})
            elif u.path == "/api/chats/recent":
                self._json(recent_chats())
            elif u.path == "/api/chats/search":
                self._json(search_chats(q.get("q", [""])[0]))
            elif u.path == "/api/project/chats":
                p = project_by_id(q.get("id", [""])[0])
                self._json(past_chats(p) if p else [])
            elif u.path == "/api/project/files":
                p = project_by_id(q.get("id", [""])[0])
                self._json(project_files(p) if p else {})
            elif u.path == "/api/project/raw":
                p = project_by_id(q.get("id", [""])[0])
                f = safe_path(p, q.get("path", [""])[0])
                ext = f.suffix.lower()
                data = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", VIEW_TYPES.get(ext, "application/octet-stream" if ext in OFFICE_TYPES else "text/plain; charset=utf-8"))
                if ext in OFFICE_TYPES:   # 새 창으로 열면 내려받게 한다
                    self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(f.name))
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Content-Type-Options", "nosniff")
                if ext in (".html", ".htm", ".svg"):   # 에이전트가 만든 페이지는 이 앱 화면과 분리된 칸에서 돈다
                    self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-popups allow-forms allow-modals")
                self.end_headers()
                self.wfile.write(data)
            elif u.path == "/api/project/file":
                p = project_by_id(q.get("id", [""])[0])
                f = safe_path(p, q.get("path", [""])[0])
                self._json({"name": f.name, "text": f.read_text(encoding="utf-8", errors="replace")})
            elif u.path == "/mcp":
                self.send_response(405)
                self.send_header("Allow", "POST")
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif u.path == "/api/events":
                self._sse()
            else:
                self._json({"error": "없는 주소"}, 404)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 400)

    def _gone(self):
        """화면 쪽이 연결을 끊었는지 본다(읽을 것이 있는데 비어 있으면 끊긴 것)."""
        try:
            r, _, _ = select.select([self.connection], [], [], 0)
            return bool(r) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q = BUS.subscribe()
        VIEWERS.change(1)
        last = time.monotonic()
        try:
            while True:
                try:
                    ev = q.get(timeout=2)
                    self.wfile.write(("data: " + json.dumps(ev, ensure_ascii=False) + "\n\n").encode("utf-8"))
                except queue.Empty:
                    if self._gone():   # 창을 닫았으면 쓰기를 기다리지 않고 바로 안다
                        break
                    if time.monotonic() - last < 15:
                        continue
                    self.wfile.write(b": ping\n\n")
                last = time.monotonic()
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            BUS.unsubscribe(q)
            VIEWERS.change(-1)

    def _mcp(self):
        tok = (self.headers.get("Authorization") or "").split("Bearer", 1)[-1].strip()
        chat = CHATS.get(TOKENS.get(tok, ""))
        if not chat or not tok:
            self._json({"error": "unauthorized"}, 401)
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            msg = json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}, 400)
            return
        batch = isinstance(msg, list)
        out = [r for r in (mcp_handle(chat, x) for x in (msg if batch else [msg])) if r is not None]
        if not out:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(out if batch else out[0])

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/mcp":
            self._mcp()
            return
        origin = self.headers.get("Origin")
        port = int(CFG["port"])
        if origin is not None and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            self._json({"error": f"{APP} 화면 밖에서 온 요청은 받지 않습니다"}, 403)
            return
        try:
            b = self._body()
            if u.path == "/api/project/create":
                self._json(create_project(b.get("name", ""), b.get("location", ""), b.get("grade", "공개"), b.get("purpose", ""), b.get("lang", "ko")))
            elif u.path == "/api/chats/home":
                self._json(chat_home(b.get("lang", "ko")))
            elif u.path == "/api/project/roles":
                self._json(set_project_roles(b.get("id"), b.get("roles"), b.get("opts")))
            elif u.path == "/api/project/add":
                self._json(add_project(b.get("name", ""), b.get("path", ""), b.get("grade", "공개"), b.get("purpose", ""), b.get("lang", "ko")))
            elif u.path == "/api/tools/add":
                self._json(add_tool(b.get("path", ""), b.get("file_name", ""), b.get("data", ""), b.get("agents")))
            elif u.path == "/api/tools/agents":
                self._json(set_tool_agents(b.get("name", ""), b.get("agents")))
            elif u.path == "/api/tools/mcp/add":
                self._json(add_mcp(b.get("name", ""), b.get("text", ""), b.get("extra", ""), b.get("agents")))
            elif u.path == "/api/tools/mcp/check":
                self._json(recheck_mcp(b.get("name", "")))
            elif u.path == "/api/update/check":
                self._json(check_update(force=True))
            elif u.path == "/api/update/apply":
                self._json(apply_update())
            elif u.path == "/api/update/settings":
                self._json(save_update_setting(bool(b.get("check"))))
            elif u.path == "/api/rules/save":
                self._json(save_rules(b.get("text", ""), b.get("agents"), b.get("lang", "ko")))
            elif u.path == "/api/rules/add":
                self._json(add_rule(b.get("text", ""), b.get("lang", "ko")))
            elif u.path == "/api/rules/file/add":
                self._json(add_rule_file(b.get("file_name", ""), b.get("data", ""), b.get("path", "")))
            elif u.path == "/api/rules/file/remove":
                self._json(remove_rule_file(b.get("name", "")))
            elif u.path == "/api/rules/open":   # 지침(또는 붙인 파일)을 이 PC의 기본 프로그램으로 연다. 고친 내용은 새 대화를 열 때 반영한다
                f = (RULES_DIR / Path(str(b["name"])).name) if b.get("name") else RULES_FILE
                if not f.exists():
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text("", encoding="utf-8")
                if IS_WIN:
                    os.startfile(str(f))  # noqa: S606
                self._json({"ok": True, "opened": str(f)})
            elif u.path == "/api/defs":
                self._json(defs_info(b.get("project")))
            elif u.path == "/api/defs/save":
                self._json(save_defs(b.get("project"), b.get("text", "")))
            elif u.path == "/api/defs/add":
                self._json(add_defs(b.get("project"), b.get("items") or []))
            elif u.path == "/api/defs/open":   # 자료 정의를 이 PC의 기본 프로그램으로 연다. 없으면 틀을 만들어 연다
                pr = _defs_project(b.get("project"))
                f = defs_file(pr)
                if not f.exists():
                    f.write_text(DEFS_TEMPLATE[_defs_lang(pr)], encoding="utf-8")
                if IS_WIN:
                    os.startfile(str(f))  # noqa: S606
                self._json({"ok": True, "opened": str(f)})
            elif u.path == "/api/memory/settings":
                mem_settings(b.get("enabled", True))
                self._json(rules_info(b.get("lang", "ko")))
            elif u.path == "/api/memory/add":
                mem_add(b.get("text", ""))
                self._json(rules_info(b.get("lang", "ko")))
            elif u.path == "/api/memory/edit":
                mem_edit(b.get("id", ""), b.get("text", ""))
                self._json(rules_info(b.get("lang", "ko")))
            elif u.path == "/api/memory/delete":
                mem_delete(b.get("id", ""))
                self._json(rules_info(b.get("lang", "ko")))
            elif u.path == "/api/memory/to_rule":
                self._json(mem_to_rule(b.get("id", ""), b.get("lang", "ko")))
            elif u.path == "/api/tools/remove":
                remove_tool(b.get("name", ""))
                self._json({"ok": True})
            elif u.path == "/api/chat/retry":
                CHATS[b["id"]].retry(b.get("at"), b.get("text"), b.get("files"))
                self._json({"ok": True})
            elif u.path == "/api/chat/restore":
                fs = b.get("files")
                self._json(trash_many(restore_chat, b.get("project"), fs) if fs is not None else restore_chat(b.get("project"), b.get("file")))
            elif u.path == "/api/chat/purge":
                fs = b.get("files")
                self._json(trash_many(purge_chat, b.get("project"), fs) if fs is not None else purge_chat(b.get("project"), b.get("file")))
            elif u.path == "/api/install":
                open_install_window()
                self._json({"ok": True})
            elif u.path == "/api/agent/login":
                login_agent(b.get("agent", ""))
                self._json({"ok": True})
            elif u.path == "/api/agent/logout":
                logout_agent(b.get("agent", ""))
                self._json({"ok": True})
            elif u.path == "/api/local":
                self._json(save_local_settings(b))
            elif u.path == "/api/local/check":
                lm = clean_local(b)
                self._json(check_local(str(b.get("key") or "").strip() or None, lm))
            elif u.path == "/api/agent/use":
                set_agent_use(b.get("agent", ""), b.get("use"))
                self._json({"ok": True})
            elif u.path == "/api/project/remove":
                for c in [c for c in CHATS.values() if c.project["id"] == b.get("id") and c.status != "closed"]:
                    c.close()
                with PROJ_LOCK:
                    save_projects([p for p in load_projects() if p["id"] != b.get("id")])
                self._json({"ok": True})
            elif u.path == "/api/chat/delete":
                self._json({"moved": delete_chat(b.get("project"), b.get("id"))})
            elif u.path == "/api/chat/open":
                self._json(open_chat(b.get("project"), b.get("agent"), setup=b.get("setup")).info())
            elif u.path == "/api/chat/rename":
                self._json(rename_chat(b.get("id"), b.get("title")))
            elif u.path == "/api/chat/prompt":
                files = [str(x) for x in (b.get("files") or [])]
                if len(files) > MAX_FILES:   # 말없이 자르지 않고 알린다
                    raise ValueError(f"파일은 한 번에 {MAX_FILES}개까지 붙일 수 있습니다(지금 {len(files)}개)")
                for x in files:   # 과제 폴더 안의 파일만 붙일 수 있다
                    if not safe_path(CHATS[b["id"]].project, x).is_file():
                        raise ValueError(f"붙인 파일을 찾지 못했습니다: {x}")
                text = b.get("text", "").strip() or ("붙인 파일을 봐 주세요" if files else "")
                if not text:
                    raise ValueError("보낼 글이 없습니다")
                CHATS[b["id"]].prompt(text, meta={"files": files} if files else None)
                self._json({"ok": True})
            elif u.path == "/api/chat/auth":
                CHATS[b["id"]].choose_login(b.get("method"))
                self._json({"ok": True})
            elif u.path == "/api/project/upload":
                self._json(save_upload(b.get("id"), b.get("name", ""), b.get("data", "")))
            elif u.path == "/api/project/view_save":
                self._json(save_view(b.get("id"), b.get("code", ""), b.get("png")))
            elif u.path == "/api/chat/reopen":
                self._json(reopen_chat(b.get("project"), b.get("file")).info())
            elif u.path == "/api/chat/option":
                CHATS[b["id"]].set_option(b["config"], b.get("value"))
                self._json({"ok": True})
            elif u.path == "/api/chat/cancel":
                CHATS[b["id"]].cancel()
                self._json({"ok": True})
            elif u.path == "/api/chat/permission":
                CHATS[b["id"]].answer_permission(b["pid"], b.get("option"))
                self._json({"ok": True})
            elif u.path == "/api/chat/move":
                self._json(move_chat(b.get("id"), b.get("project")))
            elif u.path == "/api/chat/close":
                c = CHATS.get(b["id"])
                if c:
                    c.close()
                self._json({"ok": True})
            elif u.path == "/api/chat/forward":
                forward(b["from"], b["to"], b.get("text", ""), b.get("note", ""))
                self._json({"ok": True})
            elif u.path == "/api/pick-folder":
                self._json({"path": pick_folder(b.get("initial", ""), b.get("title", "폴더 선택"))})
            elif u.path == "/api/open-file":
                p = project_by_id(b.get("id"))
                target = safe_path(p, b.get("path", "")) if p else None
                if target is None or not target.is_file():
                    raise ValueError("파일이 없습니다")
                if IS_WIN:
                    before = top_windows()
                    os.startfile(str(target))  # noqa: S606  이 PC의 기본 프로그램(PowerPoint, 한글 등)으로 연다
                    threading.Thread(target=front_opened, args=(before, target.stem), daemon=True).start()
                self._json({"ok": True, "opened": str(target)})
            elif u.path == "/api/open-folder":
                p = project_by_id(b.get("id"))
                target = safe_path(p, b["path"]) if p and b.get("path") else None
                if target is not None and not target.exists():
                    raise ValueError("파일이 없습니다")
                if p and IS_WIN:
                    before = explorer_windows()
                    if target is not None and target.is_file():
                        subprocess.Popen(f'explorer /select,"{target}"')  # noqa: S602,S603  탐색기에서 파일을 고른 채로 연다
                        name = target.parent.name
                    else:
                        os.startfile(str(target or p["path"]))  # noqa: S606
                        name = Path(target or p["path"]).name
                    threading.Thread(target=front_explorer, args=(before, name), daemon=True).start()
                self._json({"ok": bool(p), "opened": str(target or (p or {}).get("path", ""))})
            else:
                self._json({"error": "없는 주소"}, 404)
        except KeyError:
            self._json({"error": "대화를 찾지 못했습니다"}, 400)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 400)


def print_check():
    r = check_all()
    for aid, v in r["agents"].items():
        print(f"{'[확인]' if v['ok'] else '[없음]'} {CFG['agents'][aid]['name']}: {v['detail']}")
    if "local" in CFG["agents"]:
        print(f"{'[확인]' if r['local'].get('ok') else '[문제]'} {agent_label('local')}: {r['local'].get('detail')}")
    for g, v in r["gates"].items():
        print(f"{'[확인]' if v['ok'] else '[문제]'} 게이트 {g}: {v['detail']}")


class Viewers:
    """화면(브라우저 창)이 몇 개 붙어 있는지와 마지막으로 붙어 있던 때."""

    def __init__(self):
        self.n = 0
        self.seen = 0.0
        self.lock = threading.Lock()

    def change(self, d):
        with self.lock:
            self.n += d
            self.seen = time.monotonic()

    def idle_for(self):
        with self.lock:
            return 0.0 if self.n > 0 else (time.monotonic() - self.seen if self.seen else -1.0)


VIEWERS = Viewers()


def alert(text):
    """검은 창 없이 켠 앱에서 사람에게 알린다."""
    log(text)
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(text), APP, 0x40)
        except Exception:  # noqa: BLE001
            pass


def app_browser():
    """주소창 없는 앱 창을 열 수 있는 브라우저(Edge, Chrome). 설정의 app_browser가 있으면 그것을 쓴다."""
    if CFG.get("app_browser"):
        v = CFG["app_browser"]
        return list(v) if isinstance(v, list) else [str(v)]
    for env, rel in (("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"), ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
                     ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"), ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
                     ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe")):
        base = os.environ.get(env)
        if base and (Path(base) / rel).is_file():
            return [str(Path(base) / rel)]
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return [found]
    return None


WEBVIEW2_KEY = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_installed():
    """WebView2 런타임이 깔려 있는지(Microsoft가 안내하는 레지스트리 위치로 확인)."""
    if not IS_WIN:
        return False
    import winreg
    for root, sub in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + WEBVIEW2_KEY), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + WEBVIEW2_KEY),
                      (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + WEBVIEW2_KEY)):
        try:
            with winreg.OpenKey(root, sub) as k:
                v = str(winreg.QueryValueEx(k, "pv")[0] or "")
                if v and v != "0.0.0.0":
                    return True
        except OSError:
            continue
    return False


def app_window_mode():
    """앱 창 방식: webview(SAIA.exe가 직접 띄우는 WebView2 창) 또는 browser(Edge·Chrome 앱 창)."""
    pref = str(CFG.get("app_window") or "auto").lower()
    if pref == "browser" or not IS_WIN:
        return "browser"
    try:
        import webview  # noqa: F401   pywebview(SAIA.exe에는 들어 있고, 소스로 실행할 때는 따로 깔아야 한다)
    except Exception:  # noqa: BLE001
        if pref == "webview":
            log("pywebview가 없어 브라우저 앱 창으로 엽니다(pip install pywebview)")
        return "browser"
    if not webview2_installed():
        log("WebView2 런타임이 없어 브라우저 앱 창으로 엽니다")
        return "browser"
    return "webview"


def _tune_webview(win):
    """pywebview가 꺼 두는 기본 기능(오른쪽 클릭 메뉴, F5·Ctrl+F 같은 단축키)을 켠다. 창의 스레드에서 해야 한다."""
    try:
        from System import Func, Type
        wv = win.native.webview

        def apply():
            st = wv.CoreWebView2.Settings
            st.AreDefaultContextMenusEnabled = True
            st.AreBrowserAcceleratorKeysEnabled = True
        wv.Invoke(Func[Type](apply))
        if not getattr(win, "_saia_tuned", False):
            win._saia_tuned = True
            log("앱 창 설정: 오른쪽 클릭 메뉴와 단축키를 켰습니다")
    except Exception as e:  # noqa: BLE001
        log(f"앱 창 설정을 바꾸지 못했습니다: {e}")


def open_webview(url):
    """SAIA.exe가 직접 띄우는 앱 창(WebView2). 창이 닫힐 때까지 돌아오지 않는다."""
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True   # 새 창과 바깥 링크는 평소 쓰는 브라우저로
    webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False
    if os.environ.get("SAIA_WEBVIEW_DEBUG_PORT"):   # 자동 시험용
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(os.environ["SAIA_WEBVIEW_DEBUG_PORT"])
    store = ROOT / "runtime" / "webview"
    store.mkdir(parents=True, exist_ok=True)
    win = webview.create_window(APP, url, width=1440, height=920, min_size=(900, 600), text_select=True, zoomable=True)
    win.events.loaded += lambda *a: _tune_webview(win)

    def watch():   # 업데이트를 설치하려고 끌 때 창을 닫는다
        UPDATE_EXIT.wait()
        try:
            win.destroy()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=watch, daemon=True).start()
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(store))


def open_app_window(url):
    """앱 창을 연다. 이 앱 전용 브라우저 폴더를 써서 평소 쓰는 브라우저와 따로 돈다. 열지 못하면 None."""
    exe = app_browser()
    if not exe:
        return None
    prof = ROOT / "runtime" / "app-window"
    prof.mkdir(parents=True, exist_ok=True)
    args = exe + [f"--app={url}", f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", "--window-size=1440,920"]
    try:
        return subprocess.Popen(args, creationflags=HIDE)
    except OSError as e:
        log(f"앱 창을 열지 못했습니다: {e}")
        return None


def probe(url):
    """그 주소에 이 앱이 이미 켜져 있으면 앱 이름을, 다른 프로그램이면 ''를, 아무것도 없으면 None을 준다."""
    try:
        with urllib.request.urlopen(url + "/api/state", timeout=2) as r:
            return (json.loads(r.read().decode("utf-8")).get("brand") or {}).get("name") or ""
    except urllib.error.HTTPError:
        return ""
    except (urllib.error.URLError, OSError, ValueError):
        return None


SHORTCUT_PS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sh = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  $l = $sh.CreateShortcut((Join-Path $dir ($env:SAIA_LNK_NAME + '.lnk')))
  $l.TargetPath = $env:SAIA_LNK_TARGET
  $l.Arguments = $env:SAIA_LNK_ARGS
  $l.WorkingDirectory = $env:SAIA_LNK_DIR
  $l.IconLocation = $env:SAIA_LNK_ICON
  $l.Description = $env:SAIA_LNK_DESC
  $l.Save()
  Write-Output $l.FullName
}
"""


def app_icon():
    icon = CFG["brand"].get("icon") or ""
    for p in ([PROFILE_DIR / icon, ROOT / icon] if icon else []) + [WEB / "saia.ico"]:
        if p.is_file():
            return p
    return None


def make_shortcuts():
    """바탕화면과 시작 메뉴에 앱 바로가기를 만든다. 누르면 검은 창 없이 앱 창이 열린다."""
    if not IS_WIN:
        print("바로가기는 Windows에서만 만듭니다.")
        return
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    target = exe if FROZEN else pyw if pyw.is_file() else exe
    icon = app_icon()
    if icon:   # Windows는 같은 경로의 아이콘을 기억해 두므로, 그림이 바뀌면 이름이 다른 사본을 가리키게 한다
        import hashlib
        dst = ROOT / "runtime" / "icons" / f"{icon.stem}-{hashlib.md5(icon.read_bytes()).hexdigest()[:8]}{icon.suffix}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copyfile(icon, dst)
        icon = dst
    env = dict(os.environ, SAIA_LNK_NAME=APP, SAIA_LNK_TARGET=str(target), SAIA_LNK_ARGS="" if FROZEN else f'"{ROOT / "saia.py"}" --app',
               SAIA_LNK_DIR=str(ROOT), SAIA_LNK_ICON=f"{icon},0" if icon else str(target),
               SAIA_LNK_DESC=f"{APP} ({CFG['brand'].get('subtitle', '')})")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", SHORTCUT_PS], env=env, capture_output=True)
    made = [x for x in r.stdout.decode("utf-8", "replace").splitlines() if x.strip()]
    if r.returncode == 0 and made:
        print("바로가기를 만들었습니다:")
        for m in made:
            print("  " + m)
        print(f"바탕화면이나 시작 메뉴의 {APP} 아이콘을 누르면 앱 창이 열립니다. 창을 닫으면 {APP}도 꺼집니다.")
        try:   # 아이콘 캐시를 새로 읽게 한다
            subprocess.run(["ie4uinit.exe", "-show"], capture_output=True, timeout=30, creationflags=HIDE)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        print("바로가기를 만들지 못했습니다.")
        print(r.stderr.decode("utf-8", "replace")[-800:])


def keep_window_icon(stop):
    """앱 창(Edge·Chrome)의 작업 표시줄 아이콘을 바로가기 아이콘(.ico)으로 바꿔 둔다.
    브라우저는 앱 창 아이콘으로 16픽셀 탭 아이콘을 늘려 써서 흐리게 보이므로, 크기별 그림이 든 .ico를 창에 직접 넣는다."""
    if not IS_WIN:
        return
    icon = app_icon()
    if not icon or icon.suffix.lower() != ".ico":
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        try:   # 화면 배율에 맞는 크기(예: 150%면 48픽셀)를 고르게 한다
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            user32.SetProcessDPIAware()
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.SendMessageW.restype = wintypes.LPARAM
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        big = user32.LoadImageW(None, str(icon), 1, user32.GetSystemMetrics(11), user32.GetSystemMetrics(12), 0x10)   # SM_CXICON
        small = user32.LoadImageW(None, str(icon), 1, user32.GetSystemMetrics(49), user32.GetSystemMetrics(50), 0x10)   # SM_CXSMICON
        if not big:
            return
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def each(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                title, cls = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(64)
                user32.GetWindowTextW(hwnd, title, 256)
                user32.GetClassNameW(hwnd, cls, 64)
                if title.value == APP and cls.value.startswith("Chrome_WidgetWin"):   # 앱 창은 제목이 앱 이름뿐이다
                    user32.SendMessageW(hwnd, 0x80, 1, big)            # WM_SETICON, ICON_BIG
                    user32.SendMessageW(hwnd, 0x80, 0, small or big)   # ICON_SMALL
            return True
        cb = proc(each)
        t0 = time.monotonic()
        while not stop.is_set():
            user32.EnumWindows(cb, 0)
            stop.wait(1.5 if time.monotonic() - t0 < 30 else 8)   # 창이 열린 뒤 브라우저가 아이콘을 다시 넣어도 곧 바꿔 둔다
    except Exception as e:  # noqa: BLE001
        log(f"앱 창 아이콘을 바꾸지 못했습니다: {e}")


def run_app():
    """앱처럼 켠다: 검은 창 없이 서버를 뒤에서 켜고 앱 창을 연다. 앱 창을 닫으면 서버와 에이전트도 끈다."""
    if sys.stdout is None or Path(sys.executable).name.lower() == "pythonw.exe":   # 검은 창이 없으면 기록을 파일로 남긴다
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        out = open(LOG_DIR / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = out
    port = int(CFG["port"])
    url = f"http://127.0.0.1:{port}"
    mode = app_window_mode()
    running = probe(url)
    if running == APP:   # 이미 켜져 있으면 창만 하나 더 연다
        if mode == "webview":
            open_webview(url)
        elif not open_app_window(url) and IS_WIN:
            os.startfile(url)  # noqa: S606
        return
    if running is not None:
        alert(f"{port}번 포트를 다른 프로그램이 쓰고 있어 {APP}를 켜지 못했습니다. 설정 파일({USER_CONFIG.name})의 port를 다른 번호로 바꿔 주세요.")
        return
    sync_rules()
    restore_chats()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        alert(f"{APP}를 켜지 못했습니다({port}번 포트): {e}")
        return
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"{APP} 앱: {url} (창: {mode})")
    if mode == "webview":   # SAIA.exe가 직접 띄우는 창(WebView2). 창을 닫으면 끈다
        APP_LOOP.set()
        try:
            open_webview(url)
        except Exception as e:  # noqa: BLE001
            log(f"WebView2 창을 열지 못해 브라우저 앱 창으로 엽니다: {e}")
            mode = "browser"
        else:
            log(f"{APP} 창을 닫아 서버를 끕니다")
            stop_all()
            srv.shutdown()
            return
    stop_icon = threading.Event()
    threading.Thread(target=keep_window_icon, args=(stop_icon,), daemon=True).start()
    win = open_app_window(url)
    if not win and IS_WIN:
        os.startfile(url)  # noqa: S606   브라우저 탭으로 연다
    grace = float(CFG.get("app_grace", 15))   # 창이 잠시 끊겨도(새로 고침 등) 이만큼은 기다린다
    started = time.monotonic()
    APP_LOOP.set()
    try:
        while True:
            time.sleep(1)
            if UPDATE_EXIT.is_set():
                if win and win.poll() is None:
                    win.terminate()   # 이 앱 전용 창만 닫는다
                break
            if win and win.poll() is None:
                continue
            idle = VIEWERS.idle_for()
            if idle < 0 and time.monotonic() - started < 120:   # 화면이 아직 한 번도 붙지 않았으면 조금 더 기다린다
                continue
            if idle >= grace or idle < 0:
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop_icon.set()
        log(f"{APP} 앱 창을 닫아 서버를 끕니다")
        stop_all()
        srv.shutdown()


RUNNING_MUTEX = None
UPDATE_EXIT = threading.Event()   # 업데이트 설치를 위해 앱을 닫는다
APP_LOOP = threading.Event()      # 앱 창 모드로 도는 중


# ------------------------------------------------------------------------------------------ 새 버전 확인과 업데이트
UPDATE_FILE = ROOT / "runtime" / "update.json"
UPDATE_LOCK = threading.Lock()


def vtuple(v):
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)$", str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def install_mode():
    """installer: 설치 프로그램으로 깐 SAIA.exe, portable: 따로 받은 SAIA.exe, source: 소스로 실행."""
    if not FROZEN:
        return "source"
    return "installer" if IS_WIN and (ROOT / "unins000.exe").is_file() else "portable"


def check_update(force=False):
    """GitHub 릴리스에서 새 버전이 있는지 본다. 결과는 6시간 동안 다시 쓰고, force면 바로 다시 묻는다."""
    with UPDATE_LOCK:
        try:
            old = json.loads(UPDATE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        fresh = old.get("checked_at", 0) > time.time() - 6 * 3600 and old.get("current") == APP_VERSION
        if old and fresh and not force:
            res = old
        elif not CFG.get("update_url"):
            res = {"error": "새 버전을 확인할 주소가 없습니다. 새 버전은 배포하는 곳에서 내려받아 설치해 주세요"}
        else:
            try:
                req = urllib.request.Request(CFG["update_url"], headers={"Accept": "application/vnd.github+json", "User-Agent": f"{APP}/{APP_VERSION}"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    rel = json.loads(r.read().decode("utf-8"))
                assets = {a.get("name"): {"name": a.get("name"), "url": a.get("browser_download_url"), "size": a.get("size"),
                                          "digest": a.get("digest") or ""} for a in rel.get("assets") or []}
                latest = str(rel.get("tag_name") or "").lstrip("v")
                res = {"latest": latest, "page": rel.get("html_url") or "", "notes": str(rel.get("body") or "")[:4000],
                       "published": rel.get("published_at") or "", "setup": assets.get(f"{APP}-Setup-{latest}.exe"),
                       "exe": assets.get(f"{APP}.exe")}
            except urllib.error.HTTPError as e:
                res = dict(old, error=f"새 버전을 확인하지 못했습니다(응답 {e.code})")
            except Exception as e:  # noqa: BLE001
                res = dict(old, error=f"새 버전을 확인하지 못했습니다({type(e).__name__})")
            res.update(checked_at=time.time() if "error" not in res else old.get("checked_at", 0), current=APP_VERSION)
            UPDATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            UPDATE_FILE.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    cur, new = vtuple(APP_VERSION), vtuple(res.get("latest"))
    return dict(res, current=APP_VERSION, newer=bool(cur and new and new > cur), mode=install_mode(),
                enabled=bool(CFG.get("update_check", True)))


def update_loop():
    """켤 때 한 번, 그 뒤 12시간마다 새 버전을 본다. 새 버전이 있으면 화면에 알린다."""
    time.sleep(5)
    while CFG.get("update_check", True):
        info = check_update(force=True)
        if info.get("newer"):
            BUS.emit({"kind": "app_update", "info": info, "t": time.time()})   # 대화의 "update" 이벤트와 겹치지 않는 이름
        time.sleep(12 * 3600)


def download_update(asset):
    """새 버전 파일을 runtime\\updates에 내려받고, GitHub가 알려 준 SHA-256과 맞는지 확인한다."""
    import hashlib
    if not asset or not asset.get("url"):
        raise ValueError("내려받을 파일이 릴리스에 없습니다")
    d = ROOT / "runtime" / "updates"
    d.mkdir(parents=True, exist_ok=True)
    dst = d / Path(asset["name"]).name
    tmp = dst.with_suffix(dst.suffix + ".part")
    h = hashlib.sha256()
    req = urllib.request.Request(asset["url"], headers={"User-Agent": f"{APP}/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        for chunk in iter(lambda: r.read(1 << 20), b""):
            h.update(chunk)
            f.write(chunk)
    want = str(asset.get("digest") or "")
    if want.startswith("sha256:") and want[7:].lower() != h.hexdigest():
        tmp.unlink(missing_ok=True)
        raise ValueError("내려받은 파일이 릴리스의 파일과 다릅니다(SHA-256 불일치). 다시 시도하세요")
    if asset.get("size") and tmp.stat().st_size != int(asset["size"]):
        tmp.unlink(missing_ok=True)
        raise ValueError("내려받은 파일의 크기가 맞지 않습니다. 다시 시도하세요")
    tmp.replace(dst)
    return dst


def apply_update():
    """설치한 앱이면 새 설치 프로그램을 내려받아, SAIA가 꺼진 뒤 조용히 설치하고 다시 켜게 한다. 아니면 내려받는 곳을 알려 준다."""
    info = check_update(force=True)
    if not info.get("newer"):
        return {"ok": False, "detail": "이미 최신 버전입니다"}
    if info["mode"] != "installer":
        return {"ok": True, "open": info.get("page") or "", "detail": "내려받는 곳을 엽니다"}
    setup = download_update(info.get("setup"))
    pids = ",".join(str(x) for x in {os.getpid(), os.getppid()})
    q = str(setup).replace("'", "''")
    ps = (f"$ErrorActionPreference='SilentlyContinue'; Wait-Process -Id {pids} -Timeout 180; "
          f"Start-Process -FilePath '{q}' -ArgumentList '/SILENT','/SUPPRESSMSGBOXES','/NORESTART','/SAIARESTART=1'")
    flags = 0x00000200 | HIDE   # CREATE_NEW_PROCESS_GROUP: SAIA가 꺼져도 남는다
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", ps]
    env = fresh_env()
    try:
        subprocess.Popen(cmd, creationflags=flags | 0x01000000, env=env)   # CREATE_BREAKAWAY_FROM_JOB
    except OSError:
        subprocess.Popen(cmd, creationflags=flags, env=env)
    log(f"새 버전 {info['latest']}을 설치하려고 {APP}를 닫습니다")
    threading.Timer(1.5, quit_for_update).start()
    return {"ok": True, "detail": f"{info['latest']} 버전을 설치합니다. 잠시 뒤 {APP}가 다시 열립니다"}


UPDATE_THREAD = []


def start_update_loop():
    if CFG.get("update_check", True) and not os.environ.get("SAIA_NO_UPDATE") and not any(t.is_alive() for t in UPDATE_THREAD):
        t = threading.Thread(target=update_loop, daemon=True)
        t.start()
        UPDATE_THREAD[:] = [t]


def save_update_setting(on):
    """새 버전 확인을 켜고 끈다(개인 설정 파일에 쓴다)."""
    try:
        data = json.loads(USER_CONFIG.read_text(encoding="utf-8")) if USER_CONFIG.exists() else {}
    except (OSError, ValueError):
        raise ValueError(f"개인 설정 파일을 읽지 못했습니다: {USER_CONFIG.name}") from None
    data["update_check"] = bool(on)
    USER_CONFIG.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    reload_config()
    start_update_loop()
    return check_update()


def fresh_env():
    """이 프로그램이 꺼진 뒤에도 남을 프로세스에 줄 환경 변수.
    SAIA.exe(PyInstaller 한 파일)는 켤 때 부품을 임시 폴더에 풀고 그 위치를 _PYI_ 환경 변수로 남긴다. 이 값이 넘어가면
    나중에 켜지는 새 SAIA.exe가 이미 지워진 옛 폴더를 찾다가 'Failed to load Python DLL'로 멈추므로, 지우고 새로 풀게 한다."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def quit_for_update():
    UPDATE_EXIT.set()
    if not APP_LOOP.is_set():   # 앱 창 모드가 아니면 여기서 끈다
        stop_all()
        os._exit(0)


def mark_running():
    """앱이 켜져 있다는 표시(이름 있는 뮤텍스, 예: SAIA-App-Running). 설치 프로그램은 이 표시를 보고 앱을 닫아 달라고 한다."""
    global RUNNING_MUTEX
    if FROZEN and IS_WIN and RUNNING_MUTEX is None:
        try:
            import ctypes
            RUNNING_MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, f"{APP}-App-Running")
        except (AttributeError, OSError):
            pass


def main():
    if "--version" in sys.argv:
        print(f"{APP} {APP_VERSION}")
        return
    if "--pick-folder" in sys.argv:   # SAIA.exe 안의 폴더 고르기 창
        i = sys.argv.index("--pick-folder")
        pick_folder_tk(*(sys.argv[i + 1:i + 3] + ["", "폴더 선택"])[:2])
        return
    if "--bridge" in sys.argv:   # SAIA.exe 안의 다리(http를 지원하지 않는 에이전트용)
        import saia_bridge
        saia_bridge.main(sys.argv[sys.argv.index("--bridge") + 1])
        return
    for flag, job in (("--install", install), ("--check", print_check), ("--shortcut", make_shortcuts)):
        if flag in sys.argv:
            use_console()
            job()
            pause_end()
            return
    mark_running()
    start_update_loop()
    if "--app" in sys.argv or (FROZEN and "--no-browser" not in sys.argv and "--server" not in sys.argv):   # SAIA.exe를 그냥 누르면 앱 창으로
        run_app()
        return
    sync_rules()
    restore_chats()
    port = int(CFG["port"])
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    url = f"http://127.0.0.1:{port}"
    log(f"{APP} 화면: {url}  (이 창을 닫으면 꺼집니다)")
    if "--no-browser" not in sys.argv and IS_WIN:
        try:
            os.startfile(url)  # noqa: S606
        except OSError:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()


if __name__ == "__main__":
    main()
