## What's new in {version}

- Standing projects. A standing project keeps long-running work, such as a report updated on a regular cycle, on an always-on Linux server instead of one PC. It holds proposals that wait for approval, a decision log and a backlog of things found missing, and several people work on it, each with their own key. The server is `saia_runner.py` in this repository: it uses the Python standard library only, keeps each record as a small Markdown file and keeps the history in git. The README explains how to set it up.
- Connect with "New", then "Connect to a standing server", using the server address and your key. The key is stored only in this PC's runtime folder and never sent back to the screen. Standing projects then appear at the top of the sidebar with the number of proposals awaiting approval, refreshed every minute.
- Each standing project has the tabs Awaiting approval, Approved (not yet applied), Past proposals, Backlog and Decision log. Click a proposal to read it in full. The owners of its area approve or reject it, with an optional note that goes to the decision log; without owners, the project leads decide, and admins can always decide. Others see whom the proposal is waiting for.
- "Raise a proposal" adds one by hand. "Link projects on this PC" gives the agents in a linked project two tools: `propose_change` for changes to managed records, data updates and improvements to the work, and `add_backlog` for missing data, checks or definitions. They are told to propose such changes instead of making them. Chats that are already open get the tools when reopened.
- Agents running on the server can raise proposals and backlog items by writing a Markdown file to the project's `inbox/proposals/` or `inbox/backlog/` folder. The server numbers and files them, and moves files it cannot read to `inbox/rejected/` with the reason.
- Not yet in this release: managed tables and area owners on screen, scheduled work on the server, and applying approved proposals. These follow in the next 0.8 releases. Until then, area owners are set in `project.json` on the server.

### In 0.7

- The number check under answers was removed. The line under an answer gives the source, the retrieval time and the number of calls; click it to see each call's conditions, result, data version, notes and raw record.
