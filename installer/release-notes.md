## What's new in {version}

- "New" has "New chat" for a general chat outside any project, and "New project". General chats use a `Chats` folder (`대화` in Korean) in the project location, which does not appear in the project list.
- "Recent chats" now lists only these general chats; project chats stay under their project. "Search" still finds both.
- The "+" next to "Projects" is gone; create projects from "New".
- Fixed: right after an update, the sidebar could stay in Korean in the English screen, because the app kept an old copy of the translation file. The app now loads the files of its own version.

### Earlier in 0.4

- The sidebar has "New" and "Search" (Ctrl+K) at the top, then "Projects" and "Recent chats", each with an icon. Search finds words in titles, questions and answers and opens the chat.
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
