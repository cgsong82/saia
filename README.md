<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo-light.svg" alt="SAIA, S&J AI Atelier" width="420">
  </picture>
</p>

# SAIA (S&J AI Atelier)

English | [한국어](README.ko.md)

SAIA lets Claude, Codex and a local model work together in one project folder, each in its own role. The chat that you open, called the main chat, leads the work. On its own, it passes large repetitive tasks to a worker model and asks a review model to check the results. The screen and the server both run on your PC, and the server uses only the Python standard library.

SAIA connects to agents through the Agent Client Protocol (ACP), a standard protocol for agents. Claude and Codex sign in with their own subscription accounts. A local model connects through OpenCode, and any server that accepts OpenAI-style requests can be used (Ollama, LM Studio, vLLM and others).

![The main chat hands the occupation coding to the worker model and shows the result chart on the right](docs/screenshots/main-en.png)

*The main chat hands a large coding task to the worker model and shows the chart it made on the right. All numbers come from a fictional sample.*

## Requirements

- Windows 10 or 11
- Python 3.10 or later, to run SAIA from source (SAIA.exe does not need it, except for per-project Python environments)
- Node.js (npm), to install the Claude and Codex connectors and OpenCode
- An account for each agent you plan to use: a Claude subscription for Claude and a ChatGPT subscription for Codex (one of the two is enough)
- Optional: a local model server that accepts OpenAI-style requests, on your PC or inside your organization

## Install and run

You can install SAIA as a Windows program or run it from source with Python.

### Windows program (installer)

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-<version>.exe` from [Releases](https://github.com/cgsong82/saia/releases) and run it. SAIA is installed for your user account only (in `%LOCALAPPDATA%\Programs\SAIA`), so no administrator rights are needed. Release files are not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway".
3. Start SAIA from the Start menu or the desktop shortcut. SAIA opens in its own window, drawn by WebView2, the web engine built into Windows. You can pin it to the taskbar like any other app, and closing the window stops SAIA. On a PC without WebView2, SAIA opens in an Edge or Chrome app window instead.
4. Open "Models" at the bottom left and press "Install" to install the connectors in a new window. When it finishes, press "Check again" and sign in to Claude and Codex.

"Version" at the bottom left shows the installed version. When a new version is out, it shows "New version" and a button that downloads the new installer, closes SAIA, installs the update and opens SAIA again. Settings and sign-ins are kept. SAIA keeps its settings, sign-ins and records in the install folder. To remove SAIA, open Settings, Apps, Installed apps and uninstall SAIA. The uninstaller asks whether to delete the settings and sign-in data as well. Files in your project folders stay.

Each release also includes `SAIA.exe`, the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

### From source

1. Download this repository and put it in any folder.
2. Run `install.bat` once. It installs the programs that connect Claude and Codex to SAIA (ACP adapters), the Codex CLI used for Codex sign-in, and OpenCode. It then checks the connections.
3. Run `run.bat`. A command window opens, and SAIA opens in your browser. Closing the command window stops SAIA.
4. Sign in to Claude and Codex once. Use the "Sign in" button in the Models window, or the sign-in button that appears when you first open a chat. A new window opens, and you finish signing in in your browser. SAIA keeps its sign-in data and records in the `runtime` folder, so they do not mix with your own Claude Code or ChatGPT records.

`check.bat` only tests the connections to the agent programs, the local model server and the gates (the MCP servers set in the settings).

#### Use SAIA as an app

Run `create-shortcut.bat` once to add a SAIA icon to the desktop and the Start menu. The icon starts the server in the background without a command window and opens a SAIA window without an address bar. From source, this is an app window of Edge or Chrome; if you install pywebview (`pip install pywebview`), SAIA opens its own WebView2 window as the Windows program does. Closing this window also stops the server and the agents. If SAIA is already running, the icon opens one more window.

The app window keeps its screen settings in `runtime\webview` (or `runtime\app-window` for the Edge or Chrome window), so it does not share sign-ins or history with the browser you normally use. When SAIA runs without a command window, it writes its log to `runtime\logs\app.log`. If another program already uses the same port, SAIA does not start and shows a message. In that case, change `port` in `saia.json` to another number.

## Connect a local model

![The Models window lists connected models with their sign-in state and account usage](docs/screenshots/models-en.png)

Open "Models" at the bottom left, click "Settings" on the local model line, and fill in these fields.

| Field | What to enter |
|---|---|
| Name | The name shown on screen (for example, Qwen or DeepSeek) |
| Server address | `http://127.0.0.1:11434/v1` (Ollama), `http://127.0.0.1:1234/v1` (LM Studio), `http://server-address:8000/v1` (vLLM) |
| Model | The model name that the server provides. "Test connection" lists the models on the server. |
| Key | Only for servers that need a key. SAIA stores the key in `runtime\api_key.txt`, not in the settings file. |
| This server keeps data inside | Check this box if the server runs on your PC or inside your organization. Only models with this box checked can be used in "Local models only" projects. |

