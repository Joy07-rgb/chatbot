"""KYAU AI Helpdesk web server. Run:  python3 app.py   then open http://localhost:8000"""
import base64, binascii, html, itertools, json, mimetypes, os, re, secrets, socket, sys, threading, time, webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import accuracy, agent, db, documents, insights, search
STATIC = os.path.join(db.HERE,"static"); FAILS = {}; ROUTES = {}; VOICES = ["Kore","Aoede","Leda","Zephyr","Puck","Charon","Orus","Sulafat"]
class Err(Exception):
    def __init__(self, msg, code=400): super().__init__(msg); self.code = code
HITS = {}; HITS_LOCK = threading.Lock()
def limit(name, who, most, seconds, msg):
    """Online only: a fair share for everyone, so one visitor cannot use up the free AI limit."""
    if not db.ONLINE: return
    now = time.time()
    with HITS_LOCK:
        if len(HITS) > 20000: HITS.clear()
        t = HITS[(name,who)] = [x for x in HITS.get((name,who),[]) if x > now-seconds]
        if len(t) >= most: raise Err(msg,429)
        t.append(now)
def visitor(h):
    """The host's proxy adds the real address last, so earlier entries (which a visitor can fake) are ignored."""
    f = h.headers.get("X-Forwarded-For","") if db.ONLINE else ""
    return h.headers.get("X-Real-IP","").strip() or f.split(",")[-1].strip() or h.client_address[0] if db.ONLINE else h.client_address[0]
def route(path, who="any"):
    def d(f): ROUTES[path] = (f, who); return f
    return d
def pub(u): return u and {k:u[k] for k in ("id","role","student_id","name","email","dept")}
def claim(b, u):
    """Keep the guest's open chat when they sign in."""
    if u["role"] == "student" and len(str(b.get("conv",""))) >= 16: db.run("UPDATE chats SET user_id=? WHERE conv=? AND user_id IS NULL", u["id"], str(b["conv"]))
def login_cookie(h, u):
    tok = secrets.token_urlsafe(32); db.run("INSERT INTO sessions VALUES(?,?,?)", tok, u["id"], time.time()+7*86400)
    h.cookie = "session=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800%s" % (tok, "; Secure" if db.ONLINE else "")
@route("me")
def me(h,u,b): return {"user":pub(u),"ai":agent.ai_ready(),"categories":db.CATEGORIES}
@route("login")
def login(h,u,b):
    k = visitor(h); FAILS[k] = [t for t in FAILS.get(k,[]) if t > time.time()-300]
    if len(FAILS[k]) >= 8: raise Err("Too many tries. Wait 5 minutes.",429)
    i = str(b.get("id","")).strip().lower(); x = db.one("SELECT * FROM users WHERE lower(student_id)=? OR lower(email)=?", i, i)
    if not x or not db.check_pw(str(b.get("password","")), x["pw"]): FAILS[k].append(time.time()); raise Err("That ID or password is not right.",401)
    login_cookie(h,x); claim(b,x); return {"user":pub(x)}
@route("register")
def register(h,u,b):
    limit("register",visitor(h),5,3600,"Too many new accounts from here. Try again later.")
    v = {k:str(b.get(k,"")).strip()[:100] for k in ("student_id","name","email","dept")}; pw = str(b.get("password",""))
    if not all((v["student_id"],v["name"],v["dept"])) or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v["email"]): raise Err("Fill in every field with a valid email.")
    if len(pw) < 6: raise Err("Use a password of at least 6 characters.")
    if db.one("SELECT 1 x FROM users WHERE lower(student_id)=? OR email=?", v["student_id"].lower(), v["email"].lower()): raise Err("That ID or email already has an account.")
    i = db.run("INSERT INTO users(role,student_id,name,email,dept,pw,created) VALUES('student',?,?,?,?,?,?)", v["student_id"],v["name"],v["email"].lower(),v["dept"],db.hash_pw(pw),time.time())
    x = db.one("SELECT * FROM users WHERE id=?", i); login_cookie(h,x); claim(b,x); return {"user":pub(x)}
