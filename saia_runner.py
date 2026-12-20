#!/usr/bin/env python3
"""SAIA standing server: shared records for standing projects, kept on an always-on Linux server.

A standing project is a folder of small records that several people and agents work on:
proposals (changes that wait for approval), decisions (who approved or rejected what, and why),
the backlog (things found missing along the way) and managed tables (CSV). Every record is one
Markdown file with a short header, so two people never edit the same file and git keeps the history.

    python3 saia_runner.py --root /srv/saia serve --port 8790
    python3 saia_runner.py --root /srv/saia add-member Song --admin
    python3 saia_runner.py --root /srv/saia new-project indicators --name "Indicator review"

Agents running on the server can drop a proposal or a backlog item as a Markdown file into
<project>/inbox/proposals/ or <project>/inbox/backlog/; the server checks it, gives it a number
and files it. The desktop app talks to the HTTP API with a per-person key.
Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote

VERSION = "0.8.0"
KST = timezone(timedelta(hours=9))
LOCK = threading.RLock()
ROOT = Path(".")
KINDS = ("update", "improve", "change", "other")   # data update, improvement of the work, change to managed records, other
STATUSES = ("pending", "approved", "rejected", "done", "failed")
ID_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
REC_RX = re.compile(r"^[PDB]-\d{8}-\d{3}$")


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
    return " ".join(str(v or "").split())


def render_record(meta, body):
    head = "\n".join(f"{k}: {one_line(v)}" for k, v in meta.items())
    return f"---\n{head}\n---\n\n{body.strip()}\n"


def read_record(path):
    meta, body = parse_record(Path(path).read_text(encoding="utf-8"))
    meta.setdefault("id", Path(path).stem)
    return meta, body


def write_record(path, meta, body):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(render_record(meta, body), encoding="utf-8")
    os.replace(tmp, path)


def next_id(folder, prefix):
    day = datetime.now(KST).strftime("%Y%m%d")
    folder.mkdir(parents=True, exist_ok=True)
    n = [int(p.stem.rsplit("-", 1)[1]) for p in folder.glob(f"{prefix}-{day}-*.md") if p.stem.rsplit("-", 1)[1].isdigit()]
    return f"{prefix}-{day}-{(max(n) + 1 if n else 1):03d}"


def names(v):
    """'A, B' -> ['A', 'B']"""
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


# ---------- projects ----------

def projects_dir():
    return ROOT / "projects"


def pdir(pid):
    if not ID_RX.match(pid or ""):
        raise ValueError("bad project id")
    d = projects_dir() / pid
    if not (d / "project.json").is_file():
        raise LookupError("no such project")
    return d


def load_project(pid):
    return json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8"))


def save_project(pid, data):
    p = pdir(pid) / "project.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def new_project(pid, name="", purpose="", leads=None):
    if not ID_RX.match(pid or ""):
        raise ValueError("project id: lowercase letters, digits, - and _ only")
    d = projects_dir() / pid
    if (d / "project.json").exists():
        raise ValueError("project already exists")
    for sub in ("proposals", "decisions", "backlog", "tables", "inbox/proposals", "inbox/backlog"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    data = {"id": pid, "name": name or pid, "purpose": purpose, "leads": leads or [], "areas": {}, "created": now()}
    (d / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "README.md").write_text(PROJECT_README, encoding="utf-8")
    commit(d, f"New standing project {pid}", "saia")
    return data


PROJECT_README = """# Standing project

Records here are written by the SAIA standing server. Do not edit them by hand.

- `proposals/`: changes that wait for approval (one file each)
- `decisions/`: approvals and rejections with the reason
- `backlog/`: things found missing (data, checks, definitions)
- `tables/`: managed tables (CSV). Change them only through an approved proposal.
- `inbox/proposals/`, `inbox/backlog/`: agents on this server drop new items here as Markdown;
  the server checks them, numbers them and moves them into place.

A dropped proposal looks like this:

    ---
    title: Update the elderly poverty rate to 2025
    kind: update
    area: income
    target: tables/indicators.csv
    by: weekly release check (DeepSeek)
    ---

    ## What changes
    ## Evidence
    ## What to do once approved
