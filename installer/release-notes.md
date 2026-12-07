## What's new in {version}

- SAIA now opens in its own window, drawn by WebView2, the web engine built into Windows. Pinning it to the taskbar keeps the SAIA icon, and the window belongs to SAIA instead of Edge. On a PC without WebView2, SAIA opens in an Edge or Chrome app window as before.
- Right-click menus, text selection, zoom (Ctrl + mouse wheel) and F5 work in the new window. "Open in new window" and links to other sites open in your usual browser.
- If you use version 0.1.1, press "Version" at the bottom left and update from there. Your projects, sign-ins and tools stay. Screen choices such as language and dark mode may need to be set once more.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins. From version 0.1.1 on, you can also update from "Version" at the bottom left.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". SAIA has applied to the [SignPath Foundation](https://signpath.org) open source program for code signing. See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