@route("logout")
def logout(h,u,b):
    db.run("DELETE FROM sessions WHERE token=?", h.token); h.cookie = "session=; Path=/; Max-Age=0"; return {}
@route("chat")
def chat(h,u,b):
    q, conv = str(b.get("message","")).strip()[:2000], str(b.get("conv",""))[:64]
    if not q or len(conv) < 16: raise Err("Type a question first.")
    limit("chat",visitor(h),8,60,"That was quick! Wait a minute, then ask again."); limit("chatday",visitor(h),120,86400,"You have reached today's question limit. Please come back tomorrow.")
    own = db.one("SELECT user_id FROM chats WHERE conv=?", conv); uid = u["id"] if u else None
    if own and own["user_id"] != uid: raise Err("Start a new chat.",403)
    hist = [{"role":r["role"],"content":r["text"]} for r in reversed(db.rows("SELECT role,text FROM chats WHERE conv=? ORDER BY id DESC LIMIT 10", conv))]
    r = agent.answer(q, hist, u if u and u["role"]=="student" else None, bool(b.get("voice"))); now = time.time()
    db.run("INSERT INTO chats(conv,user_id,role,text,mode,created) VALUES(?,?,'user',?,'',?)", conv, uid, q, now)
    r["id"] = db.run("INSERT INTO chats(conv,user_id,role,text,mode,created) VALUES(?,?,'assistant',?,?,?)", conv, uid, r["text"], r["mode"], now)
    if r["draft"]:
        r["draft"]["id"] = secrets.token_urlsafe(16); db.run("DELETE FROM drafts WHERE conv=? AND ref IS NULL", conv)
        db.run("INSERT INTO drafts(id,conv,service,created) VALUES(?,?,?,?)", r["draft"]["id"], conv, r["draft"]["form"], now)
    if not r["sure"]: db.run("INSERT INTO unanswered(question,times,created) VALUES(?,1,?) ON CONFLICT(question) DO UPDATE SET times=times+1,created=excluded.created", q[:300], now)
    return r
@route("request/submit","student")
def request_submit(h,u,b):
    d = db.one("SELECT * FROM drafts WHERE id=? AND conv=?", str(b.get("id")), str(b.get("conv"))); own = db.one("SELECT user_id FROM chats WHERE conv=?", str(b.get("conv")))
    if not d or not own or own["user_id"] != u["id"]: raise Err("This form has expired. Ask for it again.",404)
    if d["ref"]: raise Err("This request was already submitted as %s." % d["ref"])
    given = b.get("details") if isinstance(b.get("details"),dict) else {}
    try: r = agent.MCP.call("prepare_request",{"form":d["service"],"details":[{"field":k,"value":v} for k,v in given.items()]})
    except ValueError as e: raise Err(str(e))
    if r["missing"]: raise Err("Please fill in: "+", ".join(r["missing"]))
    body = "\n".join("%s: %s" % (f["name"],f["value"] or "-") for f in r["fields"]); s = db.one("SELECT * FROM services WHERE name=?", d["service"])
    if not db.claim_draft(d["id"]): raise Err("This request was already submitted.")
    ref = db.create_ticket(u["name"],u["email"],s["category"],"Request: "+s["name"],body,u["student_id"],office=s["office"])
    db.run("UPDATE drafts SET ref=?,details=? WHERE id=?", ref, body, d["id"]); return {"ref":ref,"office":s["office"]}
@route("speak")
def speak(h,u,b):
    limit("speak",visitor(h),40,86400,"The voice limit for today is used up.")
    m = db.one("SELECT id,text,user_id FROM chats WHERE id=? AND conv=? AND role='assistant'", b.get("id"), str(b.get("conv")))
    if not m or m["user_id"] != (u["id"] if u else None): raise Err("No such message.",404)
    parts = agent.speak((db.PATH,m["id"],m["text"]), m["text"])
    try: first = next(parts)
    except RuntimeError as e: raise Err(str(e),502)
    h.stream(itertools.chain([first],parts))
