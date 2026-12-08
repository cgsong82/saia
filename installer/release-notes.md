## What's new in {version}

- Retrying the last question now keeps the same agent session. The agent remembers the answer you discarded and is told to improve on it, instead of starting over with only part of the conversation.
- On any retry, the agent is told which files the discarded answer made. Those files stay in the project folder, so before this change a retry often just pointed to them instead of doing the work again.
- When the conversation has to be passed along as text (retrying an earlier question, or a restart where the agent's session cannot be reloaded), SAIA passes more of it to agents with a large context (up to 200,000 characters), drops whole older messages instead of cutting mid-sentence, and marks messages that came from another chat.
- A command such as `/compact` is sent to the agent as typed, even right after a restart.
- After the app was closed abruptly, the first message sent in a restored chat could be lost from its record. This is fixed.
- Since 0.2.5, chats show file buttons for files the answer names and for files made after the answer.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins. From this version on, you can also update from "Version" at the bottom left.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
