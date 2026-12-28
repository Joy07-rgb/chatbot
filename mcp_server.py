"""KYAU Helpdesk MCP server (Model Context Protocol over stdio, JSON-RPC 2.0).
  python3 mcp_server.py --role student   tools safe for students (used by the website)
  python3 mcp_server.py --role staff     adds ticket management (used by Claude Desktop)
"""
import json, sys, time
import campus, db, documents, search
ROLE = "staff" if "staff" in sys.argv else "student"
CLIENT = "unknown"
CAVEAT = "Figures are from the 2021-2022 prospectus, which does not say if the amount covers the whole programme. Confirm with the accounts office."
def S(**props): return {"type":"object","properties":{k:v for k,v in props.items()},"required":[k for k,v in props.items() if not v.pop("optional",0)]}
def T(d, **k): return dict({"type":"string","description":d}, **k)
def search_knowledge(query):
    kb = search.search(db.rows("SELECT * FROM kb"), query); docs = search.search(documents.entries(), query)
    for d in docs: d["title"] = d["source"]
    exact = campus.lookup(query)
    return ([exact] if exact else []) + [{k:e.get(k,"") for k in ("title","category","en","bn","source","added","score","confidence")} for e in kb + docs]
def list_request_forms():
    return [{"form":s["name"],"office":s["office"],"fields":db.fields(s)} for s in db.rows("SELECT * FROM services ORDER BY id")]
def prepare_request(form, details):
    """Checks a request form. It never submits: the student confirms with a button."""
    all_ = db.rows("SELECT * FROM services"); s = next((x for x in all_ if x["name"].lower()==str(form).strip().lower()),None)
    if not s: raise ValueError("No such form. Forms: " + "; ".join(x["name"] for x in all_))
    given = {str(d.get("field","")).strip().rstrip("*").lower():str(d.get("value","")).strip() for d in details if isinstance(d,dict)}
    fs = [dict(f, value=given.get(f["name"].lower(),"")[:300]) for f in db.fields(s)]; missing = [f["name"] for f in fs if f["required"] and not f["value"]]
    return {"form":s["name"],"office":s["office"],"fields":fs,"missing":missing,"status":"missing details" if missing else "ready for the student to review and press Submit"}
def get_program(name):
    allp = db.rows("SELECT * FROM programs"); p = next((x for x in allp if str(name).strip().lower() in (x["code"].lower(),x["name"].lower())),None) or search.find_program(allp, name)
    if not p: raise ValueError("No programme matched. Known codes: " + ", ".join(r["code"] for r in db.rows("SELECT code FROM programs")))
    p.pop("aliases"); p["note"] = CAVEAT; return p
def calculate_fee(program, waiver_percent=0):
    p, w = get_program(program), float(waiver_percent)
    if not 0 <= w <= 100: raise ValueError("waiver_percent must be from 0 to 100.")
    return {"program":p["name"],"tuition_bdt":p["tuition"],"waiver_percent":w,"after_waiver_bdt":round(p["tuition"]*(1-w/100)),"note":CAVEAT}
def create_ticket(name, email, subject, message, category="Other", student_id=""):
    ref = db.create_ticket(name, email, category, subject, message, student_id); return {"ref":ref,"status":"open"}
def check_ticket(ref, email):
    t = db.ticket(ref)
    if not t or t["email"] != email.strip().lower(): raise ValueError("No ticket matches that reference and email.")
    return {k:t[k] for k in ("ref","subject","status","category","body","messages")}
def list_tickets(status=""):
    q = "SELECT ref,name,category,subject,status,priority FROM tickets"
    return db.rows(q+" WHERE status=? ORDER BY updated DESC LIMIT 50", status) if status else db.rows(q+" ORDER BY updated DESC LIMIT 50")
def read_ticket(ref):
    t = db.ticket(ref, True)
    if not t: raise ValueError("No ticket with that reference.")
    return t
def reply_ticket(ref, message): db.add_message(ref, "Helpdesk (via Claude)", "reply", message); return {"ok":True}
def set_ticket_status(ref, status):
    if status not in db.STATUSES: raise ValueError("Status must be one of " + ", ".join(db.STATUSES))
    read_ticket(ref); db.run("UPDATE tickets SET status=?,updated=? WHERE ref=?", status, time.time(), ref.upper()); return {"ok":True}
def add_knowledge(title, category, answer, source="Helpdesk staff"):
    return {"id": db.run("INSERT INTO kb(category,title,keywords,en,bn,source,updated) VALUES(?,?,?,?,?,?,?)", category, title, "", answer, "", source, time.time())}
def helpdesk_stats():
    return {"tickets":{r["status"]:r["n"] for r in db.rows("SELECT status,count(*) n FROM tickets GROUP BY status")},
            "questions_asked":db.one("SELECT count(*) n FROM chats WHERE role='user'")["n"],
            "unanswered":db.rows("SELECT question,times FROM unanswered ORDER BY times DESC LIMIT 10")}
