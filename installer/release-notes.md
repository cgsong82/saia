## What's new in {version}

- The number check under answers is gone. Since 0.6.4 SAIA compared each number in an answer, and in files made in that turn, with the lookup results. In use it marked correct numbers as "not found" or "value only" far more often than it caught a wrong one, and it took many fixes to keep up. The line under an answer now gives only the source, the retrieval time and the number of calls.
- Numbers in answers are no longer marked, tables get no summary line, and SAIA no longer keeps a lookup record in the project's internal folder. Answers written without a data lookup get no line.
- Unchanged: click the line to see each call's conditions, result, data version, notes and raw record, and to copy a source line for a report. The comparison with the project's data definitions (a different version, a table not in the list, "Add this data to the project") stays as it was. Agents are still asked to put a source note under each table and chart in result files and to say how calculated values were made.
- To check numbers in an answer, open "View raw record" under it, or ask a review chat to compare the answer with that record.

### Earlier in 0.6

- When Claude Code summarizes a long conversation on its own while the chat is idle, the chat no longer switches to "still working", gets no new-result dot, and does not show the summary as a tool row. One line records it instead, with the token counts before and after.
- Deleted chats can be restored or deleted permanently several at a time. In the Deleted chats window, tick the chats (click a row, Shift-click for a range, or Select all) and use "Restore selected" or "Delete selected permanently". Permanent deletion asks once for all of them.
- The dot for a chat with a result you have not looked at yet is green, and it sits at the right end of the row in the sidebar. Hovering the row shows the delete button in its place. Chats that are simply on have no dot; a dot shows working, waiting for permission, sign-in needed or stopped.
- A chat that is switched back on and continues its earlier session shows no notice. A notice appears only when the earlier session could not be continued and the conversation is passed on as text.
- Switching to another chat while a view in an answer is still loading no longer shows an error.
- The Korean screens say 버전 (version) everywhere they said 판. In English, the data definitions section is "Data and versions" with the columns Data, Version and Tables.

- Source line under answers. When an agent answers with results from a data gate or from an MCP server added in My tools (KOSIS, for example), a line under the answer gives the source in the form of a source note in a report, with the statistical table numbers used, the retrieval time and the number of calls. For an MCP server that is not a gate, the source name comes from the source line in its result, and notices the server puts at the top are left out of the result summary.
- Click the line to open the details: each call with its conditions, result summary, data version and retrieval time, and the notes the gate attached. "View raw record" shows what each tool returned, and "Copy source" copies the source line for a report.

- Data definitions for a project. "Data" at the top of a project opens its data definitions on the right: the data sources and versions the project uses, its terms, and its units and notation. They are kept in `definitions.md` in the project folder, and you can edit them there or in your default app.
- Data sources are listed in a table under "Data and versions", with the columns Data, Version and Tables. SAIA compares lookups with the rows of this table only; notes and terms can be written freely around it. "Edit" adds the table if the file has none.
- When a project's `definitions.md` is empty or missing, each chat gets the template once, so an agent asked to write the definitions uses this table. This is not shown in the chat.
- The definitions go to every chat in the project with the next message, whichever agent it uses, and again whenever they change. A short notice in the chat (with an outline icon) shows when they were sent.
- Agents may edit `definitions.md` when you ask them to. When the file changes during a turn, the chat shows a line with the number of lines added and removed; click it to see them, with a Copy button that keeps the + and - marks. Agents are told not to change the definitions on their own to fit an answer.
- When the definitions have no "Data and versions" table, for example after an agent wrote them in its own layout, the change notice and the Data pane say that SAIA cannot use them to check sources. "Ask to put it in the table" puts a request in the input box.
- The source details under an answer compare the lookups with the definitions: a version that differs from the one fixed for the project, a statistical table that is not in the list, or a data source that is not in the list. The source line shows how many differ. A version for a source whose results carry no version information, such as KOSIS, is shown as not checked.
- "Add this data to the project" appears when an answer used data or tables that are not in the list, and creates the file if needed. "Recheck against the definitions" appears when something differs and puts a request in the input box for you to send. In a general chat, the source details say that data definitions work in projects.
- Code blocks in answers and in md files have a Copy button.
- Instructions are opened from "My instructions and memory" at the bottom left, not from the right of a chat.

### Earlier in 0.5

- A message you send is cleared from the input box right away. In general chats it could reappear in the box after sending, because the screen was redrawn while the message was on its way.
- Claude inside SAIA no longer keeps its own memory files, which other agents could not use and the screen did not show. When you ask an agent to remember something, it saves it with the memory tool, so it appears in "My instructions and memory" with a notice in the chat. Your personal Claude Code outside SAIA is not affected.


- "My rules" from 0.5.2 is now "My instructions and memory" at the bottom left. Instructions are one free text box, like the instructions in Claude's settings; what you wrote in 0.5.2 is kept as it is.
- "Add md file" attaches files such as a style guide. They go into every chat with your instructions. Above 8,000 characters in total SAIA warns you, because every chat reads them; instructions needed only sometimes are better as a skill in My tools.
- "Open in default app" in "My instructions and memory" opens your instructions in Notepad, VS Code or another app; changes made there are picked up when the next chat opens.
- Memory: when you tell an agent to keep doing something from now on, it saves one sentence to your memory and the chat shows a notice with Undo and Move to instructions. Memory goes into every new chat, after your instructions. Agents can also update or merge saved items.
- Memory is limited to 4,000 characters in total and 200 per item. When it is full, the agent is asked to merge or remove items instead of adding more. You can see, add, edit and delete items in the window, and turn memory off (saved items are kept but not used).
- Instructions and memory stay on your PC and are not part of an installer you share. Worker and review chats do not change your memory.

- You choose which agents get your instructions (Claude, Codex, the local model). SAIA writes them into each agent's instruction file in the SAIA folder, in a marked section, and leaves anything else in that file as it is.
- A bookmark button under your message, and under an answer, adds a line to your instructions. Under an answer, select the sentence first. You can edit the line before adding it.
- The settings of a chat have the same names everywhere: on the new chat screen, in the menu of an open chat, and in the new chat window of a project. The Korean screen uses matching Korean names. The values keep the names the agent gives them, such as High, On or Auto.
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
- Switching between Korean and English keeps you in the chat you were in, with the Activity panel and the text you were typing, instead of going back to a new chat.
- The input box shows a scrollbar only when the text is taller than the box, and the scrollbar is thin and light.
- The Korean screen now uses the same word for chats in projects and in Recent chats. The English screen is unchanged.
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
- "New" has "New chat" for a general chat outside any project, and "New project"; general chats use a `Chats` folder (with its Korean name on the Korean screen) and appear under "Recent chats", while project chats stay under their project.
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
