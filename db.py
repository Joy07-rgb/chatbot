"""SQLite storage shared by the website and the MCP server."""
import hashlib, hmac, json, os, secrets, sqlite3, time
from contextlib import contextmanager
import data
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("HELPDESK_DB", os.path.join(HERE, "helpdesk.db"))
CLEAN = False # set by app.py, so that only the web server closes unfinished tests
CATEGORIES = ["Admission","Fees","Academic","Documents","Hostel","IT support","Other"]
STATUSES = ["open","in_progress","resolved"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, role TEXT, student_id TEXT UNIQUE, name TEXT, email TEXT UNIQUE, dept TEXT, pw TEXT, created REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires REAL);
CREATE TABLE IF NOT EXISTS programs(code TEXT PRIMARY KEY, name TEXT, level TEXT, dept TEXT, credits TEXT, duration TEXT, tuition INTEGER, aliases TEXT);
CREATE TABLE IF NOT EXISTS kb(id INTEGER PRIMARY KEY, category TEXT, title TEXT, keywords TEXT, en TEXT, bn TEXT, source TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, ref TEXT UNIQUE, name TEXT, email TEXT, student_id TEXT, category TEXT, subject TEXT, body TEXT, status TEXT, priority TEXT, sample INTEGER DEFAULT 0, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, ticket_id INTEGER, author TEXT, kind TEXT, body TEXT, created REAL);
CREATE TABLE IF NOT EXISTS contact_notes(id INTEGER PRIMARY KEY, email TEXT, body TEXT, created REAL);
CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, conv TEXT, user_id INTEGER, role TEXT, text TEXT, mode TEXT, rating INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS unanswered(id INTEGER PRIMARY KEY, question TEXT UNIQUE, times INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS mcp_log(id INTEGER PRIMARY KEY, client TEXT, role TEXT, tool TEXT, args TEXT, ok INTEGER, ms REAL, created REAL);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, name TEXT, pages INTEGER, empty INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, doc_id INTEGER, page INTEGER, text TEXT);
CREATE TABLE IF NOT EXISTS services(id INTEGER PRIMARY KEY, name TEXT UNIQUE, office TEXT, category TEXT, words TEXT, fields TEXT);
CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, conv TEXT, service TEXT, details TEXT, ref TEXT, created REAL);
CREATE TABLE IF NOT EXISTS eval_runs(id INTEGER PRIMARY KEY, mode TEXT, total INTEGER, status TEXT, created REAL);
CREATE TABLE IF NOT EXISTS eval_results(id INTEGER PRIMARY KEY, run_id INTEGER, topic TEXT, question TEXT, expected TEXT, answer TEXT, ok INTEGER, reviewed INTEGER DEFAULT 0, ms REAL);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
"""
@contextmanager
def connect():
    c = sqlite3.connect(PATH, timeout=10); c.row_factory = sqlite3.Row
    try:
        yield c; c.commit()
    finally: c.close()
def rows(sql, *a):
    with connect() as c: return [dict(r) for r in c.execute(sql, a)]
def one(sql, *a):
    r = rows(sql, *a); return r[0] if r else None
def run(sql, *a):
    with connect() as c: return c.execute(sql, a).lastrowid
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()
def check_pw(pw, stored): return hmac.compare_digest(hash_pw(pw, stored.split("$")[0]), stored)
def setting(k, default=""):
    r = one("SELECT v FROM settings WHERE k=?", k); return r["v"] if r else default
def set_setting(k, v): run("INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, v)
def new_ref():
    while True:
        r = "KY-" + "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(6))
        if not one("SELECT 1 x FROM tickets WHERE ref=?", r): return r
def create_ticket(name, email, category, subject, body, student_id="", priority="normal", status="open", sample=0, at=None, office=""):
    name, email, subject, body = (str(x or "").strip() for x in (name, email, subject, body))
    if not name or "@" not in email or not subject or not body: raise ValueError("Name, a valid email, a subject and a message are needed.")
    if category not in CATEGORIES: category = "Other"
    ref, t = new_ref(), at or time.time()
    run("INSERT INTO tickets(ref,name,email,student_id,category,subject,body,status,priority,sample,created,updated,office) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ref, name[:80], email.lower()[:120], str(student_id or "")[:40], category, subject[:140], body[:4000], status, priority, sample, t, t, office)
    return ref
def ticket(ref, staff=False):
    t = one("SELECT * FROM tickets WHERE ref=?", str(ref).strip().upper())
    if t: t["messages"] = rows("SELECT author,kind,body,created FROM messages WHERE ticket_id=?" + ("" if staff else " AND kind!='note'") + " ORDER BY id", t["id"])
    return t
def on_file(user):
    """Details the university already holds for a student, used to fill in forms."""
    if not user: return {}
    try: p = json.loads(user.get("profile") or "{}")
    except ValueError: p = {}
    if user.get("dept"): p.setdefault("Programme", user["dept"])
    return p
def claim_draft(i):
    """True once only, so a double click cannot submit twice."""
    with connect() as c: return c.execute("UPDATE drafts SET ref='pending' WHERE id=? AND ref IS NULL",(i,)).rowcount == 1
def add_message(ref, author, kind, body):
    t = ticket(ref)
    if not t: raise ValueError("No ticket with that reference.")
    if not str(body or "").strip(): raise ValueError("The message is empty.")
    run("INSERT INTO messages(ticket_id,author,kind,body,created) VALUES(?,?,?,?,?)", t["id"], author, kind, body.strip()[:4000], time.time())
    status = "in_progress" if kind == "reply" and t["status"] == "open" else "open" if kind == "student" and t["status"] == "resolved" else t["status"]
    run("UPDATE tickets SET updated=?, status=? WHERE id=?", time.time(), status, t["id"])
def fields(service):
    """Form lines such as 'Purpose*' become [{name, required}]."""
    return [{"name":f.strip().rstrip("*").strip(),"required":f.strip().endswith("*")} for f in service["fields"].splitlines() if f.strip(" *")]
ONLINE = os.environ.get("ONLINE") == "1" # public website: no default staff password
def seed():
    now = time.time()
    if not one("SELECT 1 x FROM services") and setting("services") != "1":
        for x in data.SERVICES: run("INSERT INTO services(name,office,category,words,fields) VALUES(?,?,?,?,?)", *x)
        set_setting("services","1")
    if not one("SELECT 1 x FROM kb"):
        for k in data.KB: run("INSERT INTO kb(category,title,keywords,en,bn,source,updated) VALUES(?,?,?,?,?,?,?)", *k, now)
        for p in data.PROGRAMS: run("INSERT INTO programs VALUES(?,?,?,?,?,?,?,?)", *p)
    if not one("SELECT 1 x FROM users"):
        for u in [("staff","admin","Helpdesk Admin","admin@demo.local","Administration",secrets.token_urlsafe(32) if ONLINE else "admin123"),("student","demo","Demo Student","student@demo.local","CSE","demo123")]:
            run("INSERT INTO users(role,student_id,name,email,dept,pw,created) VALUES(?,?,?,?,?,?,?)", *u[:5], hash_pw(u[5]), now)
    run("UPDATE users SET profile=? WHERE student_id='demo' AND email='student@demo.local' AND coalesce(profile,'')=''", json.dumps(data.DEMO_PROFILE))
    if not one("SELECT 1 x FROM tickets") and setting("seeded") != "1":
        for n,e,s,c,sub,b,st,pr,d in data.SAMPLE_TICKETS:
            ref = create_ticket(n,e,c,sub,b,s,pr,st,1,now-d*86400-3600)
            if st != "open": run("INSERT INTO messages(ticket_id,author,kind,body,created) SELECT id,'Helpdesk Admin','reply','Thank you for writing. We have passed this to the right office and will update you here.',created+1800 FROM tickets WHERE ref=?", ref)
        set_setting("seeded","1")
def init():
    with connect() as c: c.execute("PRAGMA journal_mode=WAL"); c.executescript(SCHEMA)
    if "office" not in [r["name"] for r in rows("PRAGMA table_info(tickets)")]: run("ALTER TABLE tickets ADD COLUMN office TEXT DEFAULT ''")
    if "profile" not in [r["name"] for r in rows("PRAGMA table_info(users)")]: run("ALTER TABLE users ADD COLUMN profile TEXT DEFAULT ''")
    if "pinned" not in [r["name"] for r in rows("PRAGMA table_info(chats)")]: run("ALTER TABLE chats ADD COLUMN pinned INTEGER DEFAULT 0")
    run("UPDATE eval_runs SET status='stopped' WHERE status='running'") if CLEAN else None
    seed(); import campus; campus.init()
def reset():
    with connect() as c:
        for t in ["users","sessions","programs","kb","tickets","messages","contact_notes","chats","unanswered","mcp_log","drafts"]: c.execute("DELETE FROM " + t)
        c.execute("DELETE FROM settings WHERE k='seeded'")
    seed()
