## What's new in {version}

- The left sidebar is reorganized: "New" (a new chat in the current project, or a new project) and "Search" at the top, then "Projects" as before and "Recent chats", each with an icon. Sections fold when you click their heading.
- "Recent chats" lists the chats of all projects, newest first, by name only. Clicking a closed chat reopens it and continues the conversation.
- "Search" (Ctrl+K) finds words in the titles, questions and answers of the chats in all projects, shows the matching sentence with the words in bold, and opens the chat with a click or Enter. With several words, it finds chats that contain all of them.

### Earlier in 0.4

- Views in answers are drawn in a research-report style: numbered figures and tables, units, notes and sources, key figures, right-aligned numbers, and a chart with bars and a line on two axes.
- The buttons under a view are "Copy" (picture, tables and chart values, or code) and "Send to artifacts", which saves the view as HTML in the results folder and opens it on the right, where it can also be saved as a picture (PNG).
- A chat that drew views before the update is told once, before its next question, to get the new view guide.
- Views follow the app's light or dark theme, and scrollbars are thin and gray.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins. From this version on, you can also update from "Version" at the bottom left.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
