## What's new in {version}

- In English, the hint in the new chat box (and in other boxes drawn with their screen) is now in English.
- Two leftover Korean texts in English are translated: the empty Activity panel and the names in the model usage note.

### Earlier in 0.8

Standing projects: long-running work that a team and its agents keep up together on an always-on server, with every change to the shared tables going through the owner of its area.

- **The server.** `saia_runner.py` in this repository runs on an always-on Linux server (Python standard library only). Each person has their own key, and the server keeps only its hash. Every record is a small file, and git keeps the history. The README explains how to set it up.
- **Managed tables.** CSV tables with a title, a key column, an area and the meaning of each column. They change only through approved proposals. In the app you can search and sort them, click a row to propose a change, and export a table to Excel, which opens it. The file goes to the `results` folder of a linked project on this PC, or to Downloads.
- **Proposals with table changes.** A proposal that changes a table shows each cell's current and new value. When its owner approves it, the server applies the change to the table and marks the proposal applied; if the table no longer fits, it is marked failed with the reason. Other proposals are marked applied by hand. People can comment on proposals, and the person who raised one can withdraw it.
- **Owners and leads.** A proposal in an area waits for that area's owners; without owners, the leads decide; admins can always decide. Leads set areas, owners and issue stages in Settings.
- **Issues.** One round of the work (for example one report) with a data cutoff, a publication date and stages, each stage changed by its owners. Freezing an issue keeps a copy of every managed table as it was, which you can open under Managed tables or the Decision log.
- **Scheduled jobs.** Scripts or the local model run on a schedule (hourly, daily, weekly or monthly) and raise proposals and backlog items on their own. What they propose still waits for approval. The Scheduled jobs tab shows the next and last runs, runs a job now and shows each run's log.
- **The overview.** Counts, the current issue and its stages, the proposals you decide, owners and recent activity. The sidebar shows how many proposals each standing project has for you, and the app tells you when new ones arrive.
- **Linked projects on this PC.** Agents in a linked project get `standing_tables` to read the managed tables, `propose_change` (with `table_patch` for a table change) and `add_backlog`, and are told to propose changes instead of making them. The project's header shows the standing project it is linked to.
- Connect with "New", then "Connect to a standing server". The key is stored only in this PC's runtime folder and never sent back to the screen.