FILLERS = {"en":["Okay, let me check that.","Sure, one moment."],"bn":["আচ্ছা, একটু দেখছি।","ঠিক আছে, এক মুহূর্ত।"]}
@route("filler")
def filler(h,u,b):
    """Short phrases in the same voice, made once and kept, that play at once while the answer is prepared."""
    lang, n = ("bn" if b.get("lang")=="bn" else "en"), int(bool(b.get("n"))); k = "filler:%s:%s:%d" % (db.setting("ai_voice") or "Kore",lang,n); have = db.setting(k)
    if not have:
        try: have = base64.b64encode(b"".join(agent.speak((db.PATH,k),FILLERS[lang][n]))).decode()
        except RuntimeError as e: raise Err(str(e),502)
        db.set_setting(k,have)
    return {"audio":have}
@route("rate")
def rate(h,u,b):
    db.run("UPDATE chats SET rating=? WHERE id=? AND conv=? AND role='assistant'", 1 if b.get("up") else -1, b.get("id"), str(b.get("conv"))); return {}
@route("history","student")
def history(h,u,b): return {"chats":db.rows("SELECT conv,min(id) i,max(created) at,max(coalesce(pinned,0)) pinned,(SELECT text FROM chats c2 WHERE c2.conv=c.conv ORDER BY id LIMIT 1) title FROM chats c WHERE user_id=? GROUP BY conv ORDER BY pinned DESC, at DESC LIMIT 30", u["id"])}
@route("chat/pin","student")
def chat_pin(h,u,b):
    """Keep one of the student's own chats at the top of the list, or let it go."""
    conv = str(b.get("conv",""))
    if not db.one("SELECT 1 x FROM chats WHERE conv=? AND user_id=?", conv, u["id"]): raise Err("No such chat.",404)
    db.run("UPDATE chats SET pinned=? WHERE conv=? AND user_id=?", 1 if b.get("pin") else 0, conv, u["id"]); return {}
@route("chat/delete","student")
def chat_delete(h,u,b):
    """Remove one of the student's own chats for good. Tickets and submitted requests stay."""
    conv = str(b.get("conv",""))
    if not db.one("SELECT 1 x FROM chats WHERE conv=? AND user_id=?", conv, u["id"]): raise Err("No such chat.",404)
    db.run("DELETE FROM chats WHERE conv=? AND user_id=?", conv, u["id"]); db.run("DELETE FROM drafts WHERE conv=?", conv); return {}
@route("conversation","student")
def conversation(h,u,b): return {"messages":db.rows("SELECT id,role,text FROM chats WHERE conv=? AND user_id=? ORDER BY id", str(b.get("conv")), u["id"])}
@route("ticket/new")
def ticket_new(h,u,b):
    limit("ticket",visitor(h),6,3600,"Too many tickets from here. Try again later.")
    s = u if u and u["role"]=="student" else None
    try: return agent.MCP.call("create_ticket",{"name":s["name"] if s else b.get("name",""),"email":s["email"] if s else b.get("email",""),"student_id":s["student_id"] if s else "","category":b.get("category","Other"),"subject":b.get("subject",""),"message":b.get("message","")})
    except ValueError as e: raise Err(str(e))
@route("ticket/check")
def ticket_check(h,u,b):
    limit("check",visitor(h),40,600,"Too many tries. Wait a few minutes.")
    try: return agent.MCP.call("check_ticket",{"ref":str(b.get("ref","")),"email":u["email"] if u and u["role"]=="student" else str(b.get("email",""))})
    except ValueError as e: raise Err(str(e),404)
@route("ticket/reply")
def ticket_reply(h,u,b):
    t = ticket_check(h,u,b)
    try: db.add_message(t["ref"], u["name"] if u else "Student", "student", str(b.get("message","")))
    except ValueError as e: raise Err(str(e))
    return ticket_check(h,u,b)