"""


def project_ids():
    if not projects_dir().is_dir():
        return []
    return sorted(p.name for p in projects_dir().iterdir() if (p / "project.json").is_file() and ID_RX.match(p.name))


def owners_of(project, area):
    return names(", ".join((project.get("areas") or {}).get(area or "", [])))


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


# ---------- git history ----------

def commit(d, msg, author):
    if not shutil.which("git"):
        return
    try:
        if not (d / ".git").exists():
            subprocess.run(["git", "init", "-q"], cwd=d, check=True)
        subprocess.run(["git", "add", "-A"], cwd=d, check=True)
        r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=d)
        if r.returncode == 0:
            return
        safe = re.sub(r"[<>\n]", "", author) or "saia"
        subprocess.run(["git", "-c", f"user.name={safe}", "-c", "user.email=saia@localhost", "commit", "-q", "-m", msg],
                       cwd=d, check=True)
    except (OSError, subprocess.CalledProcessError) as e:
        log(f"git: {e}")


# ---------- proposals, decisions, backlog ----------

def list_records(d, sub):
    out = []
    for f in sorted((d / sub).glob("*.md")):
        if REC_RX.match(f.stem):
            meta, body = read_record(f)
            meta["summary"] = one_line(body)[:160]
            out.append(meta)
    return out


def create_proposal(pid, title, body, kind="other", area="", target="", by="", sent_by=""):
    title = one_line(title)
    if not title:
        raise ValueError("title is empty")
    kind = kind if kind in KINDS else "other"
    with LOCK:
        d = pdir(pid)
        project = load_project(pid)
        rid = next_id(d / "proposals", "P")
        meta = {"id": rid, "title": title, "kind": kind, "area": one_line(area), "target": one_line(target),
                "owners": ", ".join(owners_of(project, area)), "by": one_line(by) or sent_by, "sent_by": sent_by,
                "created": now(), "status": "pending"}
        write_record(d / "proposals" / f"{rid}.md", meta, body or "")
        commit(d, f"{rid} proposed: {title}", sent_by or meta["by"])
    return meta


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
    return meta


def set_status(pid, rid, status, note=""):
    """For the server's own executor: approved -> done or failed."""
    if status not in STATUSES:
        raise ValueError("bad status")
    with LOCK:
        d = pdir(pid)
        f = d / "proposals" / f"{rid}.md"
        meta, body = read_record(f)
        meta["status"] = status
        if note:
            meta["result"] = one_line(note)
        meta["finished_at"] = now()
        write_record(f, meta, body)
        commit(d, f"{rid} {status}", "saia")
    return meta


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
                                          meta.get("target", ""), meta.get("by", "agent on server"), "server")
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


def board(pid):
    d = pdir(pid)
    project = load_project(pid)
    props = list_records(d, "proposals")
    decs = list_records(d, "decisions")[-50:]
    backlog = list_records(d, "backlog")
    tables = [{"name": f.stem, "rows": max(sum(1 for _ in f.open(encoding="utf-8")) - 1, 0),
               "changed": datetime.fromtimestamp(f.stat().st_mtime, KST).strftime("%Y-%m-%d %H:%M")}
              for f in sorted((d / "tables").glob("*.csv"))]
    return {"project": project, "proposals": props, "decisions": decs[::-1], "backlog": backlog, "tables": tables}


def counts(pid):
    d = pdir(pid)
    props = list_records(d, "proposals")
    return {"pending": sum(p.get("status") == "pending" for p in props),
            "approved": sum(p.get("status") == "approved" for p in props),
            "backlog": sum(b.get("status") == "open" for b in list_records(d, "backlog"))}


def read_one(pid, sub, rid):
    if not REC_RX.match(rid or ""):
        raise ValueError("bad id")
    f = pdir(pid) / sub / f"{rid}.md"
    if not f.is_file():
        raise LookupError("not found")
    meta, body = read_record(f)
    return {"meta": meta, "body": body}


