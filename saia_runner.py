#!/usr/bin/env python3
"""SAIA standing server: shared records for standing projects, kept on an always-on Linux server.

A standing project is long-running work that several people and agents keep up together:
managed tables (CSV) that change only through approved proposals, proposals that wait for the
owner of their area, decisions (who approved or rejected what, and why), a backlog of things found
missing, issues (cycles such as a twice-yearly report) whose tables can be frozen, and scheduled
jobs that run scripts or a local model and raise proposals on their own. Every record is a small
file, so two people never edit the same file, and git keeps the history.

    python3 saia_runner.py --root /srv/saia serve --port 8790
    python3 saia_runner.py --root /srv/saia add-member Song --admin
    python3 saia_runner.py --root /srv/saia new-project indicators --name "Indicator review"

Agents running on the server can drop a proposal or a backlog item as a Markdown file into
<project>/inbox/proposals/ or <project>/inbox/backlog/; the server checks it, gives it a number
and files it. A proposal can carry a table change in a ```saia-patch block; it is applied to the
managed table when the proposal is approved. The desktop app talks to the HTTP API with a
per-person key. Standard library only.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

VERSION = "0.8.0"
KST = timezone(timedelta(hours=9))
LOCK = threading.RLock()
ROOT = Path(".")
KINDS = ("update", "improve", "change", "other")   # data update, improvement of the work, change to managed records, other
STATUSES = ("pending", "approved", "rejected", "done", "failed", "withdrawn")
STAGE_STATUSES = ("todo", "doing", "done")
ID_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
REC_RX = re.compile(r"^[PDB]-\d{8}-\d{3}$")
RUN_RX = re.compile(r"^\d{8}-\d{6}-[a-z0-9][a-z0-9_-]{0,40}$")
SCRIPT_RX = re.compile(r"^[A-Za-z0-9][\w.-]{0,80}$")
PATCH_RX = re.compile(r"```saia-patch\s*\n(.*?)\n```", re.S)
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
        "월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
RUNNING = set()   # (project, job) pairs that are running now


def now():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M")


def log(msg):
    print(f"[{now()}] {msg}", flush=True)


# ---------- records: one Markdown file each, header lines between '---' ----------

def parse_record(text):
    meta, body = {}, text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            body = text[end + 4:].lstrip("\n")
    return meta, body


def one_line(v):
    return " ".join(str(v if v is not None else "").split())


def render_record(meta, body):
    head = "\n".join(f"{k}: {one_line(v)}" for k, v in meta.items())
    return f"---\n{head}\n---\n\n{(body or '').strip()}\n"


def read_record(path):
    meta, body = parse_record(Path(path).read_text(encoding="utf-8"))
    meta.setdefault("id", Path(path).stem)
    return meta, body


def atomic_write(path, text, encoding="utf-8"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding=encoding, newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def write_record(path, meta, body):
    atomic_write(path, render_record(meta, body))


def next_id(folder, prefix):
    day = datetime.now(KST).strftime("%Y%m%d")
    folder.mkdir(parents=True, exist_ok=True)
    n = [int(p.stem.rsplit("-", 1)[1]) for p in folder.glob(f"{prefix}-{day}-*.md") if p.stem.rsplit("-", 1)[1].isdigit()]
    return f"{prefix}-{day}-{(max(n) + 1 if n else 1):03d}"


def names(v):
    """'A, B' -> ['A', 'B']"""
    if isinstance(v, list):
        return [one_line(x) for x in v if one_line(x)]
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


# ---------- members and keys ----------

def members_file():
    return ROOT / "members.json"


def load_members():
    try:
        return json.loads(members_file().read_text(encoding="utf-8")).get("members", [])
    except (OSError, ValueError):
        return []


def save_members(items):
    ROOT.mkdir(parents=True, exist_ok=True)
    members_file().write_text(json.dumps({"members": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(members_file(), 0o600)
    except OSError:
        pass


def key_hash(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def member_by_key(key):
    if not key:
        return None
    h = key_hash(key)
    return next((m for m in load_members() if secrets.compare_digest(m.get("key_sha256", ""), h)), None)


def add_member(name, admin=False):
    name = one_line(name)
    if not name:
        raise ValueError("name is empty")
    key = "saia_" + secrets.token_urlsafe(24)
    with LOCK:
        items = [m for m in load_members() if m["name"] != name]
        items.append({"name": name, "key_sha256": key_hash(key), "admin": bool(admin), "added": now()})
        save_members(items)
    return key


def remove_member(name):
    with LOCK:
        items = load_members()
        left = [m for m in items if m["name"] != name]
        if len(left) == len(items):
            raise LookupError("no such member")
        save_members(left)


# ---------- projects ----------

SUBDIRS = ("proposals", "decisions", "backlog", "tables", "comments", "issues", "jobs", "runs", "inbox/proposals", "inbox/backlog")


def projects_dir():
    return ROOT / "projects"


def pdir(pid):
    if not ID_RX.match(pid or ""):
        raise ValueError("bad project id")
    d = projects_dir() / pid
    if not (d / "project.json").is_file():
        raise LookupError("no such project")
    return d


def ensure_layout(d):
    for sub in SUBDIRS:
        (d / sub).mkdir(parents=True, exist_ok=True)
    gi = d / ".gitignore"
    if not gi.exists():
        gi.write_text("inbox/\nruns/\n*.tmp\n", encoding="utf-8")


def load_project(pid):
    data = json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8"))
    data.setdefault("leads", [])
    data.setdefault("areas", {})
    data.setdefault("issue_stages", [])
    return data


def save_project(pid, data):
    atomic_write(pdir(pid) / "project.json", json.dumps(data, ensure_ascii=False, indent=1))


def new_project(pid, name="", purpose="", leads=None):
    if not ID_RX.match(pid or ""):
        raise ValueError("project id: lowercase letters, digits, - and _ only")
    d = projects_dir() / pid
    if (d / "project.json").exists():
        raise ValueError("project already exists")
    d.mkdir(parents=True, exist_ok=True)
    ensure_layout(d)
    data = {"id": pid, "name": name or pid, "purpose": purpose, "leads": leads or [], "areas": {}, "issue_stages": [], "created": now()}
    (d / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "README.md").write_text(PROJECT_README, encoding="utf-8")
    commit(d, f"New standing project {pid}", "saia")
    return data


PROJECT_README = """# Standing project

Records here are written by the SAIA standing server. Do not edit them by hand, except for
`jobs/` (scheduled jobs and their scripts), which people with access to the server keep.

- `tables/`: managed tables (CSV, with a note `<name>.md` that gives the title, key column,
  area and the meaning of each column). They change only through approved proposals.