@route("mytickets","student")
def mytickets(h,u,b): return {"tickets":db.rows("SELECT ref,subject,status,category,updated FROM tickets WHERE email=? ORDER BY updated DESC", u["email"])}
# ---- staff ----
@route("admin/overview","staff")
def overview(h,u,b):
    c = lambda q,*a: db.one(q,*a)["n"]; mid = time.mktime(time.localtime()[:3]+(0,)*3+(0,0,-1)); days = []
    for d in range(6,-1,-1):
        a = mid-d*86400; days.append({"day":time.strftime("%a",time.localtime(a+3600)),"n":c("SELECT count(*) n FROM chats WHERE role='user' AND created>=? AND created<?",a,a+86400)})
    return {"open":c("SELECT count(*) n FROM tickets WHERE status='open'"),"progress":c("SELECT count(*) n FROM tickets WHERE status='in_progress'"),"resolved":c("SELECT count(*) n FROM tickets WHERE status='resolved'"),
      "questions":c("SELECT count(*) n FROM chats WHERE role='user'"),"unanswered":c("SELECT count(*) n FROM unanswered"),"up":c("SELECT count(*) n FROM chats WHERE rating=1"),"down":c("SELECT count(*) n FROM chats WHERE rating=-1"),"mcp":c("SELECT count(*) n FROM mcp_log"),
      "cats":db.rows("SELECT category,count(*) n FROM tickets GROUP BY category ORDER BY n DESC"),"days":days,"urgent":db.rows("SELECT ref,name,subject,priority,created FROM tickets WHERE status='open' ORDER BY priority='high' DESC,created LIMIT 5"),"sample":c("SELECT count(*) n FROM tickets WHERE sample=1")}
@route("admin/tickets","staff")
def a_tickets(h,u,b): return {"tickets":db.rows("SELECT ref,name,email,student_id,category,subject,status,priority,sample,updated,office FROM tickets ORDER BY updated DESC")}
@route("admin/ticket","staff")
def a_ticket(h,u,b):
    ref = str(b.get("ref","")); t = db.ticket(ref,True)
    if not t: raise Err("No such ticket.",404)
    if b.get("status") in db.STATUSES: db.run("UPDATE tickets SET status=?,updated=? WHERE ref=?", b["status"], time.time(), ref)
    if b.get("priority") in ("low","normal","high"): db.run("UPDATE tickets SET priority=? WHERE ref=?", b["priority"], ref)
    if b.get("message"): db.add_message(ref,u["name"],"note" if b.get("note") else "reply",str(b["message"]))
    return db.ticket(ref,True)
@route("admin/draft","staff")
def a_draft(h,u,b):
    t = db.ticket(str(b.get("ref","")),True)
    if not t: raise Err("No such ticket.",404)
    hits = agent.MCP.call("search_knowledge",{"query":t["subject"]+" "+t["body"]})
    if not agent.ai_ready():
        if hits and hits[0]["confidence"] >= .3: return {"text":"Hello %s,\n\n%s\n\n%s, KYAU Helpdesk" % (t["name"], hits[0]["en"].replace("**",""), agent.bot_name())}
        raise Err("Nothing in the knowledge base fits. Connect an AI model in Settings for full drafts.")
    try: return {"text":agent.llm([{"role":"system","content":"Draft a short, kind plain-text reply from the KYAU helpdesk to this student ticket. Use only these facts for university matters and leave [blanks] for anything unknown:\n"+"\n".join(x["en"] for x in hits)},{"role":"user","content":"%s: %s\n%s" % (t["name"],t["subject"],t["body"])}])["content"].strip()}
    except RuntimeError as e: raise Err("AI is unavailable: %s" % e, 502)
