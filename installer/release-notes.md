## What's new in {version}

- The number check skips more numbers that are not values from the data: age ranges written with a tilde ("0~14세", "15~64세"), the base of a rate ("100명당"), and thresholds ("40%를 넘습니다", "20% 이상"). In a KOSIS test these had been reported as not found, or matched to an unrelated value.

### Earlier in 0.6.2

- In an answer, only numbers not found in the lookup results are marked (amber). Numbers that match are underlined only while the source details are open, or show their match when you hover. A match means the same number appears in the results, not that it was put in the right row or column, so it is no longer shown on every number.
- A table in an answer gets one line under it instead of marks on every cell, for example "All 6 numbers in this table match the results of call 2", or how many were not found.
- The line under the answer now reads like a source note in a report: "출처: 국가통계포털(KOSIS), 「장래인구추계」(DT_1BPA002) · retrieved … · 2 calls". The table numbers come from the lookups that returned data; tables only looked up for their structure are left out.

### Earlier in 0.6.1

- The source line works better with MCP servers that are not data gates, such as KOSIS. It names the source the result gives (for KOSIS, "국가통계포털(KOSIS), 「장래인구추계」") instead of only the server name, and the result column shows the table title and row count instead of the notice text the server puts at the top.
- Numbers are matched more strictly. Codes in the result (such as classification code `31`) are not treated as values, calls that return data are checked before calls that describe tables or search, and an age range such as "65세 이상" is not checked. A whole number written without "약" must equal a value in the result; 31 no longer matches 31.3.
- In the details, numbers not found come first, and matched numbers are grouped by call. When the answer writes a value in another form, the value from the result is shown in brackets, as in 174만 (1,737,745).

### Earlier in 0.6

- Source line under answers. When an agent answers with numbers from a data gate (demand DB, supply DB and others) or from an MCP server you added in My tools (KOSIS, for example), a line under the answer shows the source, when it was retrieved and how many calls were made, with two counts: numbers that match the data and numbers not found in it.
- In the answer, numbers that match a lookup result are underlined in green; hover to see which call and value they match. Numbers not found are shaded in amber. They are not values in this lookup's results as written; the agent may have calculated them or written them in. Years, dates, list and note numbers, and numbers used in the lookup conditions are not checked.
- Unit and percent forms are matched: 174만 matches 1,737,745 and 12.5% matches 0.125, within half of the last digit written.
- Click the line to open the details: each call with its conditions, result, data release and retrieval time, the number check, and the notes the gate attached. "View raw record" shows the full record the gate returned, and "Copy source" copies a line such as "출처: 수요 DB(인구·가구 v3), 2026-12-11 조회" for a report.
- An answer that has numbers but made no data lookup gets a faint line, "N numbers written without a data lookup", listing them.
- For an MCP server that is not a gate, the release and notes are empty unless the result carries them.

### Earlier in 0.5

- A message you send is cleared from the input box right away. In general chats it could reappear in the box after sending, because the screen was redrawn while the message was on its way.
- Claude inside SAIA no longer keeps its own memory files, which other agents could not use and the screen did not show. When you ask an agent to remember something, it saves it with the memory tool, so it appears in "My instructions and memory" with a notice in the chat. Your personal Claude Code outside SAIA is not affected.


- "My rules" from 0.5.2 is now "My instructions and memory" at the bottom left. Instructions are one free text box, like the instructions in Claude's settings; what you wrote in 0.5.2 is kept as it is.
- "Add md file" attaches files such as a style guide. They go into every chat with your instructions. Above 8,000 characters in total SAIA warns you, because every chat reads them; instructions needed only sometimes are better as a skill in My tools.
- "Instructions" next to "Activity" at the top of a chat opens your instructions on the right, where you can read and edit them. "Open in default app" opens them in Notepad, VS Code or another app; changes made there are picked up when the next chat opens.
- Memory: when you tell an agent to keep doing something from now on, it saves one sentence to your memory and the chat shows a notice with Undo and Move to instructions. Memory goes into every new chat, after your instructions. Agents can also update or merge saved items.
- Memory is limited to 4,000 characters in total and 200 per item. When it is full, the agent is asked to merge or remove items instead of adding more. You can see, add, edit and delete items in the window, and turn memory off (saved items are kept but not used).
- Instructions and memory stay on your PC and are not part of an installer you share. Worker and review chats do not change your memory.

