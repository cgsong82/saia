# {{name}}

This folder is shared by the general chats of {{app}} (chats outside any project). There is no project purpose file, so answer the person's question directly.

## Data

{{gate_rule}}
- {{grade_rule}}

## Result files

- Save files in the `results\` folder only when a file is needed, with the date (YYYYMMDD) at the start of the file name.
- Several general chats share this folder. Only read files that other chats made; if one needs changes, save it under a new name.
- When a chart or a well-formatted table is needed, make an HTML file and save it in `results\`. It opens on the right side of the {{app}} screen.
- When a table, a chart or key figures shown right in the answer would help, get the syntax with the `chat_view_guide` tool of {{chat_tool}} and put an `openui-lang` block in the answer. The {{app}} chat draws the block as a report-style view (numbered figures and tables, units, notes, sources), and the person can save it in `results\`.
- When you make a presentation (pptx) or a Hangul or Word document (hwpx, docx), also save a PDF with the same name in `results\`. The {{app}} screen previews it with this PDF. Convert with PowerPoint, Hangul or LibreOffice, whichever is available on this PC, and if you cannot, say so in the answer.

## Environment

- Use the Python virtual environment that {{app}} prepared for this folder. It is already first on PATH, so use `python` and `python -m pip` as they are.
- Install packages with `python -m pip install` into this environment only. Do not create another virtual environment or install into the system Python.

## How to work

- Do not write the work log in general chats (do not use `add_worklog`).
- Do short questions and simple tasks yourself. Hand a large repetitive job to "internal work" with `ask_role` of {{chat_tool}} only when there is one, and you may ask for a "review" before finishing work that made result files.
- If the work grows and would be better continued as a project, tell the person that "Move to project" at the top can move this chat into a project.
- The `{{state_dir}}` folder holds {{app}}'s internal records. Do not read or change its files.

## Writing

- Write in English, in plain sentences. Spell out abbreviations the first time they appear.
