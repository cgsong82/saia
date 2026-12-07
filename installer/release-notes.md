First public release of SAIA (S&J AI Atelier), a desktop app where Claude, Codex and a local model work in one project folder with roles (main, worker, review).

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-0.1.0.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". SAIA has applied to the [SignPath Foundation](https://signpath.org) open source program for code signing. See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