@route("admin/learn","staff")
def a_learn(h,u,b):
    """After a ticket reply: prepare a general answer without personal details. Only what staff then approve is saved for everyone."""
    if b.get("save"):
        s = {k:str(b["save"].get(k,"") or "").strip() for k in ("title","en","bn")}; src = "Helpdesk answer, "+time.strftime("%d %b %Y")
        if not s["title"] or not s["en"]: raise Err("A question and an English answer are needed.")
        old = db.one("SELECT id FROM kb WHERE lower(title)=lower(?) AND category='Helpdesk'", s["title"])
        if old: db.run("UPDATE kb SET en=?,bn=?,source=?,updated=? WHERE id=?", s["en"], s["bn"], src, time.time(), old["id"])
        else: db.run("INSERT INTO kb(category,title,keywords,en,bn,source,updated) VALUES('Helpdesk',?,'',?,?,?,?)", s["title"], s["en"], s["bn"], src, time.time())
        known = set(search.tokens(s["title"]))
        for x in db.rows("SELECT id,question FROM unanswered"):
            w = set(search.tokens(x["question"]))
            if w and w <= known: db.run("DELETE FROM unanswered WHERE id=?", x["id"])
        return {"ok":True}
    t = db.ticket(str(b.get("ref","")),True)
    if not t: raise Err("No such ticket.",404)
    q, a = t["subject"], str(b.get("text",""))[:4000]
    for w in sorted({t["name"],*[p for p in t["name"].split() if len(p) > 2]},key=len,reverse=True): a = re.sub(r"\b%s\b" % re.escape(w),"",a,flags=re.I)
    a = re.sub(r"^\s*(?:hello|hi|dear|assalamu alaikum)\b[^\n,.!]{0,40}[,.!]?\s*","",a,flags=re.I); a = re.sub(r"\n+[^\n]{0,40}KYAU Helpdesk\s*$","",a).strip()
    if agent.ai_ready():
        try:
            m = agent.llm([{"role":"system","content":'A student asked the KYAU helpdesk something and staff replied. Turn it into one general question and answer that any student can use. Use only what the staff reply says, add nothing, and remove every name, ID, phone number, email and personal detail of the student. Reply with only JSON: {"question":"short question in English","en":"answer in English","bn":"the same answer in simple Bangla"}'},{"role":"user","content":"Subject: %s\nStudent: %s\nStaff reply: %s" % (t["subject"],t["body"],a)}])["content"]
            j = json.loads(re.search(r"\{.*\}",m,re.S)[0]); return {"title":str(j["question"])[:160],"en":str(j["en"]),"bn":str(j.get("bn") or "")}
        except (RuntimeError,ValueError,TypeError,KeyError): pass # without the AI, staff edit their own words
    return {"title":q,"en":a,"bn":""}
@route("admin/contacts","staff")
def a_contacts(h,u,b):
    if b.get("email"):
        e = str(b["email"])
        if b.get("note"): db.run("INSERT INTO contact_notes(email,body,created) VALUES(?,?,?)", e, str(b["note"])[:2000], time.time())
        return {"tickets":db.rows("SELECT ref,subject,status,created FROM tickets WHERE email=? ORDER BY created DESC",e),"notes":db.rows("SELECT body,created FROM contact_notes WHERE email=? ORDER BY id DESC",e)}
    out = {x["email"]:dict(x,tickets=0,account=True) for x in db.rows("SELECT name,email,student_id,dept,created last FROM users WHERE role='student'")}
    for t in db.rows("SELECT name,email,student_id,updated FROM tickets ORDER BY updated"):
        x = out.setdefault(t["email"],{"name":t["name"],"email":t["email"],"student_id":t["student_id"],"dept":"","tickets":0,"account":False,"last":0}); x["tickets"] += 1; x["last"] = max(x["last"],t["updated"])
    return {"contacts":sorted(out.values(), key=lambda x:-x["last"])}
