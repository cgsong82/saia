<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo-light.svg" alt="SAIA, S&J AI Atelier" width="420">
  </picture>
</p>

# SAIA (S&J AI Atelier, 사이아)

[English](README.md) | 한국어

SAIA는 과제 폴더 하나를 공동 작업 공간으로 사용하여, 그 안에서 Claude, Codex, 로컬 모델이 역할을 나누어 함께 일하도록 돕는 프로그램입니다. 사람이 연 대화(메인)이 작업을 이끌고, 양이 많은 반복 작업은 내부 작업 모델에, 결과 검토는 검토 모델에 스스로 맡깁니다. 화면과 서버는 모두 사용자의 PC에서 실행되며, 서버 코드는 파이썬 표준 라이브러리만 사용합니다.

SAIA는 표준 규약인 ACP(Agent Client Protocol)로 에이전트와 연결합니다. Claude와 Codex는 각자의 구독 계정으로 로그인해 사용하고, 로컬 모델은 OpenAI 방식으로 호출할 수 있는 서버(Ollama, LM Studio, vLLM 등)라면 종류와 관계없이 OpenCode를 거쳐 연결됩니다.

![메인 대화가 직업 응답 분류를 내부 작업 모델에 맡기고, 만든 그래프를 오른쪽에 보여 주는 화면](docs/screenshots/main-ko.png)

*메인 대화가 양이 많은 분류 작업을 내부 작업 모델에 맡기고, 직접 만든 그래프를 오른쪽에 보여 주는 화면입니다. 화면의 수치는 모두 가상의 예시 자료입니다.*

## 준비물

- Windows 10 또는 11
- Python 3.10 이상: 소스로 실행할 때 필요합니다. SAIA.exe는 과제별 파이썬 가상환경을 쓸 때만 필요합니다.
- Node.js(npm): Claude와 Codex의 연결 프로그램, OpenCode를 설치할 때 사용합니다.
- 사용할 에이전트의 계정: Claude는 Claude 구독, Codex는 ChatGPT 구독이 필요합니다. 둘 중 하나만 있어도 사용할 수 있습니다.
- 로컬 모델 서버(선택): 사용자의 PC나 기관 내부에서 실행되는 OpenAI 방식 서버

## 설치와 실행

SAIA는 Windows 프로그램으로 설치하거나, 파이썬으로 소스를 직접 실행할 수 있습니다.

### Windows 프로그램(설치 프로그램)

