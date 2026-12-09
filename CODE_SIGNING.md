# Code signing policy

This policy covers the Windows files that SAIA publishes on [GitHub Releases](https://github.com/cgsong82/saia/releases):

- `SAIA-Setup-<version>.exe` (installer)
- `SAIA.exe` (program, also included in the installer)

## Signing

SAIA applied to the SignPath Foundation open source program in December 2026. The Foundation issues certificates to projects that already have wide public use, so SAIA will apply again once it is more widely used. If the Foundation approves a later application, release files will carry this attribution:

> Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org)

Until then, release files are not signed, and Windows may show "Windows protected your PC" when you run them.

## How release files are built

- All release files are built by GitHub Actions on GitHub-hosted Windows runners from the source in this repository. The workflow is [`.github/workflows/build-exe.yml`](.github/workflows/build-exe.yml), and the installer script is [`installer/saia.iss`](installer/saia.iss). Build scripts count as source code and follow the same review rules.
- A release starts when the approver publishes a GitHub release with a version tag (`v<version>`). The workflow checks that the tag matches the version in `saia.py`, builds `SAIA.exe`, tests it, builds the installer from it, and tests a silent install and uninstall.
- Every signing request is approved by hand in SignPath. No file built on a personal computer is signed.
- Only files built from this repository are signed. `SAIA.exe` also contains components made by others, packed in by PyInstaller: Python, the open source libraries pywebview and pythonnet, and Microsoft's WebView2 libraries (`Microsoft.Web.WebView2.Core.dll`, `Microsoft.Web.WebView2.WinForms.dll`, `WebView2Loader.dll`), which connect SAIA to the WebView2 engine built into Windows. It also contains the OpenUI browser bundle (`openui-bundle.min.js`, `openui-styles.css`, MIT license), which draws views inside chat answers, and html-to-image (`html-to-image.js`, MIT license), which turns a view into a picture. These components are not signed as SAIA's own work.
- The product name in the file metadata is `SAIA`, and the product version matches the release tag.

## Team roles

| Role | Member | What the role does |
|---|---|---|
| Committer and reviewer | [cgsong82](https://github.com/cgsong82) | Writes and reviews changes. Changes from other people come in as pull requests and are reviewed before they are merged. |
| Approver | [cgsong82](https://github.com/cgsong82) | Publishes releases and approves each signing request. |

Team members use multi-factor authentication for GitHub and SignPath.

## Privacy

SAIA does not collect usage data, and it has no server of its own. It transfers information over the network only when the user asks for it or sets it up:

- When you chat with Claude, Codex, Gemini or a local model, SAIA and the agent programs send your messages and the files the agent works with to that service or to the server you set up.
- When SAIA checks the models, it briefly starts the agent programs that you have installed and signed in to, so that it can show their model options. These programs may contact their own services.
- When you press "Install" in the "Models" window, SAIA downloads the agent programs from npm.
- When you connect data gates or a local model server in the settings, SAIA connects to the addresses you entered.
- SAIA asks GitHub Releases for the latest version when it starts and every 12 hours, and shows an update button when a new version is out. You can turn this off in the "Version" window. When you press the update button, SAIA downloads the installer from GitHub Releases and checks its SHA-256 before running it.
- When you add an MCP server in "My tools", SAIA and the agents you chose connect to the address you entered or run the command you entered, with the keys you gave.

Sign-in data and settings stay in the SAIA folder on your computer.

## Uninstalling

Uninstall SAIA from Settings, Apps, Installed apps. The uninstaller removes the program and its shortcuts, and asks whether to delete the settings and sign-in data as well. Files in your project folders are never deleted.