- `proposals/`: changes that wait for approval (one file each). A proposal can carry a table
  change in a ```saia-patch block; it is applied when the proposal is approved.
- `decisions/`: approvals and rejections with the reason
- `backlog/`: things found missing (data, checks, definitions)
- `comments/`: discussion on proposals
- `issues/`: cycles such as a twice-yearly report, with stages; a frozen issue keeps a copy of
  the tables as they were
- `jobs/`: scheduled jobs. Each `<id>.md` has a header (title, every, kind, run, area, tables)
  and, for a local model job, the instructions as its body.
- `inbox/proposals/`, `inbox/backlog/`: agents on this server drop new items here as Markdown;
  the server checks them, numbers them and moves them into place.

A dropped proposal looks like this:

    ---
    title: Update indicator A to 2025
    kind: update
    area: income
    by: weekly release check
    ---

    ## What changes
    ## Evidence

    ```saia-patch
    {"table": "indicators", "upsert": [{"id": "A", "value": "10.5", "period": "2025"}]}
    ```
"""


def project_ids():
    if not projects_dir().is_dir():
        return []
    return sorted(p.name for p in projects_dir().iterdir() if (p / "project.json").is_file() and ID_RX.match(p.name))


def owners_of(project, area):
    return names((project.get("areas") or {}).get(area or "", []))


def is_lead(project, member):
    return bool(member.get("admin")) or member["name"] in project.get("leads", [])


def can_decide(project, member, meta):
    """Owners of the area decide. With no owner, the project leads decide; with no leads either, any member.
    Admins can always decide."""
    if member.get("admin"):
        return True, ""
    owners = names(meta.get("owners"))
    if owners:
        return (member["name"] in owners or member["name"] in project.get("leads", [])), "owners: " + ", ".join(owners)
    leads = project.get("leads") or []
    if leads:
        return member["name"] in leads, "leads: " + ", ".join(leads)
    return True, ""


def can_act_on_area(project, member, area):
    """Lead, admin or an owner of the area (or anyone when the project has neither leads nor owners for it)."""
    if is_lead(project, member) or member["name"] in owners_of(project, area):
        return True
    return not project.get("leads") and not owners_of(project, area)


# ---------- git history ----------

def git(d, *args, check=True):
    return subprocess.run(["git", *args], cwd=d, check=check, capture_output=True, text=True)


def commit(d, msg, author):
    if not shutil.which("git"):
        return
    try:
        if not (d / ".git").exists():
            git(d, "init", "-q")
        git(d, "add", "-A")
        r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=d)
        if r.returncode == 0:
            return
        safe = re.sub(r"[<>\n]", "", author) or "saia"
        git(d, "-c", f"user.name={safe}", "-c", "user.email=saia@localhost", "commit", "-q", "-m", msg)
    except (OSError, subprocess.CalledProcessError) as e:
        log(f"git: {e}")


# ---------- managed tables ----------

def table_name(name):
    if not ID_RX.match(name or ""):
        raise ValueError("bad table name")
    return name


def read_csv(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    return (rows[0] if rows else []), rows[1:]


def write_csv(path, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow(list(r) + [""] * (len(header) - len(r)))
    atomic_write(path, buf.getvalue(), encoding="utf-8-sig")   # Excel opens UTF-8 with BOM as Korean


def table_note(d, name):
    f = d / "tables" / f"{name}.md"
    meta, body = read_record(f) if f.is_file() else ({}, "")
    cols, desc, in_cols = {}, [], False
    for line in body.splitlines():
        if line.startswith("#"):
            in_cols = True   # 설명은 첫 제목 앞까지, 열 설명은 그 뒤의 목록
            continue
        m = re.match(r"^\s*[-*]\s*`?([^`:]+?)`?\s*:\s*(.+)$", line)
        if m:
            cols[m.group(1).strip()] = m.group(2).strip()
        elif line.strip() and not in_cols and not re.match(r"^\s*[-*]\s", line):
            desc.append(line.strip())
    return meta, cols, " ".join(desc)


def table_info(d, name):
    f = d / "tables" / f"{name}.csv"
    header, rows = read_csv(f)
    meta, cols, desc = table_note(d, name)
    key = meta.get("key") or (header[0] if header else "")
    order = meta.get("order", "")
    return {"name": name, "title": meta.get("title") or name, "key": key, "area": meta.get("area", ""), "description": desc,
            "order": int(order) if order.isdigit() else 999,
            "columns": [{"name": h, "note": cols.get(h, "")} for h in header], "rows": len(rows),
            "changed": datetime.fromtimestamp(f.stat().st_mtime, KST).strftime("%Y-%m-%d %H:%M")}


def list_tables(pid):
    d = pdir(pid)
    ts = [table_info(d, f.stem) for f in sorted((d / "tables").glob("*.csv")) if ID_RX.match(f.stem)]
    return sorted(ts, key=lambda t: (t["order"], t["name"]))   # 표 설명의 order 순서, 없으면 이름 순


def read_table(pid, name):
    d = pdir(pid)
    f = d / "tables" / f"{table_name(name)}.csv"
    if not f.is_file():
        raise LookupError("no such table")
    header, rows = read_csv(f)
    note = d / "tables" / f"{name}.md"
    info = table_info(d, name)
    pending = [m["id"] for m in list_records(d, "proposals") if m.get("table") == name and m.get("status") == "pending"]
    return dict(info, header=header, data=rows, csv=f.read_text(encoding="utf-8-sig"),
                note=note.read_text(encoding="utf-8") if note.is_file() else "", pending=pending)


def create_table(pid, member, name, title="", key="", columns=None, area="", description="", notes=None):
    project = load_project(pid)
    if not is_lead(project, member):
        raise PermissionError("only leads can create tables")
    name = table_name(name)
    columns = [one_line(c) for c in (columns or []) if one_line(c)]
    if not columns:
        raise ValueError("a table needs columns")
    if len(set(columns)) != len(columns):
        raise ValueError("column names repeat")
    key = one_line(key) or columns[0]
    if key not in columns:
        raise ValueError("the key column is not among the columns")
    with LOCK:
        d = pdir(pid)
        f = d / "tables" / f"{name}.csv"
        if f.exists():
            raise ValueError("table already exists")
        write_csv(f, columns, [])
        body = (description or "").strip() + "\n\n## Columns\n" + "\n".join(f"- {c}: {(notes or {}).get(c, '')}".rstrip(": ").rstrip() for c in columns)
        order = len(list((d / "tables").glob("*.csv")))
        write_record(d / "tables" / f"{name}.md", {"title": one_line(title) or name, "key": key, "area": one_line(area), "order": order}, body)
        commit(d, f"table {name} created", member["name"])
    return table_info(pdir(pid), name)


# ---------- table changes carried by proposals ----------

def normalize_patch(pid, patch):
    """Check a table change against the current table. Returns the patch in a fixed form."""
    if isinstance(patch, str):
        patch = json.loads(patch)
    if not isinstance(patch, dict):
        raise ValueError("patch must be an object")
    name = table_name(patch.get("table", ""))
    d = pdir(pid)
    f = d / "tables" / f"{name}.csv"
    if not f.is_file():
        raise ValueError(f"no such table: {name}")
    header, _ = read_csv(f)
    key = table_info(d, name)["key"]
    add_cols = [one_line(c) for c in patch.get("add_columns") or [] if one_line(c) and one_line(c) not in header]
    known = set(header) | set(add_cols)
    ups = []
    for row in patch.get("upsert") or []:
        if not isinstance(row, dict):
            raise ValueError("each upsert row must be an object")
        row = {one_line(k): one_line(v) for k, v in row.items()}
        if not row.get(key):
            raise ValueError(f"an upsert row has no value in the key column {key}")
        bad = [k for k in row if k not in known]
        if bad:
            raise ValueError("unknown columns: " + ", ".join(bad))
        ups.append(row)
    dels = [one_line(k) for k in patch.get("delete") or [] if one_line(k)]
    if not ups and not dels and not add_cols:
        raise ValueError("the patch changes nothing")
    return {"table": name, "upsert": ups, "delete": dels, "add_columns": add_cols}


def patch_of(body):
    m = PATCH_RX.search(body or "")
    return json.loads(m.group(1)) if m else None


def strip_patch(body):
    return PATCH_RX.sub("", body or "").strip()


def preview_patch(pid, patch):
    """What the change would do to the table as it is now: cell by cell, old and new."""
    d = pdir(pid)
    name = patch["table"]
    f = d / "tables" / f"{name}.csv"
    if not f.is_file():
        return {"table": name, "error": "the table no longer exists", "changes": []}
    header, rows = read_csv(f)
    key = table_info(d, name)["key"]
    ki = header.index(key) if key in header else 0
    by_key = {r[ki] if ki < len(r) else "": r for r in rows}
    cols = header + [c for c in patch.get("add_columns", []) if c not in header]
    changes = []
    for row in patch.get("upsert", []):
        old = by_key.get(row[key])
        if old is None:
            changes.append({"key": row[key], "op": "add", "cells": [{"col": c, "old": "", "new": row.get(c, "")} for c in cols if row.get(c, "") != ""]})
            continue
        cells = []
        for c, v in row.items():
            i = header.index(c) if c in header else None
            ov = old[i] if i is not None and i < len(old) else ""
            if ov != v:
                cells.append({"col": c, "old": ov, "new": v})
        changes.append({"key": row[key], "op": "update" if cells else "same", "cells": cells})
    for k in patch.get("delete", []):
        old = by_key.get(k)
        changes.append({"key": k, "op": "delete" if old is not None else "missing",
                        "cells": [{"col": c, "old": old[i] if old and i < len(old) else "", "new": ""} for i, c in enumerate(header)] if old else []})
    return {"table": name, "title": table_info(d, name)["title"], "key": key, "columns": cols,
            "added_columns": patch.get("add_columns", []), "changes": changes}


def apply_patch(pid, patch):
    d = pdir(pid)
    name = patch["table"]
    f = d / "tables" / f"{name}.csv"
    header, rows = read_csv(f)
    key = table_info(d, name)["key"]
    for c in patch.get("add_columns", []):
        if c not in header:
            header.append(c)
    rows = [r + [""] * (len(header) - len(r)) for r in rows]
    ki = header.index(key)
    pos = {r[ki]: i for i, r in enumerate(rows)}
    upd = add = dele = 0
    for row in patch.get("upsert", []):
        if row[key] in pos:
            r = rows[pos[row[key]]]
            for c, v in row.items():
                r[header.index(c)] = v
            upd += 1
        else:
            rows.append([row.get(c, "") for c in header])
            pos[row[key]] = len(rows) - 1
            add += 1
    gone = set(patch.get("delete", []))
    if gone:
        before = len(rows)
        rows = [r for r in rows if r[ki] not in gone]
        dele = before - len(rows)
    write_csv(f, header, rows)
    parts = [f"{upd} updated" if upd else "", f"{add} added" if add else "", f"{dele} deleted" if dele else "",
             f"{len(patch.get('add_columns', []))} column(s) added" if patch.get("add_columns") else ""]
    return ", ".join(p for p in parts if p) or "no change"


# ---------- proposals, decisions, backlog, comments ----------

def summary_of(body):
    """First lines of a Markdown body as plain text: headings dropped, list marks and emphasis removed."""
    out = []
    for line in strip_patch(body).splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("```"):
            continue
        out.append(re.sub(r"\*\*|__|`", "", re.sub(r"^(?:>\s*)?(?:(?:[-*+]|\d+[.)])\s+)?", "", s)))
    return one_line(" ".join(out))[:160]


def list_records(d, sub):
    out = []
    for f in sorted((d / sub).glob("*.md")):
        if REC_RX.match(f.stem):
            meta, body = read_record(f)
            meta["summary"] = summary_of(body)
            if sub == "proposals":
                c = d / "comments" / f"{f.stem}.jsonl"
                meta["comments"] = sum(1 for _ in c.open(encoding="utf-8")) if c.is_file() else 0
            out.append(meta)
    return out


def create_proposal(pid, title, body, kind="other", area="", target="", by="", sent_by="", patch=None, apply=""):
    title = one_line(title)
    if not title:
        raise ValueError("title is empty")
    kind = kind if kind in KINDS else "other"
    body = body or ""
    patch = patch if patch is not None else patch_of(body)
    if patch is not None:
        patch = normalize_patch(pid, patch)
        body = strip_patch(body) + "\n\n```saia-patch\n" + json.dumps(patch, ensure_ascii=False) + "\n```\n"
        kind = kind if kind in ("update", "change") else "change"
    if apply and not SCRIPT_RX.match(apply):
        raise ValueError("bad apply script name")
    with LOCK:
        d = pdir(pid)
        if apply and not (d / "jobs" / apply).is_file():
            raise ValueError(f"no such script in jobs/: {apply}")
        project = load_project(pid)
        if patch and not area:
            area = table_info(d, patch["table"])["area"]
        rid = next_id(d / "proposals", "P")
        meta = {"id": rid, "title": title, "kind": kind, "area": one_line(area),
                "target": one_line(target) or (f"tables/{patch['table']}.csv" if patch else ""),
                "owners": ", ".join(owners_of(project, area)), "by": one_line(by) or sent_by, "sent_by": sent_by,
                "created": now(), "status": "pending"}
        if patch:
            meta["table"] = patch["table"]
        if apply:
            meta["apply"] = apply
        write_record(d / "proposals" / f"{rid}.md", meta, body)
        commit(d, f"{rid} proposed: {title}", sent_by or meta["by"])
    return meta


def read_proposal(pid, rid):
    if not REC_RX.match(rid or ""):
        raise ValueError("bad id")
    d = pdir(pid)
    f = d / "proposals" / f"{rid}.md"
    if not f.is_file():
        raise LookupError("not found")
    meta, body = read_record(f)
    out = {"meta": meta, "body": strip_patch(body), "comments": read_comments(d, rid)}
    patch = patch_of(body)
    if patch:
        out["patch"] = patch
        out["preview"] = preview_patch(pid, patch)
    return out


def decide(pid, rid, member, decision, note=""):
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be approve or reject")
    if not REC_RX.match(rid or ""):
        raise ValueError("bad proposal id")
    with LOCK:
        d = pdir(pid)
        f = d / "proposals" / f"{rid}.md"
        if not f.is_file():
            raise LookupError("no such proposal")
        meta, body = read_record(f)
        if meta.get("status") != "pending":
            raise ValueError(f"already {meta.get('status')}")
        ok, who = can_decide(load_project(pid), member, meta)
        if not ok:
            raise PermissionError(f"only the owners can decide ({who})")
        meta["status"] = "approved" if decision == "approve" else "rejected"
        meta["decided_by"], meta["decided_at"], meta["note"] = member["name"], now(), one_line(note)
        write_record(f, meta, body)
        did = next_id(d / "decisions", "D")
        write_record(d / "decisions" / f"{did}.md",
                     {"id": did, "proposal": rid, "title": meta["title"], "decision": meta["status"], "by": member["name"],
                      "at": meta["decided_at"], "area": meta.get("area", "")},
                     note or "")
        commit(d, f"{rid} {meta['status']} by {member['name']}", member["name"])
        if meta["status"] == "approved":
            patch = patch_of(body)
            if patch:
                try:
                    result = apply_patch(pid, normalize_patch(pid, patch))
                    meta = set_status(pid, rid, "done", "table " + patch["table"] + ": " + result)
                except (ValueError, OSError, KeyError) as e:
                    meta = set_status(pid, rid, "failed", f"could not change the table: {e}")
            elif meta.get("apply"):
                meta = set_status(pid, rid, "approved", "", running=True)
                threading.Thread(target=run_apply, args=(pid, rid, meta["apply"]), daemon=True).start()
    return meta


def set_status(pid, rid, status, note="", by="saia", running=False):
    if status not in STATUSES:
        raise ValueError("bad status")
    with LOCK:
        d = pdir(pid)
        f = d / "proposals" / f"{rid}.md"
        meta, body = read_record(f)
        meta["status"] = status
        if running:
            meta["running"] = now()
        else:
            meta.pop("running", None)
        if note:
            meta["result"] = one_line(note)
        if status in ("done", "failed", "withdrawn"):
            meta["finished_at"] = now()
            meta["finished_by"] = by
        write_record(f, meta, body)
        commit(d, f"{rid} {status}" + (f": {one_line(note)[:80]}" if note else ""), by)
    return meta


def mark_proposal(pid, rid, member, status, note=""):
    """People close an approved proposal by hand (done or failed), or withdraw their own pending one."""
    if not REC_RX.match(rid or ""):
        raise ValueError("bad proposal id")
    d = pdir(pid)
    f = d / "proposals" / f"{rid}.md"
    if not f.is_file():
        raise LookupError("no such proposal")
    meta, _ = read_record(f)
    if status == "withdrawn":
        if meta.get("status") != "pending":
            raise ValueError("only a pending proposal can be withdrawn")
        if meta.get("sent_by") != member["name"] and not member.get("admin"):
            raise PermissionError("only the person who raised it can withdraw it")
    elif status in ("done", "failed"):
        if meta.get("status") != "approved" or meta.get("running"):
            raise ValueError("only an approved proposal that is not being applied can be closed")
        ok, who = can_decide(load_project(pid), member, meta)
        if not ok:
            raise PermissionError(f"only the owners can close it ({who})")
    else:
        raise ValueError("status must be done, failed or withdrawn")
    return set_status(pid, rid, status, note, by=member["name"])


def read_comments(d, rid):
    f = d / "comments" / f"{rid}.jsonl"
    if not f.is_file():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def add_comment(pid, rid, member, text):
    text = (text or "").strip()
    if not text:
        raise ValueError("comment is empty")
    if len(text) > 4000:
        raise ValueError("comment is too long")
    if not REC_RX.match(rid or ""):
        raise ValueError("bad id")
    with LOCK:
        d = pdir(pid)
        if not (d / "proposals" / f"{rid}.md").is_file():
            raise LookupError("no such proposal")
        c = {"by": member["name"], "at": now(), "text": text}
        f = d / "comments" / f"{rid}.jsonl"
        f.parent.mkdir(exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
        commit(d, f"{rid} comment by {member['name']}", member["name"])
    return c


def add_backlog(pid, text, why="", area="", by="", sent_by=""):
    text = one_line(text)
    if not text:
        raise ValueError("text is empty")
    with LOCK:
        d = pdir(pid)
        rid = next_id(d / "backlog", "B")
        meta = {"id": rid, "title": text, "area": one_line(area), "by": one_line(by) or sent_by, "sent_by": sent_by,
                "created": now(), "status": "open"}
        write_record(d / "backlog" / f"{rid}.md", meta, why or "")
        commit(d, f"{rid} backlog: {text[:60]}", sent_by or meta["by"])
    return meta


def backlog_status(pid, rid, status, member):
    if status not in ("open", "done", "dropped"):
        raise ValueError("bad status")
    if not REC_RX.match(rid or ""):
        raise ValueError("bad backlog id")
    with LOCK:
        d = pdir(pid)
        f = d / "backlog" / f"{rid}.md"
        if not f.is_file():
            raise LookupError("no such item")
        meta, body = read_record(f)
        meta["status"], meta["changed_by"], meta["changed_at"] = status, member["name"], now()
        write_record(f, meta, body)
        commit(d, f"{rid} {status} by {member['name']}", member["name"])
    return meta


def ingest_inbox(pid):
    """Files agents dropped into inbox/ become numbered records. A file the server cannot read goes to inbox/rejected/."""
    d = pdir(pid)
    made = []
    for sub, fn in (("proposals", "proposal"), ("backlog", "backlog")):
        for f in sorted((d / "inbox" / sub).glob("*.md")):
            try:
                meta, body = parse_record(f.read_text(encoding="utf-8"))
                if fn == "proposal":
                    rec = create_proposal(pid, meta.get("title", ""), body, meta.get("kind", "other"), meta.get("area", ""),
                                          meta.get("target", ""), meta.get("by", "agent on server"), "server", apply=meta.get("apply", ""))
                else:
                    lines = body.strip().splitlines()
                    title = meta.get("title") or (lines[0] if lines else "")
                    why = body if meta.get("title") else "\n".join(lines[1:])
                    rec = add_backlog(pid, title, why, meta.get("area", ""), meta.get("by", "agent on server"), "server")
                f.unlink()
                made.append(rec["id"])
            except (ValueError, OSError, UnicodeDecodeError) as e:
                bad = d / "inbox" / "rejected"
                bad.mkdir(exist_ok=True)
                f.replace(bad / f.name)
                (bad / (f.name + ".why.txt")).write_text(str(e), encoding="utf-8")
                log(f"{pid}: rejected {f.name}: {e}")
    return made


# ---------- issues: cycles such as a twice-yearly report ----------

def issue_path(d, iid):
    if not ID_RX.match(iid or ""):
        raise ValueError("bad issue id")
    return d / "issues" / f"{iid}.json"


def load_issue(d, iid):
    f = issue_path(d, iid)
    if not f.is_file():
        raise LookupError("no such issue")
    return json.loads(f.read_text(encoding="utf-8"))


def list_issues(pid):
    d = pdir(pid)
    out = []
    for f in sorted((d / "issues").glob("*.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            pass
    return sorted(out, key=lambda x: (x.get("deadline") or "9999", x["id"]))


def current_issue(issues):
    open_ = [i for i in issues if i.get("status") == "open"]
    return open_[0] if open_ else None


def check_date(v):
    v = one_line(v)
    if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError("dates are YYYY-MM-DD")
    return v


def create_issue(pid, member, iid, name, deadline="", publish=""):
    project = load_project(pid)
    if not is_lead(project, member):
        raise PermissionError("only leads can open an issue")
    with LOCK:
        d = pdir(pid)
        f = issue_path(d, iid)
        if f.exists():
            raise ValueError("issue already exists")
        stages = [{"name": one_line(s.get("name")), "area": one_line(s.get("area", "")), "status": "todo", "due": ""}
                  for s in project.get("issue_stages", []) if one_line(s.get("name"))]
        data = {"id": iid, "name": one_line(name) or iid, "deadline": check_date(deadline), "publish": check_date(publish),
                "status": "open", "created": now(), "created_by": member["name"], "stages": stages}
        atomic_write(f, json.dumps(data, ensure_ascii=False, indent=1))
        commit(d, f"issue {iid} opened", member["name"])
    return data


def update_issue(pid, member, iid, b):
    project = load_project(pid)
    with LOCK:
        d = pdir(pid)
        data = load_issue(d, iid)
        if "stage" in b:   # one stage: status or due date, by its owners or a lead
            i = int(b["stage"])
            if not 0 <= i < len(data["stages"]):
                raise ValueError("no such stage")
            st = data["stages"][i]
            if not can_act_on_area(project, member, st.get("area")):
                raise PermissionError("only the owners of this stage or a lead can change it")
            if "status" in b:
                if b["status"] not in STAGE_STATUSES:
                    raise ValueError("bad stage status")
                st["status"] = b["status"]
                st["changed_by"], st["changed_at"] = member["name"], now()
            if "due" in b:
                st["due"] = check_date(b["due"])
            msg = f"issue {iid}: {st['name']} {st['status']}"
        else:
            if not is_lead(project, member):
                raise PermissionError("only leads can change an issue")
            for k in ("name",):
                if k in b:
                    data[k] = one_line(b[k]) or data[k]
            for k in ("deadline", "publish"):
                if k in b:
                    data[k] = check_date(b[k])
            msg = f"issue {iid} changed"
        atomic_write(issue_path(d, iid), json.dumps(data, ensure_ascii=False, indent=1))
        commit(d, msg, member["name"])
    return data


def freeze_issue(pid, member, iid):
    """Keep a copy of every managed table as it is now, under issues/<id>/, and mark the issue frozen."""
    project = load_project(pid)
    if not is_lead(project, member):
        raise PermissionError("only leads can freeze an issue")
    with LOCK:
        d = pdir(pid)
        data = load_issue(d, iid)
        if data.get("status") == "frozen":
            raise ValueError("already frozen")
        snap = d / "issues" / iid
        snap.mkdir(parents=True, exist_ok=True)
        kept = []
        for f in sorted((d / "tables").glob("*")):
            if f.suffix in (".csv", ".md"):
                shutil.copy2(f, snap / f.name)
                if f.suffix == ".csv":
                    kept.append({"name": f.stem, "rows": table_info(d, f.stem)["rows"],
                                 "sha256": hashlib.sha256(f.read_bytes()).hexdigest()})
        data.update(status="frozen", frozen_at=now(), frozen_by=member["name"], tables=kept)
        atomic_write(issue_path(d, iid), json.dumps(data, ensure_ascii=False, indent=1))
        commit(d, f"issue {iid} frozen ({len(kept)} tables)", member["name"])
        if shutil.which("git") and (d / ".git").exists():
            git(d, "tag", "-f", f"issue-{iid}", check=False)
    return data


def read_issue_table(pid, iid, name):
    d = pdir(pid)
    load_issue(d, iid)
    f = d / "issues" / iid / f"{table_name(name)}.csv"
    if not f.is_file():
        raise LookupError("the issue has no copy of this table")
    header, rows = read_csv(f)
    return {"name": name, "issue": iid, "header": header, "data": rows}


# ---------- scheduled jobs ----------

def parse_every(spec):
    """'manual', 'hourly', 'daily 07:00', 'weekly mon 07:00', 'monthly 1 07:00' -> rule, or None for manual."""
    s = one_line(spec).lower()
    if s in ("", "manual", "수동"):
        return None
    if s in ("hourly", "매시"):
        return ("hourly",)
    m = re.fullmatch(r"(?:daily|매일)\s+(\d{1,2}):(\d{2})", s)
    if m:
        return ("daily", int(m.group(1)), int(m.group(2)))
    m = re.fullmatch(r"(?:weekly|매주)\s+(\S+)\s+(\d{1,2}):(\d{2})", s)
    if m:
        w = m.group(1)
        day = DAYS[w[:3]] if w[:3] in DAYS else DAYS.get(w[:1])
        if day is not None:
            return ("weekly", day, int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(?:monthly|매월)\s+(\d{1,2})\s+(\d{1,2}):(\d{2})", s)
    if m and 1 <= int(m.group(1)) <= 28:
        return ("monthly", int(m.group(1)), int(m.group(2)), int(m.group(3)))
    raise ValueError(f"unknown schedule: {spec}")


def next_run(spec, after):
    rule = parse_every(spec)
    if rule is None:
        return None
    t = after.replace(second=0, microsecond=0)
    if rule[0] == "hourly":
        return t.replace(minute=0) + timedelta(hours=1)
    if rule[0] == "daily":
        c = t.replace(hour=rule[1], minute=rule[2])
        return c if c > after else c + timedelta(days=1)
    if rule[0] == "weekly":
        c = t.replace(hour=rule[2], minute=rule[3]) + timedelta(days=(rule[1] - t.weekday()) % 7)
        return c if c > after else c + timedelta(days=7)
    c = t.replace(day=rule[1], hour=rule[2], minute=rule[3])
    if c > after:
        return c
    y, mo = (c.year + 1, 1) if c.month == 12 else (c.year, c.month + 1)
    return c.replace(year=y, month=mo)


def list_jobs(pid):
    d = pdir(pid)
    state = load_state(d)
    out = []
    for f in sorted((d / "jobs").glob("*.md")):
        if not ID_RX.match(f.stem):
            continue
        meta, body = read_record(f)
        st = state.get(f.stem, {})
        try:
            parse_every(meta.get("every", ""))
            bad = ""
        except ValueError as e:
            bad = str(e)
        out.append({"id": f.stem, "title": meta.get("title") or f.stem, "every": meta.get("every", "manual"), "kind": meta.get("kind", "script"),
                    "run": meta.get("run", ""), "area": meta.get("area", ""), "enabled": meta.get("enabled", "yes") != "no",
                    "tables": names(meta.get("tables")), "description": one_line(body)[:300], "error": bad,
                    "next": st.get("next", ""), "last": st.get("last", ""), "last_status": st.get("last_status", ""),
                    "last_run": st.get("last_run", ""), "running": (pid, f.stem) in RUNNING})
    return out


def load_state(d):
    try:
        return json.loads((d / "runs" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(d, state):
    atomic_write(d / "runs" / "state.json", json.dumps(state, ensure_ascii=False, indent=1))


def runner_config():
    try:
        cfg = json.loads((ROOT / "runner.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    llm = dict(cfg.get("llm") or {})
    llm["base_url"] = os.environ.get("SAIA_RUNNER_LLM_URL") or llm.get("base_url", "")
    llm["model"] = os.environ.get("SAIA_RUNNER_LLM_MODEL") or llm.get("model", "")
    key = os.environ.get(llm.get("api_key_env") or "SAIA_RUNNER_LLM_KEY", "")
    if not key and llm.get("api_key_file"):
        try:
            key = Path(llm["api_key_file"]).expanduser().read_text(encoding="utf-8").strip()
        except OSError:
            key = ""
    llm["key"] = key
    return {"llm": llm}


def run_script(d, script, env_extra, timeout):
    if not SCRIPT_RX.match(script or ""):
        raise ValueError("bad script name")
    f = (d / "jobs" / script).resolve()
    if f.parent != (d / "jobs").resolve() or not f.is_file():
        raise ValueError(f"no such script in jobs/: {script}")
    cmd = [sys.executable, str(f)] if f.suffix == ".py" else (["bash", str(f)] if f.suffix == ".sh" else [str(f)])
    env = dict(os.environ, SAIA_PROJECT=d.name, SAIA_PROJECT_DIR=str(d), SAIA_TABLES=str(d / "tables"),
               SAIA_INBOX_PROPOSALS=str(d / "inbox" / "proposals"), SAIA_INBOX_BACKLOG=str(d / "inbox" / "backlog"), **env_extra)
    try:
        r = subprocess.run(cmd, cwd=d, env=env, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stdout + ("\n" + r.stderr if r.stderr else ""))[-8000:]
    except subprocess.TimeoutExpired as e:
        return False, f"stopped after {timeout} s\n" + str(e.stdout or "")[-4000:]


LLM_SYSTEM = """You help keep a standing research project up to date. Read the instructions and the managed tables,
then answer with one JSON object and nothing else:
{"proposals": [{"title": "...", "kind": "update|improve|change|other", "area": "...", "body": "Markdown: what changes and the evidence",
  "patch": {"table": "<table name>", "upsert": [{"<key column>": "...", "<column>": "..."}], "delete": []}}],
 "backlog": [{"title": "...", "why": "...", "area": "..."}],
 "note": "one or two sentences on what you checked"}
Rules: propose a change only when the instructions or the tables give a reason; leave "patch" out when no table changes;
never invent numbers or sources; do not repeat proposals or backlog items that are already open (listed below);
write titles and bodies in the language of the instructions."""


def call_llm(messages, timeout):
    llm = runner_config()["llm"]
    if not llm["base_url"] or not llm["model"]:
        raise ValueError("no local model is set (runner.json llm.base_url and llm.model)")
    req = urllib.request.Request(llm["base_url"].rstrip("/") + "/chat/completions", method="POST",
                                 data=json.dumps({"model": llm["model"], "messages": messages, "temperature": 0.2}).encode("utf-8"),
                                 headers=dict({"Content-Type": "application/json"}, **({"Authorization": f"Bearer {llm['key']}"} if llm["key"] else {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310  address set by the server admin
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"] or ""


def parse_llm_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("the model did not answer with JSON")
    return json.loads(text[start:end + 1])


def run_llm_job(pid, d, meta, body, timeout):
    tables = names(meta.get("tables")) or [t["name"] for t in list_tables(pid)]
    parts = [body.strip(), "\n## Managed tables"]
    for t in tables:
        try:
            info = read_table(pid, t)
        except (LookupError, ValueError):
            continue
        cols = "; ".join(f"{c['name']}: {c['note']}" for c in info["columns"] if c["note"])
        parts.append(f"\n### {t} ({info['title']}, key column: {info['key']})\n{cols}\n```csv\n{info['csv'][:12000]}\n```")
    open_p = [m["title"] for m in list_records(d, "proposals") if m.get("status") == "pending"]
    open_b = [m["title"] for m in list_records(d, "backlog") if m.get("status") == "open"]
    parts.append("\n## Already open\nProposals: " + ("; ".join(open_p) or "none") + "\nBacklog: " + ("; ".join(open_b) or "none"))
    answer = call_llm([{"role": "system", "content": LLM_SYSTEM}, {"role": "user", "content": "\n".join(parts)}], timeout)
    out = parse_llm_json(answer)
    made, notes = [], [one_line(out.get("note", ""))]
    by = meta.get("title") or d.name
    props, backs = list(out.get("proposals") or []), list(out.get("backlog") or [])
    if len(props) > 20 or len(backs) > 20:   # 한 번에 너무 많이 올리지 않는다
        notes.append(f"kept the first 20 of {len(props)} proposals and {len(backs)} backlog items")
    for p in props[:20]:
        try:
            made.append(create_proposal(pid, p.get("title", ""), p.get("body", ""), p.get("kind", "other"), p.get("area") or meta.get("area", ""),
                                        "", by, "job:" + meta["id"], patch=p.get("patch") or None)["id"])
        except (ValueError, TypeError) as e:
            notes.append(f"skipped a proposal ({one_line(p.get('title'))[:60]}): {e}")
    for b in backs[:20]:
        try:
            made.append(add_backlog(pid, b.get("title", ""), b.get("why", ""), b.get("area") or meta.get("area", ""), by, "job:" + meta["id"])["id"])
        except (ValueError, TypeError) as e:
            notes.append(f"skipped a backlog item: {e}")
    return made, "\n".join(n for n in notes if n)


def claim(pid, jid):
    with LOCK:
        if (pid, jid) in RUNNING:
            raise ValueError("the job is already running")
        RUNNING.add((pid, jid))


def run_job(pid, jid, by="schedule", claimed=False):
    """Run one job now, in this thread. Returns the run record."""
    d = pdir(pid)
    if not ID_RX.match(jid or "") or not (d / "jobs" / f"{jid}.md").is_file():
        if claimed:
            RUNNING.discard((pid, jid))
        raise LookupError("no such job")
    if not claimed:
        claim(pid, jid)
    started = datetime.now(KST)
    run_id = started.strftime("%Y%m%d-%H%M%S") + "-" + jid
    rec = {"id": run_id, "job": jid, "title": jid, "kind": "script", "by": by,
           "started": started.strftime("%Y-%m-%d %H:%M:%S"), "status": "running", "created": [], "log": ""}
    meta = {}
    try:
        meta, body = read_record(d / "jobs" / f"{jid}.md")
        meta["id"] = jid
        rec.update(title=meta.get("title") or jid, kind=meta.get("kind", "script"))
        atomic_write(d / "runs" / f"{run_id}.json", json.dumps(rec, ensure_ascii=False, indent=1))
        timeout = int(meta.get("timeout") or 1800)
        if meta.get("kind", "script") == "llm":
            made, text = run_llm_job(pid, d, meta, body, timeout)
            ok = True
        else:
            ok, text = run_script(d, meta.get("run", ""), {"SAIA_JOB": jid}, timeout)
            made = ingest_inbox(pid)
        rec.update(status="ok" if ok else "error", created=made, log=text)
    except Exception as e:  # noqa: BLE001  a job's failure is recorded, never raised into the scheduler
        rec.update(status="error", log=f"{type(e).__name__}: {e}")
    finally:
        RUNNING.discard((pid, jid))
    fin = datetime.now(KST)
    rec["finished"] = fin.strftime("%Y-%m-%d %H:%M:%S")
    rec["seconds"] = round((fin - started).total_seconds(), 1)
    atomic_write(d / "runs" / f"{run_id}.json", json.dumps(rec, ensure_ascii=False, indent=1))
    with LOCK:
        state = load_state(d)
        st = state.setdefault(jid, {})
        st.update(last=rec["finished"][:16], last_status=rec["status"], last_run=run_id)
        try:
            nx = next_run(meta.get("every", ""), fin)
        except ValueError:
            nx = None
        st["next"] = nx.strftime("%Y-%m-%d %H:%M") if nx else ""
        save_state(d, state)
    log(f"{pid}: job {jid} {rec['status']}, {len(rec['created'])} item(s)")
    return rec


def start_job(pid, jid, member):
    d = pdir(pid)
    if not ID_RX.match(jid or "") or not (d / "jobs" / f"{jid}.md").is_file():
        raise LookupError("no such job")
    meta, _ = read_record(d / "jobs" / f"{jid}.md")
    if not can_act_on_area(load_project(pid), member, meta.get("area", "")):
        raise PermissionError("only a lead or the owners of the job's area can run it")
    claim(pid, jid)
    threading.Thread(target=run_job, args=(pid, jid, member["name"], True), daemon=True).start()
    return {"ok": True, "job": jid}


def list_runs(pid, job="", limit=30):
    d = pdir(pid)
    out = []
    for f in sorted((d / "runs").glob("*.json"), reverse=True):
        if not RUN_RX.match(f.stem) or (job and not f.stem.endswith("-" + job)):
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        r["log"] = r.get("log", "")[-300:]
        out.append(r)
        if len(out) >= limit:
            break
    return out


def read_run(pid, run_id):
    if not RUN_RX.match(run_id or ""):
        raise ValueError("bad run id")
    f = pdir(pid) / "runs" / f"{run_id}.json"
    if not f.is_file():
        raise LookupError("no such run")
    return json.loads(f.read_text(encoding="utf-8"))


def schedule_tick(at=None):
    """Start every job that is due. The first time a job is seen, only its next time is set."""
    at = at or datetime.now(KST)
    started = []
    for pid in project_ids():
        try:
            d = pdir(pid)
            state = load_state(d)
            changed = False
            for j in list_jobs(pid):
                st = state.setdefault(j["id"], {})
                if not j["enabled"] or j["error"] or parse_every(j["every"]) is None:
                    if st.get("next"):
                        st["next"], changed = "", True
                    continue
                if not st.get("next"):
                    st["next"], changed = next_run(j["every"], at).strftime("%Y-%m-%d %H:%M"), True
                    continue
                due = datetime.strptime(st["next"], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
                if due <= at and (pid, j["id"]) not in RUNNING:
                    claim(pid, j["id"])
                    threading.Thread(target=run_job, args=(pid, j["id"], "schedule", True), daemon=True).start()
                    started.append((pid, j["id"]))
            if changed:
                save_state(d, state)
        except Exception as e:  # noqa: BLE001
            log(f"{pid}: schedule: {e}")
    return started


def run_apply(pid, rid, script):
    """After approval: run jobs/<script> with the proposal, then mark it done or failed."""
    d = pdir(pid)
    ok, text = run_script(d, script, {"SAIA_PROPOSAL": rid, "SAIA_PROPOSAL_FILE": str(d / "proposals" / f"{rid}.md")}, 1800)
    ingest_inbox(pid)
    last = [x for x in text.strip().splitlines() if x.strip()][-1:] or [""]
    set_status(pid, rid, "done" if ok else "failed", (script + ": " + last[0])[:300])


# ---------- the board: everything the app shows for one project ----------

def activity(pid, limit=40):
    d = pdir(pid)
    ev = []
    for m in list_records(d, "proposals"):
        ev.append({"at": m.get("created", ""), "kind": "proposed", "id": m["id"], "title": m["title"], "by": m.get("by", "")})
        if m.get("decided_at"):
            ev.append({"at": m["decided_at"], "kind": m["status"] if m["status"] in ("approved", "rejected") else "approved",
                       "id": m["id"], "title": m["title"], "by": m.get("decided_by", "")})
        if m.get("finished_at") and m["status"] in ("done", "failed", "withdrawn"):
            ev.append({"at": m["finished_at"], "kind": m["status"], "id": m["id"], "title": m["title"], "by": m.get("finished_by", ""),
                       "note": m.get("result", "")})
    for m in list_records(d, "backlog"):
        ev.append({"at": m.get("created", ""), "kind": "backlog", "id": m["id"], "title": m["title"], "by": m.get("by", "")})
        if m.get("changed_at") and m.get("status") != "open":
            ev.append({"at": m["changed_at"], "kind": "backlog_" + m["status"], "id": m["id"], "title": m["title"], "by": m.get("changed_by", "")})
    for i in list_issues(pid):
        ev.append({"at": i.get("created", ""), "kind": "issue_opened", "id": i["id"], "title": i["name"], "by": i.get("created_by", "")})
        if i.get("frozen_at"):
            ev.append({"at": i["frozen_at"], "kind": "issue_frozen", "id": i["id"], "title": i["name"], "by": i.get("frozen_by", "")})
    for r in list_runs(pid, limit=20):
        if r.get("finished"):
            ev.append({"at": r["finished"][:16], "kind": "job_" + r["status"], "id": r["id"], "title": r.get("title", r["job"]),
                       "by": r.get("by", ""), "note": f"{len(r.get('created', []))}"})
    ev.sort(key=lambda e: e["at"], reverse=True)
    return ev[:limit]


def board(pid):
    d = pdir(pid)
    project = load_project(pid)
    issues = list_issues(pid)
    return {"project": project, "proposals": list_records(d, "proposals"), "decisions": list_records(d, "decisions")[-80:][::-1],
            "backlog": list_records(d, "backlog"), "tables": list_tables(pid), "issues": issues, "issue": current_issue(issues),
            "jobs": list_jobs(pid), "llm": bool(runner_config()["llm"]["base_url"]), "activity": activity(pid), "members": member_list(),
            "version": VERSION}


def counts(pid):
    d = pdir(pid)
    props = list_records(d, "proposals")
    return {"pending": sum(p.get("status") == "pending" for p in props),
            "approved": sum(p.get("status") == "approved" for p in props),
            "backlog": sum(b.get("status") == "open" for b in list_records(d, "backlog"))}


def my_pending(pid, member):
    d = pdir(pid)
    project = load_project(pid)
    return sum(1 for p in list_records(d, "proposals") if p.get("status") == "pending" and can_decide(project, member, p)[0])


def member_list():
    return [{"name": m["name"], "admin": bool(m.get("admin"))} for m in load_members()]


def read_one(pid, sub, rid):
    if not REC_RX.match(rid or ""):
        raise ValueError("bad id")
    f = pdir(pid) / sub / f"{rid}.md"
    if not f.is_file():
        raise LookupError("not found")
    meta, body = read_record(f)
    return {"meta": meta, "body": body}


def save_settings(pid, member, b):
    project = load_project(pid)
    if not is_lead(project, member):
        raise PermissionError("only leads can change settings")
    with LOCK:
        data = load_project(pid)
        for k in ("name", "purpose"):
            if k in b:
                data[k] = one_line(b[k]) or data.get(k, "")
        if "leads" in b:
            data["leads"] = names(b["leads"])
            if not member.get("admin") and member["name"] not in data["leads"]:
                raise ValueError("you cannot remove yourself from the leads")
        if "areas" in b:
            data["areas"] = {one_line(k): names(v) for k, v in b["areas"].items() if one_line(k)}
        if "issue_stages" in b:
            data["issue_stages"] = [{"name": one_line(s.get("name")), "area": one_line(s.get("area", ""))}
                                    for s in b["issue_stages"] if one_line(s.get("name"))]
        save_project(pid, data)
        commit(pdir(pid), "settings changed", member["name"])
    return data


# ---------- HTTP API ----------

class Api(BaseHTTPRequestHandler):
    server_version = "saia-runner/" + VERSION

    def log_message(self, fmt, *a):
        pass

    def reply(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def member(self):
        auth = self.headers.get("Authorization", "")
        return member_by_key(auth[7:].strip() if auth.startswith("Bearer ") else "")

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2_000_000:
            raise ValueError("too large")
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def handle_one(self, method):
        u = urlparse(self.path)
        path = [unquote(x) for x in u.path.strip("/").split("/") if x]
        q = parse_qs(u.query)
        if path == ["api", "health"]:
            return self.reply({"ok": True, "version": VERSION})
        m = self.member()
        if not m:
            return self.reply({"error": "unknown key"}, 401)
        if path[:1] != ["api"]:
            return self.reply({"error": "not found"}, 404)
        p, get, post = path[1:], method == "GET", method == "POST"
        b = self.body() if post else {}
        if p == ["whoami"]:
            return self.reply({"name": m["name"], "admin": bool(m.get("admin")), "version": VERSION})
        if p == ["members"] and get:
            return self.reply({"members": member_list()})
        if p == ["projects"] and get:
            return self.reply({"projects": [dict(load_project(i), counts=counts(i), mine=my_pending(i, m)) for i in project_ids()]})
        if len(p) < 2 or p[0] != "projects":
            return self.reply({"error": "not found"}, 404)
        pid, rest = p[1], p[2:]
        if not rest and get:
            return self.reply(board(pid))
        if rest == ["settings"] and post:
            return self.reply(save_settings(pid, m, b))
        if rest == ["activity"] and get:
            return self.reply({"activity": activity(pid, 100)})
        if rest[:1] == ["proposals"]:
            if len(rest) == 1 and post:
                return self.reply(create_proposal(pid, b.get("title", ""), b.get("body", ""), b.get("kind", "other"), b.get("area", ""),
                                                  b.get("target", ""), b.get("by", ""), m["name"], patch=b.get("patch") or None))
            if len(rest) == 2 and get:
                return self.reply(read_proposal(pid, rest[1]))
            if rest[2:] == ["decide"] and post:
                return self.reply(decide(pid, rest[1], m, b.get("decision", ""), b.get("note", "")))
            if rest[2:] == ["status"] and post:
                return self.reply(mark_proposal(pid, rest[1], m, b.get("status", ""), b.get("note", "")))
            if rest[2:] == ["comments"] and post:
                return self.reply(add_comment(pid, rest[1], m, b.get("text", "")))
        if rest[:1] == ["backlog"]:
            if len(rest) == 1 and post:
                return self.reply(add_backlog(pid, b.get("title", ""), b.get("why", ""), b.get("area", ""), b.get("by", ""), m["name"]))
            if len(rest) == 2 and post:
                return self.reply(backlog_status(pid, rest[1], b.get("status", ""), m))
        if rest[:1] == ["decisions"] and len(rest) == 2 and get:
            return self.reply(read_one(pid, "decisions", rest[1]))
        if rest[:1] == ["tables"]:
            if len(rest) == 1 and get:
                return self.reply({"tables": list_tables(pid)})
            if len(rest) == 1 and post:
                return self.reply(create_table(pid, m, b.get("name", ""), b.get("title", ""), b.get("key", ""), b.get("columns"),
                                               b.get("area", ""), b.get("description", ""), b.get("notes")))
            if len(rest) == 2 and get:
                return self.reply(read_table(pid, rest[1]))
            if rest[2:] == ["preview"] and post:
                return self.reply(preview_patch(pid, normalize_patch(pid, dict(b, table=rest[1]))))
        if rest[:1] == ["issues"]:
            if len(rest) == 1 and get:
                return self.reply({"issues": list_issues(pid)})
            if len(rest) == 1 and post:
                return self.reply(create_issue(pid, m, b.get("id", ""), b.get("name", ""), b.get("deadline", ""), b.get("publish", "")))
            if len(rest) == 2 and get:
                return self.reply(load_issue(pdir(pid), rest[1]))
            if len(rest) == 2 and post:
                return self.reply(update_issue(pid, m, rest[1], b))
            if rest[2:] == ["freeze"] and post:
                return self.reply(freeze_issue(pid, m, rest[1]))
            if len(rest) == 4 and rest[2] == "tables" and get:
                return self.reply(read_issue_table(pid, rest[1], rest[3]))
        if rest[:1] == ["jobs"]:
            if len(rest) == 1 and get:
                return self.reply({"jobs": list_jobs(pid), "llm": bool(runner_config()["llm"]["base_url"])})
            if rest[2:] == ["run"] and post:
                return self.reply(start_job(pid, rest[1], m))
        if rest[:1] == ["runs"]:
            if len(rest) == 1 and get:
                return self.reply({"runs": list_runs(pid, (q.get("job") or [""])[0])})
            if len(rest) == 2 and get:
                return self.reply(read_run(pid, rest[1]))
        return self.reply({"error": "not found"}, 404)

    def run(self, method):
        try:
            self.handle_one(method)
        except PermissionError as e:
            self.reply({"error": str(e)}, 403)
        except LookupError as e:
            self.reply({"error": str(e)}, 404)
        except (ValueError, KeyError, TypeError) as e:
            self.reply({"error": str(e)}, 400)

    def do_GET(self):
        self.run("GET")

    def do_POST(self):
        self.run("POST")


def background_loop(stop, every=15):
    """Check the inboxes every few seconds and start due jobs."""
    for pid in project_ids():
        try:
            ensure_layout(pdir(pid))
        except (LookupError, ValueError, OSError):
            pass
    while True:
        for pid in project_ids():
            try:
                made = ingest_inbox(pid)
                if made:
                    log(f"{pid}: filed {', '.join(made)}")
            except Exception as e:  # noqa: BLE001  one bad project must not stop the others
                log(f"{pid}: inbox: {e}")
        schedule_tick()
        if stop.wait(every):
            return


inbox_loop = background_loop   # the name used before 0.8.0


def serve(host, port, every=15):
    stop = threading.Event()
    threading.Thread(target=background_loop, args=(stop, every), daemon=True).start()
    srv = ThreadingHTTPServer((host, port), Api)
    log(f"SAIA standing server {VERSION} on {host}:{port}, root {ROOT}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


def main(argv=None):
    global ROOT
    ap = argparse.ArgumentParser(description="SAIA standing server")
    ap.add_argument("--root", default=os.environ.get("SAIA_RUNNER_ROOT", "."), help="folder that holds members.json and projects/")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8790)
    s.add_argument("--inbox-every", type=float, default=15, help="seconds between inbox and schedule checks")
    a = sub.add_parser("add-member", help="add a person and print their key (shown once); adding the same name again gives a new key")
    a.add_argument("name")
    a.add_argument("--admin", action="store_true")
    r = sub.add_parser("remove-member")
    r.add_argument("name")
    sub.add_parser("members")
    n = sub.add_parser("new-project")
    n.add_argument("id")
    n.add_argument("--name", default="")
    n.add_argument("--purpose", default="")
    n.add_argument("--leads", default="", help="comma-separated member names")
    j = sub.add_parser("run-job", help="run one job now and print the result")
    j.add_argument("project")
    j.add_argument("job")
    sub.add_parser("list")
    args = ap.parse_args(argv)
    ROOT = Path(args.root).resolve()
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.cmd == "serve":
        serve(args.host, args.port, args.inbox_every)
    elif args.cmd == "add-member":
        print(add_member(args.name, args.admin))
    elif args.cmd == "remove-member":
        remove_member(args.name)
    elif args.cmd == "members":
        for x in member_list():
            print(x["name"] + (" (admin)" if x["admin"] else ""))
    elif args.cmd == "new-project":
        print(json.dumps(new_project(args.id, args.name, args.purpose, names(args.leads)), ensure_ascii=False))
    elif args.cmd == "run-job":
        rec = run_job(args.project, args.job, "command line")
        print(json.dumps({k: rec[k] for k in ("status", "created", "seconds")}, ensure_ascii=False))
        print(rec["log"])
        return 0 if rec["status"] == "ok" else 1
    elif args.cmd == "list":
        for pid in project_ids():
            print(pid, json.dumps(counts(pid)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
