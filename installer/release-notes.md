## What's new in {version}

- Views in answers are redrawn in a research-report style: numbered figures and tables ([그림 1], 〈표 1〉), units, notes and sources, key figures, right-aligned numbers with thousands separators, and colors that stay readable for color-blind readers and in the dark theme.
- New chart: bars and a line on two axes, for two measures with different units over the same years (for example population and a ratio). Agents use it only when the two measures are read together.
- The buttons under a view are now "Copy" (picture, tables and chart values, or code) and "Send to artifacts", which saves the view as HTML in the results folder and opens it on the right, where it can also be saved as a picture (PNG). Sending the same view twice does not make a second file.
- SAIA now reads view blocks with the OpenUI language core and draws them itself. The guide agents read is a quarter of its former length, and a saved view is about 0.3 MB instead of 3.6 MB.
- If only part of a view could be drawn, SAIA shows that part and a note with the reason, and you can ask the agent to fix it.
- Views made with 0.3.0 or 0.3.1 used the old OpenUI components. SAIA now draws the parts it can (such as the title and buttons) and shows the reason for the rest; "Ask to fix it" has the agent write the view again.

## Install

1. Install Node.js from [nodejs.org](https://nodejs.org). The Claude and Codex connectors run on it.
2. Download `SAIA-Setup-{version}.exe` below and run it. SAIA is installed for your user account only, so no administrator rights are needed. If an earlier version is installed, this one replaces it and keeps your settings and sign-ins. From this version on, you can also update from "Version" at the bottom left.
3. Start SAIA from the Start menu, open "Models" at the bottom left, press "Install", and sign in to Claude and Codex.

`SAIA.exe` is the same program as a single file, for those who prefer not to install. Put it in a folder of its own; it keeps its settings next to the file.

This release is not code-signed yet, so Windows may show "Windows protected your PC". Click "More info", then "Run anyway". See the [Code signing policy](https://github.com/cgsong82/saia/blob/main/CODE_SIGNING.md).

## Uninstall

Settings, Apps, Installed apps, SAIA, Uninstall. The uninstaller asks whether to delete settings and sign-in data as well. Files in your project folders stay.