@route("admin/kb","staff")
def a_kb(h,u,b):
    if b.get("delete"): db.run("DELETE FROM kb WHERE id=?", b["delete"])
    if b.get("save"):
        s = {k:str(b["save"].get(k,"") or "").strip() for k in ("category","title","keywords","en","bn","source")}
        if not s["title"] or not s["en"]: raise Err("A title and an English answer are needed.")
        if b["save"].get("id"): db.run("UPDATE kb SET category=?,title=?,keywords=?,en=?,bn=?,source=?,updated=? WHERE id=?", *s.values(), time.time(), b["save"]["id"])
        else: db.run("INSERT INTO kb(category,title,keywords,en,bn,source,updated) VALUES(?,?,?,?,?,?,?)", *s.values(), time.time())
        if b.get("gap"): db.run("DELETE FROM unanswered WHERE id=?", b["gap"])
    return {"kb":db.rows("SELECT * FROM kb ORDER BY category,title")}
@route("admin/gaps","staff")
def a_gaps(h,u,b):
    if b.get("dismiss"): db.run("DELETE FROM unanswered WHERE id=?", b["dismiss"])
    return {"gaps":db.rows("SELECT * FROM unanswered ORDER BY times DESC,created DESC")}
@route("admin/docs","staff")
def a_docs(h,u,b):
    out = {}
    if b.get("delete"): documents.remove(b["delete"])
    if b.get("data"):
        try: out["added"] = documents.add(str(b.get("name","")), base64.b64decode(b["data"],validate=True))
        except binascii.Error: raise Err("The upload was damaged. Try again.")
        except ValueError as e: raise Err(str(e))
    out["docs"] = db.rows("SELECT d.*,(SELECT count(*) FROM chunks WHERE doc_id=d.id) parts FROM docs d ORDER BY created DESC")
    if b.get("read"): out["chunks"] = db.rows("SELECT page,text FROM chunks WHERE doc_id=? ORDER BY id LIMIT 60", b["read"])
    return out
@route("admin/photo","staff")
def a_photo(h,u,b):
    """Read a photo of a notice. Nothing is saved here: staff check the text, then add it as a document."""
    img = str(b.get("image",""))
    if not re.fullmatch(r"data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+", img): raise Err("Choose a JPG or PNG photo.")
    try: return {"text":agent.read_photo(img)}
    except RuntimeError as e: raise Err(str(e)+".",502)
@route("admin/needs","staff")
def a_needs(h,u,b): return insights.report({7:7,30:30}.get(b.get("days"),0))
@route("admin/forms","staff")
def a_forms(h,u,b):
    if b.get("delete"): db.run("DELETE FROM services WHERE id=?", b["delete"])
    if b.get("save"):
        s = {k:str(b["save"].get(k,"") or "").strip() for k in ("name","office","category","words","fields")}
        if not s["name"] or not s["office"] or not db.fields(s): raise Err("A name, an office and at least one field are needed.")
        if s["category"] not in db.CATEGORIES: s["category"] = "Other"
        same = db.one("SELECT id FROM services WHERE lower(name)=lower(?)", s["name"])
        if same and same["id"] != b["save"].get("id"): raise Err("A form with that name exists.")
        if b["save"].get("id"): db.run("UPDATE services SET name=?,office=?,category=?,words=?,fields=? WHERE id=?", *s.values(), b["save"]["id"])
        else: db.run("INSERT INTO services(name,office,category,words,fields) VALUES(?,?,?,?,?)", *s.values())
    return {"forms":db.rows("SELECT * FROM services ORDER BY id"),"categories":db.CATEGORIES}
@route("admin/accuracy","staff")
def a_accuracy(h,u,b):
    try:
        if b.get("start"): accuracy.start(b["start"]=="basic", bool(b.get("quick")))
    except ValueError as e: raise Err(str(e))
    if b.get("stop"): accuracy.STOP.set()
    if b.get("mark"): db.run("UPDATE eval_results SET ok=?,reviewed=1 WHERE id=?", int(bool(b.get("ok"))), b["mark"])
    return accuracy.report()
