## What's new in {version}

- When Claude Code summarizes a long conversation on its own while the chat is idle, the chat no longer switches to "still working", gets no new-result dot, and does not show the summary as a tool row. One line records it instead, with the token counts before and after.
- Number check of result files and answers:
  - In a table, a value takes its period from its column header first. A year in another cell of the row, such as a "peak year" column, no longer changes it.
  - Header cells that span several columns in an HTML table are repeated, so each value lines up with its header.
  - "2060년대" (the 2060s) is read as any year from 2060 to 2069, not as 2060.
  - Values that a note says were computed, such as "−51.9%(주1)" with "주1) … 직접 계산한 값", and the values in a column whose header carries that note, are not checked.
  - Rough ranges such as "13~15 사이", limits such as "2.5 이내", and dates such as "20261212" in a file name are not checked.
- When a lookup result has a table, the text outside it (for example the answer-format instructions KOSIS adds at the end) is no longer read as data. Words from it could make a correct number look like a different item.

### Earlier in 0.6

- The box of changed lines under "the data definitions were changed" has a Copy button. When lines were removed, the copy keeps the + and - marks.
- When a project's `definitions.md` is empty or missing, each chat gets the template once, so an agent asked to write the definitions uses the "Data and versions" table that SAIA reads. This is not shown in the chat.
- When the definitions have no "Data and versions" table, for example after an agent wrote them in its own layout, the change notice and the Data pane say that SAIA cannot use them to check sources. "Ask to put it in the table" puts a request in the input box.
- A number in a sentence without a year takes the year from an earlier sentence in the same list item or paragraph. In "the total dependency ratio passes 100 in 2061 (100.9). From then on, 100 working-age people support more than 100 people", the second and third 100 are no longer matched to the sex ratio of 2032.
- Results of tools that give descriptions, lists or table information (statistical descriptions, table checks and similar) are no longer matched cell by cell. A number with a unit is looked for in their text instead, such as "31 scenarios" (31개); counting words such as 개, 건 and 종 count as the same. These numbers are shown as found in the descriptions.
- A general chat moved into a project brings its lookups into the project's lookup record, so other chats in the project use them in the check.

- Deleted chats can be restored or deleted permanently several at a time. In the Deleted chats window, tick the chats (click a row, Shift-click for a range, or Select all) and use "Restore selected" or "Delete selected permanently". Permanent deletion asks once for all of them.
- The dot for a chat with a result you have not looked at yet is now green, and it sits at the right end of the row in the sidebar. Hovering the row shows the delete button in its place.
- The icon on the notice that the data definitions were sent (or changed) is drawn as an outline. It was shown as a black shape.
- When the same number appears more than once in an answer, only the places that were checked are marked. Before, "100" in "per 100 people" was marked as not found whenever the same number was not found elsewhere in the answer.
- Numbers in a calculation, such as "× 100", are not checked as data values.
- The summary under a table lists the calls in order.
- The Korean screens now say 버전 (version) everywhere they said 판: in the data definitions, the source details and the update messages. In English, the data definitions section is now "Data and versions" with the columns Data, Version and Tables.

- Numbers are now checked cell by cell. For each matched number, SAIA finds the row and period it came from in the lookup results and compares them with what the answer says around the number: the year in the same sentence (or in a table header or heading above it) and the item named. If the value is in the results but only for a different period or item, it is marked "Value only" instead of as a match. This catches a calculated rate that happens to equal another cell, such as a decline of 6.5% that equals the share of ages 0 to 14 in 2063.
- "Value only" numbers are marked in the answer with a dashed underline that is always visible, and hovering shows the cell they equal and why they were not counted as a match. Hovering a matched number shows the row, period and value it matches.
- Numbers looked up earlier in the same chat, and lookups made in other chats of the same project, are used for the check. An answer that repeats values from an earlier lookup no longer shows them as written without a lookup; the source line says "earlier lookup", and the details list those lookups. Lookups are kept in the project's internal folder for this.
- Files made or changed in a turn (HTML, Markdown, CSV and text) are checked too. The source line says how many files were checked, and the details list for each file the numbers that match, the value-only ones and those not found. Scripts and styles in HTML are skipped.
- Numbers with a sign, such as -14.7%, are checked. Before, they were skipped, in answers and in results.
- Not checked as data values: thresholds written as "below" or "above" (such as below 50 million) and institution codes (such as orgId 101).
- Agents are asked to put a source note under each table and chart in result files, and to say in a note how calculated values were made.
- The sidebar and tabs no longer show a green dot for chats that are simply on. They show a dot only for working, waiting for permission, sign-in needed or stopped, and a green dot when a chat has a result you have not looked at yet; it goes away when you open the chat.
- A chat that is switched back on and continues its earlier session no longer shows a notice. A notice appears only when the earlier session could not be continued and the conversation is passed on as text.
- Switching to another chat while a view in an answer is still loading no longer shows an error.

- Data definitions for a project. "Data" at the top of a project opens its data definitions on the right: the data sources and versions the project uses, its terms, and its units and notation. They are kept in `definitions.md` in the project folder, and you can edit them there or in your default app.
- Data sources are listed in a table under "Data and versions", with the columns Data, Version and Tables. SAIA checks lookups against the rows of this table only; notes and terms can be written freely around it. "Edit" adds the table if the file has none.
- The definitions go to every chat in the project with the next message, whichever agent it uses, and again whenever they change. A short notice in the chat shows when they were sent.
- Agents may edit `definitions.md` when you ask them to. When the file changes during a turn, the chat shows a line with the number of lines added and removed; click it to see them. Agents are told not to change the definitions on their own to fit an answer.
- The source details under an answer compare the lookups with the definitions: a version that differs from the one fixed for the project, a statistical table that is not in the list, or a data source that is not in the list. The source line shows how many differ. A version for a source whose results carry no version information, such as KOSIS, is shown as not checked.
- "Add this data to the project" appears when an answer used data or tables that are not in the list, and creates the file if needed. "Recheck against the definitions" appears when something differs and puts a request in the input box for you to send. In a general chat, the source details say that data definitions work in projects.
- Code blocks in answers and in md files have a Copy button.
- Instructions are opened from "My instructions and memory" at the bottom left, not from the right of a chat.

- Source line under answers. When an agent answers with numbers from a data gate or from an MCP server added in My tools (KOSIS, for example), a line under the answer gives the source in the form of a source note in a report, with the statistical table numbers used, the retrieval time and the number of calls, followed by counts of numbers that match, value-only numbers and numbers not found.
- In the answer, numbers not found are marked (amber) and value-only numbers are underlined with dashes. Matched numbers are underlined only while the details are open.
- A table in an answer gets one summary line under it, such as "6 numbers in this table: 6 match (call 2)".
- Numbers are matched within half of the last digit written, across units and percentages: a value written in units of ten thousand matches the full value, and a percentage matches a share. A whole number written without a word for "about" must match exactly. A zero matches a zero.
- Numbers that are not data values are not checked: years, dates, list and note numbers, numbers used in the lookup conditions, codes in the results, age ranges, the base of a rate (such as per 100 people) and thresholds (such as more than 40%).
- Click the line to open the details: each call with its conditions, result summary, data version and retrieval time; the number check, with numbers not found first, then value-only numbers, and matched numbers grouped by call; and the notes the gate attached. "View raw record" shows what each tool returned, and "Copy source" copies the source line for a report.
- For an MCP server that is not a gate, the source name comes from the source line in its result, and notices the server puts at the top are left out of the result summary.
- An answer with numbers but no data lookup gets a faint line that counts them.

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