New settings apply to chats that you open after saving. When you open a local model chat, SAIA updates `opencode.json` in the project folder to match the current settings and keeps any other entries that you added yourself. You can also set the key in the environment variable `SAIA_API_KEY`. If this variable is set, SAIA uses it first.

## How to use

![The new chat window sets the agent, model, reasoning level and mode for each role](docs/screenshots/new-chat-en.png)

- Create a project with "New", then "New project", at the top left. SAIA creates a folder named after the project and adds rule files (`CLAUDE.md`, `AGENTS.md`), `purpose.md`, `worklog.md` and a `results` folder. These names are the same on the Korean and English screens. To add a folder that you already have, use "Use an existing folder". SAIA does not change the files in that folder and adds only the rule files that are missing.
- When you create a project, choose its "Allowed models". "External models allowed" lets the project use every agent. "Local models only" uses only the local models marked as keeping data inside, so questions and file contents are not sent to outside servers.
- "＋ Chat" opens the new chat window. Set the title, the agent, model, reasoning level and mode for each role, and the reference folders, then open the chat. The window starts with the settings that you last used in that project.
- The roles are Main (this chat itself), Worker and Review. By default, Main is Claude, Worker is the local model and Review is Codex. The main chat assigns work with `ask_role` from the chat tool (`saia-chat`). If no worker chat is open, SAIA opens one. For each question from a person, the main chat can assign work to Worker up to 6 times and to Review once.
- When the main chat asks for a review, it checks the same result file itself while the review chat works. It then applies the "must fix" items from both checks and tells the person where the two checks disagreed and which one it followed.
- Worker chats stay hidden and appear only as a count next to the main chat name (for example, +2). Click +2 in the sidebar or on the tab to show them; click − on the tab to hide them again. A worker chat that is waiting for approval or sign-in always appears as a tab.
- The "Pass to another chat" button under an answer sends that answer to another chat in the same project. Text passed between chats is recorded in `.saia\conversation-log.md` in the project folder.
- The "＋" button under the input box attaches files or images (up to 10 at a time). SAIA saves attached files in the `attachments` folder of the project.
- Files that an agent creates appear as file buttons under the answer. The right panel shows HTML, image, PDF, Markdown and CSV files directly. For slides (pptx), Hangul documents (hwpx) and Word documents (docx), it shows the PDF with the same name, if there is one.
- Agents can draw key figures, charts (line, bar, horizontal bar, pie, and bars with a line on two axes), tables and follow-up buttons right in their answers, laid out like a research report. When an agent writes an `openui-lang` block, SAIA draws a view in its place, piece by piece while the answer streams in. Figures and tables get numbers such as Figure 1 and Table 1, units, notes and sources, and numbers are right-aligned with thousands separators. The copy button under the view copies it as a picture (for Hangul or PowerPoint), copies its tables and chart values (for Excel or Hangul), or copies the code. "Send to artifacts" saves the view in `results` as an HTML file that opens without internet access and opens it on the right, where it can also be saved as a picture (PNG). SAIA reads the blocks with the language core of [OpenUI](https://openui.com) (@openuidev/lang-core, MIT license) and draws the views itself; everything is packed into SAIA, so no internet connection is needed. Agents get the syntax with the `chat_view_guide` tool of the chat connection.
- To ask something without a project, choose "New", then "New chat", at the top left, or press Ctrl+N. SAIA opens on this new chat screen when it starts. The ＋ in the box attaches files, and the folder button under the box chooses where the chat starts (no project, a project, or an existing folder). Type the first message and, under the box on the right, pick the agent and, as inside a chat or in a project's new chat window, its model, reasoning, Ultracode and mode; the message shows at once and the agent answers as soon as it has started. A general chat shows one conversation without the tab bar, with "Activity" at the top right for progress and files. The general chat folder gets rules for answering directly, without a project purpose or a work log. When the work grows, "Move to project" moves the chat and the files made in it into a project, where it continues. General chats use a `Chats` folder in the project location and appear under "Recent chats" on the left, newest first (project chats stay under their project). Clicking a closed chat reopens it; the ✕ next to a chat deletes it, and "Deleted chats" under the list brings it back or deletes it permanently; you can also select several and do this at once. The folder icon next to the chat title opens the chat folder. "Search" (Ctrl+K) finds words in the titles, questions and answers of project chats and general chats.
- Agents write the work log with the `add_worklog` tool, and SAIA fills in the date, time and author.
- "Models" at the bottom left shows how many models are connected. Its window lists "Connected models", which are ready to use, and "Models that need setup", which still need sign-in or settings. For each model, it shows whether the model is installed and signed in, and the account usage for Claude and Codex. Models that are not installed or have no server address do not appear in the new chat window.
- "My tools" installs skills (a folder with SKILL.md, a `.skill` file or a `.zip` file) and adds MCP servers for each agent. For an MCP server, paste its address (`https://…`), the command that starts it (for example `uvx korean-stat-mcp`), or the settings JSON from the server's guide, and add keys on the extra settings line (`KOSIS_API_KEY=…` or `Authorization: Bearer …`). SAIA tests the connection and shows how many tools it found. Keys stay in the SAIA folder on your PC. Installed tools apply to chats that you open afterwards.
- "My instructions and memory" holds your own instructions for every chat and project, written in one box, plus md files you attach (a style guide, for example). Choose the agents that get them; SAIA writes them into each agent's instruction file in the SAIA folder and keeps them on your PC. A project's rules win where they differ. The bookmark button under a message or an answer (select a sentence first) adds a line. Agents save preferences you ask them to keep as memory (4,000 characters in total, 200 per item); each save shows a notice in the chat with Undo and Move to instructions.
- When an agent answers with results from a data gate or an MCP server added in My tools (KOSIS, for example), a source line appears under the answer: the source with its statistical table numbers, the retrieval time and the number of calls. Click the line to see each call's conditions, result, data version, notes and raw record, or to copy a source line for a report. SAIA does not check the numbers in the answer itself; to check them, open the raw record or ask a review chat to compare the answer with it.
- "Data" at the top of a project opens its data definitions (`definitions.md` in the project folder) on the right. List the data the project uses as rows of the table under "Data and versions" (Data | Version | Tables), and write notes, terms, and units and notation freely. SAIA sends the definitions to every chat in the project, whichever agent it uses, and again when they change. The source details under an answer compare the lookups with this table, flag a different version or a table not in the list, and can add the data an answer used. Ask an agent to edit the definitions and it will; the chat shows the changed lines for that turn. If the definitions have no such table, the change notice and the Data pane say so, and a button puts a request to fix it in the input box.
- SAIA creates one Python virtual environment for each project (`runtime\venvs`) and points the agents' `python` and `pip` to it.
- Chats that you did not close come back after you restart SAIA. When you send a message, the chat starts again and continues the earlier conversation.
- "한 / EN" at the top right switches the screen between Korean and English and keeps the chat you are in and the text you are typing. At first, SAIA follows the browser language. Projects created on the English screen get English rule files (`templates\project-en`).

## Standing projects

A standing project keeps long-running work, such as a report updated on a regular cycle, on an always-on Linux server instead of one PC. Several people work on it, each with their own key, and agents can work on it too. It holds:

- **Managed tables**: CSV files that change only through approved proposals. A note next to each table gives its title, key column, area and the meaning of each column.
- **Proposals**: changes that wait for the owner of their area. A proposal can carry a table change, which is shown cell by cell (now and new value) and applied to the table when the proposal is approved. People can comment on a proposal, and the person who raised it can withdraw it.
- **Decision log**: who approved or rejected what, with the note they left.
- **Backlog**: data, checks and definitions found missing along the way. No approval needed.
- **Issues**: rounds of the work (for example one report) with a data cutoff, a publication date and stages. Freezing an issue keeps a copy of every managed table as it was.
- **Scheduled jobs**: scripts or a local model that run on a schedule and raise proposals and backlog items on their own. What they propose still waits for approval.

Every record is a small file, and the server keeps the history in git.

### Set up the server

The server is `saia_runner.py` from this repository (Python 3.9 or later, standard library only; git is optional).

```sh
mkdir -p /srv/saia && cp saia_runner.py /srv/saia/
python3 /srv/saia/saia_runner.py --root /srv/saia add-member Song --admin     # prints the key once
python3 /srv/saia/saia_runner.py --root /srv/saia add-member Kim
python3 /srv/saia/saia_runner.py --root /srv/saia new-project indicators --name "Indicator review" --purpose "Regular indicator review" --leads Song
python3 /srv/saia/saia_runner.py --root /srv/saia serve --host 127.0.0.1 --port 8790
```

The server keeps only a hash of each key; adding the same name again gives a new key. `members` lists people and `remove-member` removes one. A proposal in an area waits for that area's owners; without owners, the project leads decide; admins can always decide. Leads set the owners, stages and tables from the app. To keep the server running, register it as a systemd service, with `User` set to the account that owns `/srv/saia`. The API has no TLS: keep it on 127.0.0.1 and reach it through an SSH tunnel, or put it behind a reverse proxy with HTTPS.

```ini
[Unit]
Description=SAIA standing server
After=network.target

[Service]
User=saia
ExecStart=/usr/bin/python3 /srv/saia/saia_runner.py --root /srv/saia serve --host 127.0.0.1 --port 8790
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

### Scheduled jobs

A job is a file `projects/<id>/jobs/<job>.md` on the server, with a header and, for a local model job, the instructions as its body:

```text
---
title: Weekly release check
every: weekly mon 07:00     # manual, hourly, daily 07:00, weekly mon 07:00 or monthly 1 07:00 (KST)
kind: script                # script, or llm for the local model
run: watch.py               # for a script: a file in jobs/ (.py runs with Python, .sh with bash)
area: income
tables: indicators          # for llm: the tables to send (all when empty)
---
```

A script job gets the paths of the project, its tables and its inboxes in environment variables (`SAIA_PROJECT_DIR`, `SAIA_TABLES`, `SAIA_INBOX_PROPOSALS`, `SAIA_INBOX_BACKLOG`) and raises items by writing Markdown files to the inboxes. A local model job sends the instructions, the tables and the open items to an OpenAI-compatible server set in `runner.json` at the root (`{"llm": {"base_url": "http://127.0.0.1:8000/v1", "model": "...", "api_key_env": "SAIA_RUNNER_LLM_KEY"}}`) and files the proposals and backlog items the model returns. `run-job <project> <job>` runs a job once from the command line. A proposal can also name a script to run once it is approved (`apply: <script>` in its header).

### Use it from SAIA

In SAIA, choose "New", then "Connect to a standing server", and enter the server address and your key. The key stays in the `runtime` folder on your PC. Standing projects appear at the top of the sidebar with the number of proposals you decide. Each has the tabs Overview (counts, the current issue and its stages, proposals you decide, owners, recent activity), Proposals, Managed tables (search, sort, click a row to propose a change, export to Excel), Backlog, Scheduled jobs (run now, runs and their logs) and Decision log (with frozen copies of the tables).

"Link projects on this PC" (under Settings) gives the agents in a project on your PC three tools: `standing_tables` to read the managed tables, `propose_change` for changes (with `table_patch` for a table change) and `add_backlog`. They are told to propose changes instead of making them. Tables exported to Excel go to the linked project's `results` folder. Agents on the server can also drop a proposal or a backlog item as a Markdown file into `projects/<id>/inbox/proposals/` or `inbox/backlog/`; a table change goes in a fenced `saia-patch` block (see the project's README.md on the server).

## Settings

Settings are applied in three layers. SAIA starts from the defaults in the code, applies the settings bundle (the `profile` folder), and then applies your personal settings (`saia.json`). `saia.example.json` shows an example of personal settings.

| Key | Meaning |
|---|---|
| `port` | Port of the screen address (default 8791) |
| `app_window` | App window: `auto` (SAIA's own WebView2 window when available, otherwise an Edge or Chrome app window), `webview` or `browser` |
| `app_browser` | Browser program for the Edge or Chrome app window (if empty, SAIA looks for Edge, then Chrome) |
| `work_root` | Default location for new projects (if empty, `saia-work` in your user folder; an organization build uses its own tool prefix, such as `kira-work`) |
| `local_model` | Name, description, server address and model of the local model, and whether the server keeps data inside |
| `roles` | Default roles for new projects (`main`, `worker`, `review`) |
| `agents` | Agents to use and their commands. To use Gemini (Antigravity CLI), add `"gemini": {}`. |
| `gate_url`, `gates` | Address and names of the MCP servers (gates) attached to every chat |
| `api_key_env`, `api_key_file` | Name of the environment variable and the file that hold the key sent to the local model server and the gates |
| `relay_limit`, `role_limits` | How many times a chat can pass work to other chats or roles for one question from a person |
| `standing_url` | Address of the standing server to show in the connection window (each person still enters their own key) |

### Settings bundle (for organizations)

To give many people in an organization the same settings, create a `profile` folder inside the SAIA folder and put `profile.json` in it. This file accepts the same keys as the personal settings, plus the following.

| Key | Meaning |
|---|---|
| `brand` | Name (`name`), subtitle (`subtitle`), logo files (`logo`, and `logo_dark` for the dark screen) and app icon (`icon`, .ico, used for shortcuts, the app window and the browser tab) shown on screen. File paths are relative to the `profile` folder. |
| `labels` | Names of the "Allowed models" choices (`external_ok`, `local_only`) and the phrase that describes the local model (`local_kind`) |
| `labels_en` | The same names for the English screen |
| `tool_prefix` | Start of the tool names that agents see (default `saia`, as in `saia-chat`) |
| `state_dir` | Name of the internal record folder inside each project folder (default `.saia`) |
| `grade_rules` | Text added to the rule files for each "Allowed models" choice |

If a `profile\templates\project` folder exists, SAIA uses it as the template for the rule files of new projects. Templates can use `{{name}}`, `{{purpose}}`, `{{grade_label}}`, `{{grade_rule}}`, `{{gate_rule}}`, `{{app}}`, `{{chat_tool}}`, `{{state_dir}}` and `{{date}}`. The environment variable `SAIA_PROFILE` can point to a settings bundle folder in another location. The `profile` folder and personal settings files are not committed to the repository.

An organization can also build its own Windows program from SAIA with the settings bundle packed inside. Build the exe under the bundle's app name with the `profile` folder added (for example `--name KIRA --add-data "profile;profile"` in the PyInstaller command of `.github/workflows/build-exe.yml`), and build the installer with that name, its own app id and icon (`iscc /DAppName=KIRA "/DAppGuid={{...}" /DIconFile=... installer\saia.iss`). Such a program keeps its personal settings in `<app name>.json` (for example `kira.json`), installs into its own folder and can be installed next to SAIA. Give it a different `port` in the bundle so that both can run at the same time.

## Cautions

- The `runtime` folder holds the Claude and Codex sign-in data, keys and chat records. Remove this folder before you give SAIA to anyone else.
- Do not write the local model server key in a settings file.
- In "Local models only" projects, you can open only local models marked as keeping data inside, and you cannot pass text to outside agents.

## Files

| File | Contents |
|---|---|
| `saia.py` | Screen server and agent connection (ACP) |
| `saia_bridge.py` | Relay that connects the gates and the chat tool to agents without HTTP support (Gemini) |
| `saia_runner.py` | Standing server for standing projects, run on an always-on Linux server (standard library only) |
| `web\index.html`, `web\saia-mark.svg`, `web\saia-mark-dark.svg` | Screen and default symbol (light and dark screens) |
| `web\saia-icon.svg`, `web\saia-icon-*.png`, `web\saia.ico` | App icon (PNG in several sizes for the app window and browser tab, ICO for shortcuts) |
| `web\i18n.js`, `web\i18n-en.js` | Code that switches the screen to English, and the English dictionary |
| `templates\project\`, `templates\project-en\` | Templates for the rule files of new projects (Korean, English) |
| `docs\logo-light.svg`, `docs\logo-dark.svg` | Horizontal logo (light and dark screens) |
| `saia.example.json` | Example of personal settings |
| `install.bat`, `run.bat`, `check.bat` | Install, run (with a command window and a browser tab) and connection check |
| `create-shortcut.bat` | Creates app shortcuts on the desktop and in the Start menu |
| `tests\` | Tests that check server functions with fake agents (`python tests\run_mock.py` and others), the SAIA.exe, app window and installer checks (`exe_smoke.py`, `webview_smoke.py`, `setup_smoke.py`) and the README screenshots (`readme_shots.py`, fictional sample data) |
| `docs\screenshots\` | Screenshots used in the README |
| `installer\` | Installer script (`saia.iss`, Inno Setup), version information for SAIA.exe (`make_version.py`) and release notes |
| `.github\workflows\build-exe.yml` | Builds SAIA.exe and the installer on GitHub (Windows), tests both and attaches them to each release |
| `CODE_SIGNING.md` | Code signing policy |
| `LICENSE` | Full text of the license (Apache License 2.0) |
| `README.ko.md` | This document in Korean |

## Code signing policy

Windows release files are built by GitHub Actions from this repository. Release files are not code-signed yet. See the [Code signing policy](CODE_SIGNING.md) for how release files are built and signed, who approves releases, and what SAIA sends over the network.

## License

SAIA is released under the [Apache License 2.0](LICENSE).

`web/view-lang.js`, which reads the view blocks in answers, bundles the OpenUI language core by Thesys Inc. (@openuidev/lang-core, MIT license, [web/openui-LICENSE.txt](web/openui-LICENSE.txt)) and zod (MIT license, [web/zod-LICENSE.txt](web/zod-LICENSE.txt)) with SAIA's component list; it is built in `tools/viewlib`. `web/html-to-image.js`, which turns a view into a picture, is html-to-image under the MIT license ([web/html-to-image-LICENSE.txt](web/html-to-image-LICENSE.txt)).

Copyright 2026 cgsong82 (S&J AI Atelier)