1. [nodejs.org](https://nodejs.org)에서 Node.js를 설치합니다. Claude와 Codex의 연결 프로그램이 Node.js에서 실행됩니다.
2. [Releases](https://github.com/cgsong82/saia/releases)에서 `SAIA-Setup-<버전>.exe`를 내려받아 실행합니다. SAIA는 지금 사용자 계정에만 설치되므로(`%LOCALAPPDATA%\Programs\SAIA`) 관리자 권한이 필요 없습니다. 아직 코드 서명이 없는 프로그램이라 "Windows의 PC 보호" 창이 나올 수 있습니다. 이때는 "추가 정보"를 누른 뒤 "실행"을 누릅니다.
3. 시작 메뉴나 바탕화면 바로가기에서 SAIA를 엽니다. SAIA는 Windows에 들어 있는 웹 엔진(WebView2)으로 자기 창을 띄웁니다. 다른 앱처럼 작업 표시줄에 고정할 수 있고, 창을 닫으면 SAIA도 꺼집니다. WebView2가 없는 PC에서는 Edge나 Chrome의 앱 창으로 엽니다.
4. 왼쪽 아래의 "모델 상태"를 열고 "설치"를 누르면 새 창에서 연결 프로그램이 설치됩니다. 설치가 끝나면 "다시 확인"을 누르고 Claude와 Codex에 로그인합니다.

왼쪽 아래 "버전"에 설치된 버전이 보입니다. 새 버전이 나오면 "새 버전"으로 바뀌고, 업데이트 단추를 누르면 새 설치 프로그램을 내려받아 SAIA를 닫고 설치한 뒤 다시 엽니다. 설정과 로그인 정보는 그대로 남습니다. SAIA는 설정, 로그인 정보, 기록을 설치 폴더에 저장합니다. SAIA를 지우려면 설정, 앱, 설치된 앱에서 SAIA를 제거합니다. 제거할 때 설정과 로그인 정보도 지울지 묻습니다. 과제 폴더 안의 파일은 지우지 않습니다.

설치하지 않고 쓰고 싶으면 릴리스에 함께 붙은 `SAIA.exe`(같은 프로그램을 파일 하나로 만든 것)를 내려받아 전용 폴더에 두고 실행합니다. 이때는 설정과 기록을 `SAIA.exe`와 같은 폴더에 저장합니다.

### 소스로 실행

1. 이 저장소를 내려받아 원하는 폴더에 둡니다.
2. `install.bat`을 한 번 실행합니다. 이 파일은 Claude와 Codex를 화면에 연결하는 프로그램(ACP 어댑터), Codex 로그인에 사용하는 Codex CLI, OpenCode를 설치한 뒤 연결 상태를 점검합니다.
3. `run.bat`을 실행하면 명령 창이 뜨고 브라우저에 화면이 열립니다. 명령 창을 닫으면 프로그램도 종료됩니다.
4. Claude와 Codex는 모델 상태 창의 "로그인" 단추나, 처음 대화를 열 때 나타나는 로그인 단추로 한 번만 로그인하면 됩니다. 로그인 단추를 누르면 새 창이 열리고, 브라우저에서 로그인을 마칩니다. SAIA의 로그인 정보와 기록은 `runtime` 폴더에 따로 저장되므로, 개인적으로 사용하는 Claude Code나 ChatGPT의 기록과 섞이지 않습니다.

`check.bat`은 에이전트 실행 파일, 로컬 모델 서버, 게이트의 연결 상태만 확인합니다.

#### 앱처럼 사용하기

`create-shortcut.bat`을 한 번 실행하면 바탕화면과 시작 메뉴에 SAIA 아이콘이 생깁니다. 아이콘을 누르면 명령 창 없이 서버가 실행되고, 주소창이 없는 SAIA 창이 열립니다. 소스로 실행하면 Edge나 Chrome의 앱 창으로 열리고, pywebview를 설치하면(`pip install pywebview`) Windows 프로그램처럼 SAIA 자체 창(WebView2)으로 열립니다. 이 창을 닫으면 서버와 에이전트도 함께 종료됩니다. SAIA가 이미 실행 중일 때 아이콘을 다시 누르면 창만 하나 더 열립니다.

앱 창은 화면 설정을 SAIA 전용 폴더(`runtime\webview`, Edge나 Chrome 앱 창이면 `runtime\app-window`)에 두므로, 평소에 사용하는 브라우저의 로그인 정보나 기록과 섞이지 않습니다. 명령 창 없이 실행할 때의 기록은 `runtime\logs\app.log`에 남습니다. 다른 프로그램이 SAIA와 같은 포트를 사용하고 있으면 SAIA는 실행되지 않고 알림 창을 띄웁니다. 이때는 `saia.json`의 `port`를 다른 번호로 바꿉니다.

## 로컬 모델 연결

![연결된 모델과 로그인 상태, 계정 사용량을 보여 주는 모델 상태 창](docs/screenshots/models-ko.png)

왼쪽 아래의 "모델 상태"를 열고, 로컬 모델 줄의 "설정"을 눌러 다음 항목을 입력합니다.

| 항목 | 내용 |
|---|---|
| 이름 | 화면에 표시할 이름(예: Qwen, DeepSeek) |
| 서버 주소 | `http://127.0.0.1:11434/v1`(Ollama), `http://127.0.0.1:1234/v1`(LM Studio), `http://서버 주소:8000/v1`(vLLM) |
| 모델 | 서버가 제공하는 모델 이름. "연결 시험"을 누르면 서버에 있는 모델 목록을 보여 줍니다. |
| 키 | 키가 필요한 서버에만 입력합니다. 키는 설정 파일에 기록하지 않고 `runtime\api_key.txt`에 따로 저장합니다. |
| 외부로 나가지 않는 서버 | 사용자의 PC나 기관 내부의 서버라면 선택합니다. 이 항목을 선택한 모델만 '로컬 모델만' 과제에서 사용할 수 있습니다. |

저장한 설정은 새로 여는 대화부터 적용됩니다. 로컬 모델 대화를 열 때 SAIA는 과제 폴더의 `opencode.json`을 현재 설정에 맞추어 고치며, 사용자가 직접 추가한 다른 항목은 그대로 둡니다. 키는 환경 변수 `SAIA_API_KEY`로도 지정할 수 있고, 환경 변수가 있으면 그 값을 먼저 사용합니다.

## 사용 방법

![역할마다 에이전트와 모델, 추론 수준, 모드를 고르는 새 대화 창](docs/screenshots/new-chat-ko.png)

- 왼쪽 위의 "새로 만들기"에서 "새 과제"를 골라 과제를 만듭니다. 과제 이름으로 폴더가 생기고, 그 안에 규칙 파일(`CLAUDE.md`, `AGENTS.md`), `purpose.md`(목적), `worklog.md`(작업기록), `results`(결과) 폴더가 만들어집니다. 과제 안의 파일과 폴더 이름은 화면 언어와 관계없이 영어로 씁니다. 이미 있는 폴더는 "이미 있는 폴더 쓰기"로 추가합니다. 이때 폴더 안의 파일은 고치지 않고, 없는 규칙 파일만 추가합니다.
- 과제를 만들 때 "쓸 수 있는 모델"을 고릅니다. "외부 모델 허용"을 고르면 모든 에이전트를 사용할 수 있습니다. "로컬 모델만"을 고르면 질문과 파일 내용이 외부 서버로 전송되지 않도록, 외부로 나가지 않는 서버로 지정한 로컬 모델만 사용합니다.
- "＋ 대화"을 누르면 새 대화 창이 열립니다. 제목, 역할별 에이전트와 모델·추론 수준·모드, 참고 폴더를 정한 뒤 대화를 엽니다. 처음에는 그 과제에서 마지막으로 사용한 설정이 채워져 있습니다.
- 역할은 주 모델(이 대화 자신), 내부 작업, 검토로 나뉩니다. 기본값은 주 모델이 Claude, 내부 작업이 로컬 모델, 검토가 Codex입니다. 메인 대화는 대화 연결 도구(`saia-chat`)의 `ask_role`로 작업자에게 일을 맡기고, 작업자 대화가 없으면 SAIA가 새로 엽니다. 사람의 질문 하나에 대해 내부 작업은 6번, 검토는 1번까지 맡길 수 있습니다.
- 검토를 맡기면 메인 대화는 검토 대화가 작업하는 동안 같은 결과 파일을 직접 점검합니다. 이후 두 점검에서 나온 「반드시 고칠 것」을 합쳐 반영하고, 판단이 서로 다른 부분은 어느 쪽을 따랐는지 사람에게 알립니다.
- 작업자 대화는 평소에 숨겨 두고, 메인 대화 이름 옆에 개수(예: +2)로만 표시합니다. 왼쪽 목록이나 탭의 +2를 누르면 함께 보이고, 탭의 −를 누르면 다시 접힙니다. 허락이나 로그인을 기다리는 작업자 대화는 항상 탭에 표시합니다.
- 답 아래의 "다른 대화에 넘기기" 단추를 누르면 그 답을 같은 과제의 다른 대화로 넘길 수 있습니다. 대화 사이에 오간 글은 과제 폴더의 `.saia\conversation-log.md`에 기록됩니다.
- 입력창 아래의 "＋"로 파일이나 그림을 첨부합니다(한 번에 10개까지). 첨부한 파일은 과제 폴더의 `attachments` 폴더에 저장됩니다.
- 에이전트가 만든 파일은 답 아래에 파일 단추로 표시되고, 화면 오른쪽에서 HTML, 그림, PDF, 마크다운, CSV 파일을 바로 볼 수 있습니다. 발표자료(pptx), 한글(hwpx), 워드(docx) 파일은 같은 이름의 PDF가 있으면 그 PDF로 미리 보여 줍니다.
- 에이전트는 답 안에 핵심 수치, 그래프(선, 막대, 가로 막대, 원, 막대와 선을 두 축에 함께 그리는 그래프), 표, 다음 질문 단추를 연구보고서 모양의 화면으로 그려 보일 수 있습니다. 에이전트가 답에 `openui-lang` 블록을 쓰면 SAIA가 그 자리에 화면을 그리며, 답이 흘러 들어오는 동안에도 차례로 그려집니다. 그림과 표에는 [그림 1], 〈표 1〉 같은 번호와 단위, 주, 출처가 붙고, 숫자는 자릿수 쉼표를 넣어 오른쪽으로 맞춥니다. 화면 아래의 복사 단추로 그림(한글·파워포인트에 붙여 넣기), 표와 그래프 값(엑셀·한글에 붙여 넣기), 코드를 복사합니다. "아티팩트로 보내기"를 누르면 인터넷 없이 열리는 HTML 파일로 `results` 폴더에 저장하고 오른쪽 판에 열며, 그곳에서 그림(PNG)으로도 저장할 수 있습니다. 글을 읽는 데에는 [OpenUI](https://openui.com)의 언어 처리 부분(@openuidev/lang-core, MIT 라이선스)을 쓰고, 화면은 SAIA가 직접 그립니다. 모두 SAIA에 들어 있어 인터넷 연결이 필요하지 않습니다. 에이전트는 대화 연결 도구의 `chat_view_guide`로 그리는 문법을 받습니다.
- 과제 없이 바로 물어보려면 왼쪽 위의 "새로 만들기"에서 "새 대화"를 고르거나 Ctrl+N을 누릅니다. 앱을 켜면 이 새 대화 화면에서 시작합니다. 입력 칸에 첫 글을 쓰고 모델만 고르면 글이 바로 대화에 보이고, 에이전트가 켜지는 대로 답합니다. 일반 대화는 탭 줄 없이 대화 하나만 크게 보이고, 오른쪽 위 "작업 현황"으로 진행 상황과 파일을 봅니다. 일반 대화 폴더에는 과제 목적이나 작업기록 없이 바로 답하는 규칙이 깔립니다. 일이 커지면 "과제로 옮기기"로 대화와 그 대화에서 만든 파일을 과제로 옮겨 이어 갑니다. 일반 대화는 과제 폴더 위치의 `대화` 폴더를 쓰고, 왼쪽 "최근 대화"에 최근 것부터 보입니다(과제의 대화는 과제 아래에만 보입니다). 닫은 대화를 누르면 이전 대화를 이어서 엽니다. 대화 옆의 ✕로 지운 대화는 목록 아래 "지운 대화"에서 되살리거나 완전히 지울 수 있습니다. 대화 제목 옆의 폴더 아이콘을 누르면 대화 폴더가 열립니다. "검색"(Ctrl+K)은 과제의 대화와 일반 대화의 제목, 질문, 답에서 낱말을 찾습니다.
- 에이전트는 `add_worklog` 도구로 작업기록을 남기며, 날짜와 시각, 작업자는 SAIA가 채웁니다.
- 왼쪽 아래의 "모델 상태"에는 연결된 모델의 수가 표시됩니다. 창을 열면 바로 사용할 수 있는 "연결된 모델"과 로그인이나 설정이 남은 "준비가 필요한 모델"로 나뉘어 보이며, 모델마다 설치 상태와 로그인 상태, 계정 사용량(Claude, Codex)을 확인할 수 있습니다. 설치되지 않았거나 서버 주소를 입력하지 않은 모델은 새 대화 창의 선택 목록에 나타나지 않습니다.
- "내 도구"에서는 스킬(SKILL.md가 들어 있는 폴더, `.skill`, `.zip`)을 설치하고 MCP 서버를 추가합니다. 둘 다 에이전트별로 고를 수 있습니다. MCP 서버는 주소(`https://…`), 서버를 켜는 실행 명령(예: `uvx korean-stat-mcp`), 또는 서버 안내서의 설정 JSON을 붙여 넣고, 키가 필요하면 추가 설정 칸에 `KOSIS_API_KEY=…`나 `Authorization: Bearer …`로 적습니다. 추가하면 SAIA가 연결을 확인하고 찾은 도구 개수를 보여 줍니다. 키는 이 PC의 SAIA 폴더에만 저장합니다. 설치한 도구는 새로 여는 대화부터 사용할 수 있습니다.
- SAIA는 과제마다 파이썬 가상환경을 하나씩 만들고(`runtime\venvs`), 에이전트가 사용하는 `python`과 `pip`가 그 환경을 가리키도록 설정합니다.
- 프로그램을 종료했다가 다시 실행해도 닫지 않은 대화는 다시 나타나며, 글을 보내면 이전 대화에 이어서 다시 실행됩니다.
- 화면 오른쪽 위의 "한 / EN"을 누르면 화면의 글을 한국어와 영어로 바꿀 수 있습니다. 언어를 바꾸어도 보던 대화와 입력 중인 글은 그대로 남습니다. 처음에는 브라우저의 언어 설정을 따릅니다. 영어 화면에서 만든 과제에는 영어 규칙 파일(`templates\project-en`)이 들어갑니다.

## 설정

설정은 세 단계로 적용됩니다. 코드에 정한 기본값에 설정 묶음(`profile` 폴더)을 먼저 적용하고, 그 위에 개인 설정(`saia.json`)을 적용합니다. 개인 설정의 예는 `saia.example.json`에 있습니다.

| 키 | 뜻 |
|---|---|
| `port` | 화면 주소의 포트(기본 8791) |
| `app_window` | 앱 창 방식: `auto`(WebView2가 있으면 SAIA 자체 창, 없으면 Edge나 Chrome 앱 창), `webview`, `browser` |
| `app_browser` | Edge나 Chrome 앱 창을 열 브라우저의 실행 파일(비워 두면 Edge, Chrome 순서로 찾음) |
| `work_root` | 새 과제를 만드는 기본 위치(비워 두면 사용자 폴더의 `saia-work`, 기관 판은 도구 이름 앞부분을 따라 `kira-work` 등) |
| `local_model` | 로컬 모델의 이름, 설명, 서버 주소, 모델, 외부로 나가지 않는 서버인지 여부 |
| `roles` | 새 과제의 기본 역할(`main`, `worker`, `review`) |
| `agents` | 사용할 에이전트와 실행 명령. Gemini(Antigravity CLI)를 사용하려면 `"gemini": {}`를 추가합니다. |
| `gate_url`, `gates` | 모든 대화에 연결할 MCP 서버(게이트)의 주소와 이름 |
| `api_key_env`, `api_key_file` | 로컬 모델 서버와 게이트에 보낼 키를 담은 환경 변수의 이름과 파일 |
| `relay_limit`, `role_limits` | 사람의 질문 하나에 대해 다른 대화나 역할에 일을 맡길 수 있는 횟수 |

### 설정 묶음(기관에서 사용할 때)

기관에서 여러 사람이 같은 설정으로 사용하려면 SAIA 폴더 안에 `profile` 폴더를 만들고 `profile.json`을 넣습니다. 이 파일에는 개인 설정과 같은 키에 더해 다음 항목을 지정할 수 있습니다.

| 키 | 뜻 |
|---|---|
| `brand` | 화면에 표시할 이름(`name`), 부제(`subtitle`), 로고 파일(`logo`, 어두운 화면용 `logo_dark`), 앱 아이콘(`icon`, .ico. 바로가기, 앱 창, 브라우저 탭에 씀). 파일 경로는 `profile` 폴더를 기준으로 합니다. |
| `labels` | 과제의 '쓸 수 있는 모델' 선택지 이름(`external_ok`, `local_only`)과 로컬 모델을 소개하는 말(`local_kind`) |
| `labels_en` | 영어 화면에서 사용하는 같은 이름 |
| `tool_prefix` | 에이전트에게 보이는 도구 이름의 앞부분(기본 `saia`, 예: `saia-chat`) |
| `state_dir` | 과제 폴더 안에 두는 내부 기록 폴더의 이름(기본 `.saia`) |
| `grade_rules` | 과제의 '쓸 수 있는 모델' 선택에 따라 규칙 파일에 넣을 문장 |

`profile\templates\project` 폴더가 있으면 새 과제의 규칙 파일을 그 폴더의 틀로 만듭니다. 틀에는 `{{name}}`, `{{purpose}}`, `{{grade_label}}`, `{{grade_rule}}`, `{{gate_rule}}`, `{{app}}`, `{{chat_tool}}`, `{{state_dir}}`, `{{date}}`를 사용할 수 있습니다. 환경 변수 `SAIA_PROFILE`로 다른 위치의 설정 묶음 폴더를 지정할 수도 있습니다. `profile` 폴더와 개인 설정 파일은 저장소에 올라가지 않습니다.

기관은 설정 묶음을 프로그램 안에 넣어 자기 이름의 Windows 프로그램을 만들 수도 있습니다. exe는 설정 묶음의 앱 이름으로 만들면서 `profile` 폴더를 함께 묶고(예: `.github/workflows/build-exe.yml`의 PyInstaller 명령에 `--name KIRA --add-data "profile;profile"`), 설치 프로그램은 그 이름과 고유 번호, 아이콘으로 만듭니다(`iscc /DAppName=KIRA "/DAppGuid={{...}" /DIconFile=... installer\saia.iss`). 이렇게 만든 프로그램은 개인 설정을 `앱 이름.json`(예: `kira.json`)에 두고, 자기 폴더에 설치되므로 SAIA와 함께 설치할 수 있습니다. 둘을 동시에 켜려면 설정 묶음에서 `port`를 다르게 둡니다.

## 주의할 점

- `runtime` 폴더에는 Claude와 Codex의 로그인 정보, 키, 대화 기록이 들어 있습니다. SAIA를 다른 사람에게 전달할 때는 이 폴더를 반드시 빼야 합니다.
- 로컬 모델 서버의 키는 설정 파일에 기록하지 않습니다.
- '로컬 모델만' 과제에서는 외부로 나가지 않는 서버로 지정한 로컬 모델만 열 수 있으며, 외부 에이전트로 글을 넘길 수 없습니다.

## 파일 구성

| 파일 | 내용 |
|---|---|
| `saia.py` | 화면 서버와 에이전트 연결(ACP) |
| `saia_bridge.py` | http 연결을 지원하지 않는 에이전트(Gemini)에 게이트와 대화 연결 도구를 연결하는 중계 프로그램 |
| `web\index.html`, `web\saia-mark.svg`, `web\saia-mark-dark.svg` | 화면과 기본 심볼(밝은 화면용, 어두운 화면용) |
| `web\saia-icon.svg`, `web\saia-icon-*.png`, `web\saia.ico` | 앱 아이콘(앱 창과 브라우저 탭에는 크기별 PNG, 바로가기에는 ICO) |
| `web\i18n.js`, `web\i18n-en.js` | 화면의 글을 영어로 바꾸는 코드와 영어 사전 |
| `templates\project\`, `templates\project-en\` | 새 과제에 넣는 규칙 파일의 틀(한국어, 영어) |
| `docs\logo-light.svg`, `docs\logo-dark.svg` | 가로형 로고(밝은 화면용, 어두운 화면용) |
| `saia.example.json` | 개인 설정의 예 |
| `install.bat`, `run.bat`, `check.bat` | 설치, 실행(명령 창과 브라우저 탭으로 실행), 연결 점검 |
| `create-shortcut.bat` | 바탕화면과 시작 메뉴에 앱 바로가기 만들기 |
| `tests\` | 시험용 가짜 에이전트로 서버 기능을 확인하는 시험(`python tests\run_mock.py` 등), SAIA.exe, 앱 창, 설치 프로그램 점검(`exe_smoke.py`, `webview_smoke.py`, `setup_smoke.py`), README 화면 사진(`readme_shots.py`, 가상 예시 자료) |
| `docs\screenshots\` | README에 넣은 화면 사진 |
| `installer\` | 설치 프로그램 스크립트(`saia.iss`, Inno Setup), SAIA.exe의 버전 정보(`make_version.py`), 릴리스 안내문 |
| `.github\workflows\build-exe.yml` | GitHub(Windows)에서 SAIA.exe와 설치 프로그램을 만들고 시험한 뒤 릴리스에 붙임 |
| `CODE_SIGNING.md` | 코드 서명 정책(Code signing policy) |
| `LICENSE` | 라이선스 전문(Apache License 2.0) |
| `README.md` | 이 문서의 영문판 |

## 코드 서명 정책(Code signing policy)

Windows용 릴리스 파일은 이 저장소의 소스로 GitHub Actions에서 만듭니다. 릴리스 파일에는 아직 코드 서명이 없습니다. 만드는 방법과 서명, 릴리스 승인자, SAIA가 네트워크로 보내는 정보는 [Code signing policy](CODE_SIGNING.md)(영문)에 적었습니다.

## 라이선스

SAIA는 [Apache License 2.0](LICENSE)에 따라 배포됩니다.

답 안의 화면 글을 읽는 `web/view-lang.js`는 Thesys Inc.의 OpenUI 언어 처리 부분(@openuidev/lang-core, MIT 라이선스, [web/openui-LICENSE.txt](web/openui-LICENSE.txt))과 zod(MIT 라이선스, [web/zod-LICENSE.txt](web/zod-LICENSE.txt))를 `tools/viewlib`에서 SAIA의 부품 목록과 함께 묶은 파일입니다. 화면을 그림으로 바꾸는 `web/html-to-image.js`는 html-to-image(MIT 라이선스, [web/html-to-image-LICENSE.txt](web/html-to-image-LICENSE.txt))입니다.

Copyright 2026 cgsong82 (S&J AI Atelier)