- You choose which agents get your instructions (Claude, Codex, the local model). SAIA writes them into each agent's instruction file in the SAIA folder, in a marked section, and leaves anything else in that file as it is.
- A bookmark button under your message, and under an answer, adds a line to your instructions. Under an answer, select the sentence first. You can edit the line before adding it.
- The settings of a chat have the same names everywhere: on the new chat screen, in the menu of an open chat, and in the new chat window of a project. On the Korean screen they are 모델 (model), 추론 수준 (reasoning), 울트라코드 (Ultracode) and 모드 (mode). The values keep the names the agent gives them, such as High, On or Auto.
- The new chat window of a project has an Ultracode column when the chosen agent offers it, so a project chat can start with Ultracode on or off.
- On the new chat screen, after choosing an agent you can choose its model, reasoning, Ultracode and mode, the same way as inside a chat. The chat starts with these settings.
- Hover over the ⓘ next to Ultracode to see what it does.
- Menus for these settings open above or below the button, wherever there is more room.

### Earlier in 0.4

- The new chat screen shows the SAIA logo and a greeting, with a larger input box.
- A ＋ in the input box attaches files to the first message. Files can also be dropped on the box or pasted.
- A folder button under the box chooses where the chat starts: no project (a general chat), one of your projects, a new project, or an existing folder. A chat started in a project opens under that project and follows its rules and role settings.
- The model choice sits at the right under the box.
- "Deleted chats" has an ✕ next to "Restore" that deletes a chat permanently, after a confirmation. Files made or attached in the chat stay in the folder.
- Switching between 한 and EN keeps you in the chat you were in, with the Activity panel and the text you were typing, instead of going back to a new chat.
- The input box shows a scrollbar only when the text is taller than the box, and the scrollbar is thin and light.
- The Korean screen now says 대화 for every chat, in projects as well as in Recent chats (it used to say 채팅 in projects). The English screen is unchanged.
- Each chat under "Recent chats" has an ✕ that deletes it. A deleted chat is kept, and "Deleted chats" under the list brings it back.
- In a project, the "+N" next to a chat tab shows the chats it delegated as tabs, the same as "+N" in the sidebar. Click it again (−) to hide them.
- A folder icon next to the chat title opens the chat's folder, instead of showing the full path. Hover over it to see the path.
- The plain "Connected" line no longer appears when a chat starts. Lines with something to say, such as a resumed session or the number of gates, still appear.
- SAIA opens on the new chat screen when it starts.
- In a new chat, your first message shows right away and the agent answers as soon as it has started (or after you sign in), instead of the message appearing only after the agent is ready.
- General chats have "Activity" at the top right again, for the progress, inputs and outputs of the chat.
- The general chat folder now gets its own rules: answer directly, with no project purpose file and no work log. Folders made by 0.4.4 and 0.4.5, which had project rules, are switched over, and the purpose and work log files made there are removed if they were not edited.
- The note "created a Python virtual environment for this project" no longer appears in general chats.
- Fixed: after closing and reopening SAIA, chats could show "the agent stopped (exit code None)". Closing the app no longer writes this into the chats.
- General chats are simpler: "New chat" (or Ctrl+N) opens a start screen with one input box and a model choice, and the chat begins when you send the first message. A general chat shows one conversation without the tab bar; its title is at the top.
- "Move to project" at the top of a general chat moves the chat, the files made or attached in it, and the chats it delegated to, into a project of your choice. The chat then continues under that project; if the agent cannot reload its session in the new folder, SAIA passes the earlier conversation along as text.
- SAIA keeps at most two idle general chats running and closes older ones; clicking one under "Recent chats" reopens it.
- "New" has "New chat" for a general chat outside any project, and "New project"; general chats use a `Chats` folder (`대화` in Korean) and appear under "Recent chats", while project chats stay under their project.
- The sidebar has "New" and "Search" (Ctrl+K) at the top, then "Projects" and "Recent chats", each with an icon. Search finds words in titles, questions and answers and opens the chat.
- Views in answers are drawn in a research-report style: numbered figures and tables, units, notes and sources, key figures, right-aligned numbers, and a chart with bars and a line on two axes.
- The buttons under a view are "Copy" (picture, tables and chart values, or code) and "Send to artifacts", which saves the view as HTML in the results folder and opens it on the right, where it can also be saved as a picture (PNG).
- A chat that drew views before the update is told once, before its next question, to get the new view guide.
- Views follow the app's light or dark theme, and scrollbars are thin and gray.
- Right after an update, the app no longer keeps using an old copy of its translation file.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins. From this version on, you can also update from "Version" at the bottom left.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