TOOLS = [ # function, staff only, description, input schema
 (search_knowledge,0,"Search the university knowledge base (admission, fees, waivers, hostel, library, contacts, and for the CSE department: class routine by batch, teacher, course or day, teachers, courses, exams and student numbers). Works in English and Bangla.",S(query=T("The question or key words"))),
 (get_program,0,"Credits, duration and tuition for one degree programme.",S(name=T("Programme name or code, such as CSE or BBA"))),
 (calculate_fee,0,"Tuition after a waiver percentage.",S(program=T("Programme name or code"),waiver_percent={"type":"number","description":"0 to 100","optional":1})),
 (create_ticket,0,"Open a support ticket for a human to answer. Use only when the student asks for it and has given the details.",S(name=T("Full name"),email=T("Email"),subject=T("Short subject"),message=T("The problem"),category=T("Category",enum=db.CATEGORIES,optional=1),student_id=T("Student ID",optional=1))),
 (check_ticket,0,"Status and replies of a ticket. Needs its reference and the email used.",S(ref=T("Such as KY-AB12CD"),email=T("Email on the ticket"))),
 (list_request_forms,0,"The official request forms (transcript, ID card and so on) with the details each one needs.",S()),
 (prepare_request,0,"Fill in a request form for the student. Call it once you have the details. It does not submit: the student reviews the form and presses Submit.",S(form=T("Exact form name"),details={"type":"array","description":"One item per form field you know","items":{"type":"object","properties":{"field":T("Field name exactly as on the form"),"value":T("The student's answer")},"required":["field","value"]}})),
 (list_tickets,1,"List support tickets, newest first.",S(status=T("Filter",enum=db.STATUSES,optional=1))),
 (read_ticket,1,"Read one ticket in full, internal notes included.",S(ref=T("Ticket reference"))),
 (reply_ticket,1,"Send a reply the student will see on their ticket.",S(ref=T("Ticket reference"),message=T("Reply text"))),
 (set_ticket_status,1,"Change a ticket's status.",S(ref=T("Ticket reference"),status=T("New status",enum=db.STATUSES))),
 (add_knowledge,1,"Add an answer to the knowledge base so the chatbot can use it.",S(title=T("Title"),category=T("Category"),answer=T("Answer text"),source=T("Where the fact comes from",optional=1))),
 (helpdesk_stats,1,"Ticket counts, questions asked and what the chatbot could not answer.",S()),
]
ALLOWED = {f.__name__:(f,d,s) for f,staff,d,s in TOOLS if ROLE=="staff" or not staff}
def call(params):
    name, args, start, ok = params.get("name"), params.get("arguments") or {}, time.time(), 1
    try:
        if name not in ALLOWED: raise ValueError("Unknown tool, or not allowed for this role: %s" % name)
        out = json.dumps(ALLOWED[name][0](**args), ensure_ascii=False)
    except (ValueError, TypeError) as e: out, ok = str(e), 0
    shown = {k:("(hidden)" if k in ("email","message","name","student_id","details") and name!="get_program" else v) for k,v in args.items()}
    db.run("INSERT INTO mcp_log(client,role,tool,args,ok,ms,created) VALUES(?,?,?,?,?,?,?)", CLIENT, ROLE, str(name), json.dumps(shown,ensure_ascii=False)[:400], ok, (time.time()-start)*1000, time.time())
    return {"content":[{"type":"text","text":out}],"isError":not ok}
def handle(m):
    global CLIENT
    meth, p = m.get("method"), m.get("params") or {}
    if meth == "initialize":
        CLIENT = (p.get("clientInfo") or {}).get("name","unknown"); v = p.get("protocolVersion")
        return {"protocolVersion": v if v in ("2024-11-05","2025-03-26","2025-06-18") else "2025-06-18","capabilities":{"tools":{}},"serverInfo":{"name":"kyau-helpdesk","version":"1.0.0"}}
    if meth == "ping": return {}
    if meth == "tools/list": return {"tools":[{"name":n,"description":d,"inputSchema":s} for n,(f,d,s) in ALLOWED.items()]}
    if meth == "tools/call": return call(p)
    raise LookupError(meth)
def main():
    sys.stdin.reconfigure(encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8"); db.init()
    for line in sys.stdin:
        if not line.strip(): continue
        rid = None
        try:
            m = json.loads(line); rid = m.get("id")
            if rid is None: continue
            r = {"result":handle(m)}
        except json.JSONDecodeError: r = {"error":{"code":-32700,"message":"Parse error"}}
        except LookupError as e: r = {"error":{"code":-32601,"message":"Method not found: %s" % e}}
        except Exception as e: r = {"error":{"code":-32603,"message":str(e)}}
        sys.stdout.write(json.dumps(dict({"jsonrpc":"2.0","id":rid}, **r), ensure_ascii=False)+"\n"); sys.stdout.flush()
if __name__ == "__main__": main()
