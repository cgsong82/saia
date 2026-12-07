## What's new in {version}

- "My tools" can now add MCP servers, such as the KOSIS statistics servers. Paste the server's address, the command that starts it, or the settings JSON from its guide, and add keys on the extra settings line. SAIA tests the connection before you use it in a chat.
- "Version" at the bottom left shows the installed version. From this version on, when a new version is out, an update button downloads and installs it and opens SAIA again.
- Removing a tool from "My tools" works again.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". SAIA has applied to the [SignPath Foundation](https://signpath.org) open source program for code signing. See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
