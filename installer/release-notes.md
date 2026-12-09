## What's new in {version}

- Agents can now draw tables, charts, key figures and short choices right in their answers. When an agent writes an `openui-lang` block, the chat draws it as a view, piece by piece while the answer streams in, and it follows the dark theme.
- Buttons and follow-up suggestions in a view send their text (with any form values) as the next question.
- "Save to results" under a view saves it in the results folder as one HTML file that opens without internet access.
- If a view cannot be drawn, the chat shows why, lets you see the code, and can ask the agent to fix it.
- Agents get the syntax from a new tool of the chat connection, `chat_view_guide`. New projects' rules also mention it.
- Views are drawn with the OpenUI browser bundle (MIT license, by Thesys), which is packed into the app, so no internet connection is needed.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins. From this version on, you can also update from "Version" at the bottom left.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