@route("admin/mcp","staff")
def a_mcp(h,u,b): return {"log":db.rows("SELECT * FROM mcp_log ORDER BY id DESC LIMIT 60"),"tools":agent.MCP.tools()}
@route("admin/settings","staff")
def a_settings(h,u,b):
    if b.get("save"):
        s = b["save"]
        if s.get("provider") not in ("off","gemini","ollama","custom"): raise Err("Choose a provider.")
        if s.get("base") and not re.match(r"https?://", s["base"]): raise Err("The address must start with http.")
        if s["provider"] != db.setting("ai_provider"): db.set_setting("ai_key","")
        db.set_setting("ai_provider",s["provider"]); db.set_setting("ai_base",s.get("base","").strip() if s["provider"]=="custom" else ""); db.set_setting("ai_model",s.get("model","").strip()); db.set_setting("ai_voice",s["voice"] if s.get("voice") in VOICES else "Kore"); agent.TTS_CACHE.clear()
        if s.get("key","").strip(): db.set_setting("ai_key",s["key"].strip())
    if "name" in b:
        n = re.sub(r"\s+"," ",str(b["name"])).strip()[:24]
        if not n or re.search(r"[<>{}\[\]]", n): raise Err("Type a name of up to 24 letters.")
        db.set_setting("app_name",n)
    if b.get("password"):
        if len(str(b["password"])) < 6: raise Err("Use at least 6 characters.")
        db.run("UPDATE users SET pw=? WHERE id=?", db.hash_pw(str(b["password"])), u["id"])
    c = agent.ai_config(); c["key"] = bool(c["key"]); c["presets"] = agent.PRESETS; c["voices"] = VOICES; c["name"] = agent.bot_name(); c["voice"] = db.setting("ai_voice") or "Kore"; return c
@route("admin/test","staff")
def a_test(h,u,b):
    if not agent.ai_ready(): raise Err("Save a provider and key first.")
    try: return {"text":(agent.llm([{"role":"user","content":"Say hello to a KYAU student in one short sentence."}]).get("content") or "").strip()}
    except RuntimeError as e: raise Err("Not connected: %s" % e, 502)
@route("admin/reset","staff")
def a_reset(h,u,b):
    if db.ONLINE: raise Err("Reset is switched off on the public website.")
    db.reset(); return {}
class H(BaseHTTPRequestHandler):
    server_version = "KYAUHelpdesk"
    def log_message(self,*a): pass
    def reply(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code); self.send_header("Content-Type",ctype); self.send_header("Content-Length",str(len(body))); self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff"); self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        if getattr(self,"cookie",None): self.send_header("Set-Cookie",self.cookie)
        self.end_headers(); self.wfile.write(body)
    def stream(self, parts):
        """Send audio as it arrives. The closed connection marks the end."""
        self.close_connection = True; self.send_response(200); self.send_header("Content-Type","audio/l16"); self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff"); self.end_headers()
        try:
            for p in parts: self.wfile.write(p); self.wfile.flush()
        except OSError: pass
        except RuntimeError as e: print("Voice:",e,file=sys.stderr)
        finally: getattr(parts,"close",lambda:0)()
    def do_GET(self):
        p = self.path.split("?")[0]; p = {"/":"/index.html","/admin":"/admin.html"}.get(p,p); f = os.path.realpath(os.path.join(STATIC,p.lstrip("/")))
        if not f.startswith(os.path.realpath(STATIC)+os.sep) or not os.path.isfile(f): return self.reply(404,b"Not found","text/plain")
        with open(f,"rb") as fh: page = fh.read()
        if f.endswith(".html"): page = page.replace(b"{{NAME}}",html.escape(agent.bot_name()).encode())
        self.reply(200, page, {".js":"text/javascript",".woff2":"font/woff2"}.get(os.path.splitext(f)[1]) or mimetypes.guess_type(f)[0] or "application/octet-stream")
    def do_POST(self):
        self.cookie = None
        try:
            n = int(self.headers.get("Content-Length") or 0); raw = self.rfile.read(n) if n <= 200_000 else None
            if "application/json" not in self.headers.get("Content-Type",""): raise Err("Send JSON.",415)
            f, who = ROUTES.get(self.path[5:] if self.path.startswith("/api/") else "",(None,None))
            if not f: raise Err("Not found.",404)
            m = SimpleCookie(self.headers.get("Cookie","")).get("session"); self.token = m.value if m else ""
            u = db.one("SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?", self.token, time.time()) if self.token else None
            if who != "any" and (not u or u["role"] != who): raise Err("Please sign in.",401)
            if raw is None: # only signed-in staff may send large bodies, for documents
                if f not in (a_docs,a_photo) or n > 28_000_000: raise Err("Too large. Files can be up to 20 MB.",413)
                raw = self.rfile.read(n)
            b = json.loads(raw or b"{}")
            if not isinstance(b,dict): raise Err("Send a JSON object.")
            out = f(self,u,b)
            if out is not None: self.reply(200, json.dumps(out,ensure_ascii=False).encode())
        except Err as e: self.reply(e.code, json.dumps({"error":str(e)}).encode())
        except json.JSONDecodeError: self.reply(400,b'{"error":"Bad JSON."}')
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e: print("Error:",repr(e),file=sys.stderr); self.reply(500,b'{"error":"Something went wrong on the server."}')
def watch():
    """Restart by itself when the program files are updated."""
    def stamp(): return {f:os.stat(os.path.join(db.HERE,f)).st_mtime for f in os.listdir(db.HERE) if f.endswith(".py")}
    old = stamp()
    while True:
        time.sleep(2)
        try:
            new = stamp()
            if new == old: continue
            time.sleep(2)
            if stamp() != new: continue
            for f in new:
                with open(os.path.join(db.HERE,f),encoding="utf-8") as fh: compile(fh.read(),f,"exec")
        except (OSError, SyntaxError): continue
        print("  Files updated, restarting.",flush=True)
        if agent.MCP.p: agent.MCP.p.terminate()
        os.execv(sys.executable,[sys.executable,os.path.join(db.HERE,"app.py")]+[a for a in sys.argv[1:] if a!="--no-browser"]+["--no-browser"])