def read_table(pid, name):
    if not re.fullmatch(r"[\w.-]{1,80}", name or ""):
        raise ValueError("bad table name")
    f = pdir(pid) / "tables" / f"{name}.csv"
    if not f.is_file():
        raise LookupError("no such table")
    note = pdir(pid) / "tables" / f"{name}.md"
    return {"name": name, "csv": f.read_text(encoding="utf-8-sig"), "note": note.read_text(encoding="utf-8") if note.is_file() else ""}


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
        path = [unquote(x) for x in urlparse(self.path).path.strip("/").split("/") if x]
        if path == ["api", "health"]:
            return self.reply({"ok": True, "version": VERSION})
        m = self.member()
        if not m:
            return self.reply({"error": "unknown key"}, 401)
        if path[:1] != ["api"]:
            return self.reply({"error": "not found"}, 404)
        p = path[1:]
        b = self.body() if method == "POST" else {}
        if p == ["whoami"]:
            return self.reply({"name": m["name"], "admin": bool(m.get("admin")), "version": VERSION})
        if p == ["projects"] and method == "GET":
            return self.reply({"projects": [dict(load_project(i), counts=counts(i)) for i in project_ids()]})
        if len(p) >= 2 and p[0] == "projects":
            pid = p[1]
            if len(p) == 2 and method == "GET":
                return self.reply(board(pid))
            if p[2:] == ["settings"] and method == "POST":
                if not m.get("admin") and m["name"] not in load_project(pid).get("leads", []):
                    raise PermissionError("only leads can change settings")
                with LOCK:
                    data = load_project(pid)
                    for k in ("name", "purpose"):
                        if k in b:
                            data[k] = one_line(b[k])
                    if "leads" in b:
                        data["leads"] = [one_line(x) for x in b["leads"] if one_line(x)]
                    if "areas" in b:
                        data["areas"] = {one_line(k): [one_line(x) for x in v if one_line(x)] for k, v in b["areas"].items() if one_line(k)}
                    save_project(pid, data)
                    commit(pdir(pid), "settings changed", m["name"])
                return self.reply(data)
            if p[2:3] == ["proposals"]:
                if len(p) == 3 and method == "POST":
                    return self.reply(create_proposal(pid, b.get("title", ""), b.get("body", ""), b.get("kind", "other"), b.get("area", ""),
                                                      b.get("target", ""), b.get("by", ""), m["name"]))
                if len(p) == 4 and method == "GET":
                    return self.reply(read_one(pid, "proposals", p[3]))
                if len(p) == 5 and p[4] == "decide" and method == "POST":
                    return self.reply(decide(pid, p[3], m, b.get("decision", ""), b.get("note", "")))
            if p[2:3] == ["backlog"]:
                if len(p) == 3 and method == "POST":
                    return self.reply(add_backlog(pid, b.get("title", ""), b.get("why", ""), b.get("area", ""), b.get("by", ""), m["name"]))
                if len(p) == 4 and method == "POST":
                    return self.reply(backlog_status(pid, p[3], b.get("status", ""), m))
            if p[2:3] == ["decisions"] and len(p) == 4 and method == "GET":
                return self.reply(read_one(pid, "decisions", p[3]))
            if p[2:3] == ["tables"] and len(p) == 4 and method == "GET":
                return self.reply(read_table(pid, p[3]))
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


def inbox_loop(stop, every=15):
    while True:
        for pid in project_ids():
            try:
                made = ingest_inbox(pid)
                if made:
                    log(f"{pid}: filed {', '.join(made)}")
            except Exception as e:  # noqa: BLE001  one bad project must not stop the others
                log(f"{pid}: inbox: {e}")
        if stop.wait(every):
            return


def serve(host, port, every=15):
    stop = threading.Event()
    threading.Thread(target=inbox_loop, args=(stop, every), daemon=True).start()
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
    s.add_argument("--inbox-every", type=float, default=15, help="seconds between inbox checks")
    a = sub.add_parser("add-member", help="add a person and print their key (shown once)")
    a.add_argument("name")
    a.add_argument("--admin", action="store_true")
    n = sub.add_parser("new-project")
    n.add_argument("id")
    n.add_argument("--name", default="")
    n.add_argument("--purpose", default="")
    n.add_argument("--leads", default="", help="comma-separated member names")
    sub.add_parser("list")
    args = ap.parse_args(argv)
    ROOT = Path(args.root).resolve()
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.cmd == "serve":
        serve(args.host, args.port, args.inbox_every)
    elif args.cmd == "add-member":
        print(add_member(args.name, args.admin))
    elif args.cmd == "new-project":
        print(json.dumps(new_project(args.id, args.name, args.purpose, names(args.leads)), ensure_ascii=False))
    elif args.cmd == "list":
        for pid in project_ids():
            print(pid, json.dumps(counts(pid)))


if __name__ == "__main__":
    sys.exit(main())