def main():
    db.CLEAN = True; db.init()
    if db.ONLINE: # the staff password comes only from the host's private settings; without one, nobody can sign in as staff
        pw = os.environ.get("STAFF_PASSWORD",""); ok = len(pw) >= 10; u = db.one("SELECT id,pw FROM users WHERE role='staff' AND student_id='admin'")
        if u and not (ok and db.check_pw(pw,u["pw"])): db.run("UPDATE users SET pw=? WHERE id=?",db.hash_pw(pw if ok else secrets.token_urlsafe(32)),u["id"]); db.run("DELETE FROM sessions WHERE user_id=?",u["id"])
        print("  Staff sign-in: "+("on" if ok else "off until STAFF_PASSWORD (10 or more characters) is set"),flush=True)
    lan = "--lan" in sys.argv or db.ONLINE
    if not db.ONLINE: threading.Thread(target=watch,daemon=True).start()
    port = int(os.environ.get("PORT",8000))
    for port in range(port,port+10):
        try: s = ThreadingHTTPServer(("0.0.0.0" if lan else "127.0.0.1",port),H); break
        except OSError: continue
    else: sys.exit("No free port.")
    url = "http://localhost:%d" % port
    print("\n  %s, the KYAU AI helpdesk, is running\n  Students:  %s\n  Staff CRM: %s/admin\n  AI model:  %s\n  Press Ctrl+C to stop\n" % (agent.bot_name(),url,url,"connected" if agent.ai_ready() else "not set up yet (Staff CRM > Settings)"),flush=True)
    if lan and not db.ONLINE:
        try:
            k = socket.socket(socket.AF_INET,socket.SOCK_DGRAM); k.connect(("10.255.255.255",1)); print("  Phones on the same Wi-Fi: http://%s:%d\n" % (k.getsockname()[0],port),flush=True)
        except OSError: pass
    if "--no-browser" not in sys.argv and not db.ONLINE: threading.Timer(.6,webbrowser.open,[url]).start()
    try: s.serve_forever()
    except KeyboardInterrupt: print("Stopped.")
if __name__ == "__main__": main()
