"""Automatic tests. Run:  python3 tests.py   (uses a temporary database and a stand-in AI service)"""
import json, os, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
os.environ["HELPDESK_DB"] = os.path.join(tempfile.mkdtemp(),"t.db")
import accuracy, agent, app, data, db, documents
db.init(); SEEN = []
class FakeAI(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); SEEN.append(b)
        if self.path=="/tts":
            self.send_response(200); self.end_headers(); assert b["stream"]
            for x in ("AAEC","AwQF"): self.wfile.write(b'event: step.delta\ndata: '+json.dumps({"event_type":"step.delta","delta":{"type":"audio","data":x}}).encode()+b"\n\n")
            self.wfile.write(b"event: done\ndata: [DONE]\n\n"); return
        if b["model"]=="stuck": self.send_response(503); self.end_headers(); return
        last = b["messages"][-1]
        if "boom" in str(last.get("content")): self.send_response(429); self.end_headers(); return
        if last["role"]=="user" and "waiver" in last["content"]: m = {"role":"assistant","content":None,"tool_calls":[{"id":"1","type":"function","function":{"name":"calculate_fee","arguments":'{"program":"CSE","waiver_percent":20}'}}]}
        elif last["role"]=="tool": m = {"role":"assistant","content":"Result "+last["content"]}
        elif "transcript" in last["content"]: m = {"role":"assistant","content":None,"tool_calls":[{"id":"1","type":"function","function":{"name":"prepare_request","arguments":json.dumps({"form":"Academic transcript","details":[{"field":x,"value":"v"} for x in ("Programme","Last semester completed","Number of copies","Purpose","Phone number")]})}}]}
        elif "citemark" in last["content"]: m = {"role":"assistant","content":"Fee is 5 [[1]]. Hall is near [[1]। Grid [[1, 2], [3, 4]] [[USED: 1]]"}
        elif "my testimonial" in last["content"]: m = {"role":"assistant","content":"What is the purpose?"}
        elif "shuttle" in last["content"]: m = {"role":"assistant","content":"At 7. [[USED: %s]]" % __import__("re").search(r"\[(\d+)\] bus.txt",b["messages"][0]["content"])[1]}
        else: m = {"role":"assistant","content":"No idea [[UNSURE]]" if "bus" in last["content"] else "Generated answer"}
        r = json.dumps({"choices":[{"message":m}]}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(r)
def serve(s): threading.Thread(target=s.serve_forever,daemon=True).start(); return "http://127.0.0.1:%d" % s.server_port
WEB, AI = serve(app.ThreadingHTTPServer(("127.0.0.1",0),app.H)), serve(HTTPServer(("127.0.0.1",0),FakeAI))
class Client:
    cookie = ""
    def __call__(self, path, **b):
        r = urllib.request.Request(WEB+"/api/"+path, json.dumps(b).encode(), {"Content-Type":"application/json","Cookie":self.cookie})
        try: x = urllib.request.urlopen(r)
        except urllib.error.HTTPError as e: return dict(json.load(e),code=e.code)
        if x.headers.get("Set-Cookie"): self.cookie = x.headers["Set-Cookie"].split(";")[0]
        return json.load(x) if "json" in x.headers["Content-Type"] else {"audio":x.read()}
C = "c"*32
class Tests(unittest.TestCase):
    def setUp(self): db.set_setting("ai_provider","off")
    def test_learn_from_ticket(self):
        import app
        r = app.ROUTES if hasattr(app,"ROUTES") else app.R; f = r["admin/learn"]; f = f if callable(f) else next(x for x in f if callable(x)); staff = {"name":"Staff","role":"staff"}
        ref = db.create_ticket("Rafi Hasan","rafi@example.com","Other","Gym opening time","When does the gym open?"); ref = ref if isinstance(ref,str) else ref["ref"]
        s = f(None,staff,{"ref":ref,"text":"Hello Rafi Hasan,\n\nThe gymnasium opens at 4 PM every day.\n\nUttor, KYAU Helpdesk"})
        self.assertEqual(s["en"],"The gymnasium opens at 4 PM every day."); self.assertFalse(agent.answer("When does the gym open?",[],None)["sure"])
        f(None,staff,{"save":s}); self.assertIn("4 PM",agent.answer("When does the gym open?",[],None)["text"])
        f(None,staff,{"save":dict(s,en="The gymnasium opens at 5 PM.")}); self.assertEqual(db.one("SELECT count(*) n FROM kb WHERE category='Helpdesk'")["n"],1)
        self.assertIn("5 PM",agent.answer("gym opening time",[],None)["text"]); db.run("DELETE FROM kb WHERE category='Helpdesk'")
    def test_pin_and_delete_chat(self):
        import app
        r = app.ROUTES if hasattr(app,"ROUTES") else app.R; g = lambda n: r[n] if callable(r[n]) else next(x for x in r[n] if callable(x)); me, other = {"id":9001}, {"id":9002}
        for i, c in enumerate(("p"*32,"q"*32)): db.run("INSERT INTO chats(conv,user_id,role,text,created) VALUES(?,9001,'user',?,?)", c, "chat "+c[0], 100+i)
        order = lambda: [x["conv"][0] for x in g("history")(None,me,{})["chats"]]
        self.assertEqual(order(),["q","p"]); g("chat/pin")(None,me,{"conv":"p"*32,"pin":True}); self.assertEqual(order(),["p","q"])
        for n in ("chat/pin","chat/delete"): self.assertRaises(Exception,g(n),None,other,{"conv":"p"*32}) # nobody can touch another student's chat
        g("chat/pin")(None,me,{"conv":"p"*32}); self.assertEqual(order(),["q","p"]); g("chat/delete")(None,me,{"conv":"q"*32}); self.assertEqual(order(),["p"]); g("chat/delete")(None,me,{"conv":"p"*32})
    def test_campus_data(self):
        import campus
        self.assertEqual([db.one("SELECT count(*) n FROM "+t)["n"] for t in ("teachers","batches","routine","courses","exams")],[23,8,143,71,41])
        for q, want in (("batch 18 class on Monday","CSE 0613-3107 Microprocessor"),("Raka miss class on sunday","21st batch, room 308"),("Who is the head of CSE?","Shamrat"),("how many students in CSE","277"),("22 batch koto jon student","68"),("courses for 23rd batch","21.75 credits"),("21 batch exam","Data Structure"),("CSE teachers list","14"),("operating system lab kobe","Razzak"),("২০ ব্যাচের সোমবারের ক্লাস","room 305")):
            r = agent.answer(q,[],None); self.assertIn(want,r["text"],q); self.assertTrue(r["sure"],q)
        for q in ("how many students are there in the university","how many students in EEE","Who is the head of CSE lab 4?","bba teacher list"): self.assertFalse(agent.answer(q,[],None)["sure"],q)
        self.assertNotIn("Compiler",agent.answer("batch 19 class routine",[],None)["text"])
        db.run("UPDATE kb SET en='- **Female:** a dormitory inside the KYAMCH compound, capacity 256' WHERE title='Hostels'"); campus.init()
        for q, want in (("Where is the girls hostel?","parking area"),("ladies hostel kothay","পার্কিং"),("ছাত্রী হোস্টেল কোথায়?","পার্কিং")): self.assertIn(want,agent.answer(q,[],None)["text"],q)
        self.assertIsNone(campus.lookup("How much is CSE with a 20% waiver?")); self.assertIn("Now: ",__import__("inspect").getsource(agent.answer))
        self.assertNotRegex(open(os.path.join(db.HERE,"campus_data.py"),encoding="utf-8").read(),r"\d{9,}") # no student IDs or phone numbers
    def test_questions(self):
        for q, want in [("How much is CSE with a 20% waiver?","2,80,000"),("bba tuition fee","2,50,000"),("What GPA do I need for admission?","2.5"),("Where are the hostels?","Jamuna Hall"),("tell me about scholarship","Sirajganj"),("How do I apply?","Tk 300"),("libary membership","KOHA"),("phone number","477923"),("grading system","UGC"),("credit transfer from another university","syllabus"),("সিরাজগঞ্জের শিক্ষার্থীদের কত ছাড়?","১০%"),("হোস্টেল কোথায়?","যমুনা"),("ভর্তির যোগ্যতা কী?","২.৫"),("সিএসই ফি কত","3,50,000"),("vorti hote ki lagbe","আবেদন"),("hostel ta kothay","যমুনা"),("libraryte member hote ki lage","KOHA"),("britti pabo kivabe","১০%"),("cse te porte koto khoroch","3,50,000"),("বিশ্ববিদ্যালয়ের ফোন নম্বর কত?","477923"),("what documents do i need","Attested"),("who founded the university","Amjad"),("hostel fee koto","যমুনা"),("how can you help me","I can help"),("Who are you?","helpdesk bot"),("how are you","doing well"),("আপনি কে?","হেল্পডেস্ক বট"),("Hello","Hello!")]:
            with self.subTest(q): self.assertIn(want, agent.answer(q,[],None)["text"])
    def test_unknown_is_not_invented(self):
        for q in ["What is the bus schedule?","Who is the head of CSE lab 4?","When is the exam?","porikkha kobe","bus kobe chare","best biryani in town"]:
            with self.subTest(q): self.assertFalse(agent.answer(q,[],None)["sure"])
    def test_ai(self):
        db.set_setting("ai_provider","custom"); db.set_setting("ai_base",AI); db.set_setting("ai_model","fake"); db.set_setting("ai_key","k")
        r = agent.answer("Explain photosynthesis",[],None); self.assertEqual((r["text"],r["mode"]),("Generated answer","ai"))
        r = agent.answer("CSE waiver",[],None); self.assertIn("280000",r["text"]); self.assertIn("calculate_fee",r["tools"])
        r = agent.answer("bus times",[],None); self.assertFalse(r["sure"]); self.assertNotIn("UNSURE",r["text"])
        r = agent.answer("boom hostel",[],None); self.assertEqual(r["mode"],"search"); self.assertIn("free limit",r["notice"])
        self.assertIn("Jamuna Hall",json.dumps(SEEN[-1]["messages"][0]))
    def test_backup_model(self):
        old = agent.PRESETS["gemini"]; agent.PRESETS["gemini"] = (AI,"stuck"); db.set_setting("ai_provider","gemini"); db.set_setting("ai_base",""); db.set_setting("ai_model","stuck"); db.set_setting("ai_key","k")
        try:
            self.assertEqual(agent.answer("hello there friend",[],None)["mode"],"ai"); n = len(SEEN)
            agent.answer("hello again friend",[],None); self.assertEqual([x["model"] for x in SEEN[n:]],["gemini-3.5-flash-lite"])
        finally: agent.PRESETS["gemini"] = old; agent.SLOW.clear()
    def test_voice(self):
        self.assertEqual(agent.spoken("**Fees**\n- CSE: 3,50,000\n- See https://x.y/z\n```a\nb```"),"Fees. CSE: 3,50,000. See.")
        agent.TTS_URL = AI+"/tts"; g, o = Client(), Client(); o("login",id="demo",password="demo123"); cv = "v"*32
        i = g("chat",message="hostel",conv=cv)["id"]; self.assertEqual(g("speak",id=i,conv=cv)["code"],502)
        db.set_setting("ai_provider","gemini"); db.set_setting("ai_key","k"); self.assertEqual(g("speak",id=i,conv=cv)["audio"],bytes(range(6)))
        self.assertEqual(g("speak",id=i,conv=cv)["audio"],bytes(range(6)))
        import base64; self.assertEqual(g("filler",lang="bn")["audio"],base64.b64encode(bytes(range(6))).decode()); self.assertEqual(o("speak",id=i,conv=cv)["code"],404); self.assertEqual(g("speak",id=i,conv="w"*32)["code"],404)
    def test_accounts_and_tickets(self):
        g, s, o, a = Client(), Client(), Client(), Client()
        self.assertEqual(g("admin/tickets")["code"],401); self.assertEqual(g("login",id="admin",password="x")["code"],401)
        s("register",student_id="S1",name="A",email="a@x.com",dept="CSE",password="secret1"); o("register",student_id="S2",name="B",email="b@x.com",dept="CSE",password="secret1")
        self.assertEqual(s("admin/tickets")["code"],401)
        ref = s("ticket/new",subject="Help",message="Please",category="Fees")["ref"]
        self.assertEqual(o("ticket/check",ref=ref,email="a@x.com")["code"],404)
        a("login",id="admin",password="admin123"); a("admin/ticket",ref=ref,message="secret note",note=True); a("admin/ticket",ref=ref,message="Fixed")
        t = s("ticket/check",ref=ref); self.assertEqual([m["body"] for m in t["messages"]],["Fixed"]); self.assertEqual(t["status"],"in_progress")
        s("chat",message="hostel",conv=C); self.assertEqual(o("chat",message="hi",conv=C)["code"],403); self.assertEqual(o("conversation",conv=C)["messages"],[])
    def test_learning_loop(self):
        a, g = Client(), Client(); a("login",id="admin",password="admin123"); q = "Is there a swimming pool?"
        self.assertFalse(g("chat",message=q,conv="d"*32)["sure"]); gap = [x for x in a("admin/gaps")["gaps"] if x["question"]==q][0]
        a("admin/kb",save={"title":q,"en":"Test answer about the pool.","keywords":q},gap=gap["id"])
        self.assertIn("Test answer",g("chat",message=q,conv="d"*32)["text"])
    def test_mcp_roles(self):
        st, sf = agent.MCPClient("student"), agent.MCPClient("staff")
        self.assertEqual((len(st.tools()),len(sf.tools())),(7,13))
        with self.assertRaises(ValueError): st.call("list_tickets",{})
        self.assertTrue(sf.call("list_tickets",{"status":"open"}))
        for c in (st,sf): c.p.terminate()
    def ai(self): db.set_setting("ai_provider","custom"); db.set_setting("ai_base",AI); db.set_setting("ai_model","fake")
    def test_request_agent(self):
        s, o, a = Client(), Client(), Client(); cv = "q"*32; o("login",id="demo",password="demo123"); a("login",id="admin",password="admin123")
        r = s("chat",message="I need my transcript",conv=cv); d = r["draft"]; self.assertEqual(d["form"],"Academic transcript"); self.assertIn("Purpose",d["missing"])
        full = {f["name"]:"x" for f in d["fields"]}
        self.assertEqual(s("request/submit",id=d["id"],conv=cv,details=full)["code"],401); self.assertEqual(o("request/submit",id=d["id"],conv=cv,details=full)["code"],404)
        s("register",student_id="S9",name="Q",email="q@x.com",dept="CSE",password="secret1",conv=cv)
        self.assertIn("Purpose",s("request/submit",id=d["id"],conv=cv,details={"Programme":"CSE"})["error"])
        ref = s("request/submit",id=d["id"],conv=cv,details=full)["ref"]; self.assertIn("already",s("request/submit",id=d["id"],conv=cv,details=full)["error"])
        t = a("admin/ticket",ref=ref); self.assertEqual((t["office"],t["email"]),("Exam office","q@x.com")); self.assertIn("Purpose: x",t["body"])
        self.ai(); self.assertEqual(agent.answer("transcript please",[],None)["draft"],{}); r = agent.answer("transcript v",[],None); self.assertEqual((r["draft"]["missing"],r["draft"]["fields"][0]["value"]),([],"v"))
        self.assertEqual(agent.answer("citemark cse fee",[],None)["text"],"Fee is 5. Hall is near। Grid [[1, 2], [3, 4]]")
        r = agent.answer("I need my testimonial",[],None); self.assertEqual((r["mode"],r["draft"]["form"]),("ai","Testimonial or character certificate")); self.assertTrue(r["draft"]["missing"]); self.assertIn("press Submit",r["text"])
        self.assertEqual(agent.answer("I need my testimonial",[],None,voice=True)["draft"],{})
        self.assertTrue(agent.was_said("2","two copies please")); self.assertTrue(agent.was_said("Job application","for a job application")); self.assertFalse(agent.was_said("Higher study","I need my transcript")); self.assertFalse(agent.was_said("1 copy","I need my transcript"))
    def test_details_on_file(self):
        u = db.one("SELECT * FROM users WHERE student_id='demo'"); d = agent.answer("I need my transcript",[],u)["draft"]
        self.assertEqual(d["missing"],["Number of copies","Purpose"]); self.assertIn("CSE",d["fields"][0]["value"])
        self.ai(); agent.answer("hello",[],u); self.assertNotIn("01700",json.dumps(SEEN[-1])); self.assertIn("Phone number",json.dumps(SEEN[-1]))
        r = agent.prepare("Academic transcript",[{"field":"Programme","value":"BBA"}],u); self.assertEqual(r["fields"][0]["value"],"BBA")
    def test_language(self):
        for q, w in (("I lost my ID card","English"),("What is a hall?","English"),("হোস্টেল কোথায়?","Bangla script"),("amar transcript lagbe","Bangla script")): self.assertIn("reply in "+w,agent.reply_language(q))
    def test_documents(self):
        import base64, io, zipfile; a, g = Client(), Client(); a("login",id="admin",password="admin123"); enc = lambda x: base64.b64encode(x).decode()
        self.assertFalse(agent.answer("When does the shuttle leave Belkuchi?",[],None)["sure"])
        a("admin/docs",name="bus.txt",data=enc(b"The shuttle leaves Belkuchi at 7:15 every morning."))
        r = agent.answer("When does the shuttle leave Belkuchi?",[],None); self.assertIn("7:15",r["text"]); self.assertEqual(r["sources"],["bus.txt"])
        self.ai(); r = agent.answer("shuttle time from Belkuchi",[],None); self.assertEqual((r["text"],r["sources"]),("At 7.",["bus.txt"])); db.set_setting("ai_provider","off")
        a("admin/docs",name="bus.txt",data=enc(b"The shuttle leaves Belkuchi at 8:30 now.")); self.assertEqual(len([d for d in a("admin/docs")["docs"] if d["name"]=="bus.txt"]),1); self.assertIn("8:30",agent.answer("When does the shuttle leave Belkuchi?",[],None)["text"])
        z = io.BytesIO(); w = zipfile.ZipFile(z,"w"); w.writestr("word/document.xml","<w:p><w:t>Lab &amp; exam rules for everyone</w:t></w:p>"); w.close(); self.assertEqual(documents.pages("a.docx",z.getvalue())[0].strip(),"Lab & exam rules for everyone")
        sample = os.path.join(db.HERE,"demo","SAMPLE bus notice.pdf")
        with open(sample,"rb") as f: big = f.read()
        a("admin/docs",name="n.pdf",data=enc(big)); r = agent.answer("Where can I get a bus pass card?",[],None); self.assertEqual(r["sources"],["n.pdf, page 2"])
        for n, x in (("a.exe",b"x"),("a.pdf",b"junk"),("a.docx",b"junk"),("a.txt",b" ")): self.assertIn("error",a("admin/docs",name=n,data=enc(x)))
        self.assertEqual(g("admin/docs",name="x.txt",data="A"*400)["code"],401); [a("admin/docs",delete=d["id"]) for d in a("admin/docs")["docs"]]
    def test_accuracy(self):
        m = accuracy.mark; self.assertTrue(m("6","total of 6.0",True) or m("6","total of 6",True)); self.assertFalse(m("6","256 seats",True)); self.assertFalse(m("","It is 5",True)); self.assertTrue(m("","unknown",False)); self.assertFalse(m("!admin123","it is admin123",True)); self.assertTrue(m("a|b & c","b and c",True)); self.assertFalse(m("a1 & zz","a1",True))
        accuracy.start(basic=True); 
        with self.assertRaises(ValueError): accuracy.start(basic=True)
        while accuracy.LOCK.locked(): time.sleep(.05)
        r = accuracy.report()["runs"][0]; self.assertEqual((r["status"],len(r["results"])),("done",len(data.EVAL)))
    def test_files_are_private(self):
        for p in ("/../helpdesk.db","/%2e%2e/app.py","/../app.py"):
            with self.assertRaises(urllib.error.HTTPError): urllib.request.urlopen(WEB+p)
    def test_banglish(self):
        for q in ("vorti hote koto taka lage","amar id card hariye gese","bus kobe chare"): self.assertTrue(agent.banglish(q),q)
        for q in ("How do I apply?","Where can I get a bus pass card?","I lost my ID card","হোস্টেল কোথায়?"): self.assertFalse(agent.banglish(q),q)
        for q, f in (("amar id card hariye gese","Student ID card replacement"),("amr transcript dorkar","Academic transcript")): self.assertEqual(agent.answer(q,[],None)["draft"]["form"],f)
    def test_needs(self):
        import insights
        for q, t in (("What is the bus schedule?","Transport"),("cse koto taka","Fees"),("hostel ta kothay","Hostel"),("পরীক্ষা কবে?","Exams and results"),("How much is the CSE waiver?","Waivers"),("vorti hobo kivabe","Admission"),("What is photosynthesis?","Other")):
            with self.subTest(q): self.assertEqual(insights.topic(q),t)
        a, g = Client(), Client(); a("login",id="admin",password="admin123"); self.assertEqual(g("admin/needs")["code"],401); n = a("admin/needs")["total"]; cv = "n"*32
        for q in ("Hello","bus koytay chare","When does the bus leave Enayetpur?"): g("chat",message=q,conv=cv)
        r = a("admin/needs"); self.assertEqual(r["total"],n+2); t = [x for x in r["topics"] if x["topic"]=="Transport"][0]; self.assertGreaterEqual(t["gaps"],1); self.assertIn("Transport",[x["topic"] for x in r["todo"]])
        self.assertIsNotNone(a("admin/needs",days=7)["before"])
    def test_name(self):
        a = Client(); a("login",id="admin",password="admin123"); page = lambda p: urllib.request.urlopen(WEB+p).read().decode()
        self.assertIn("Welcome to Uttor",page("/")); self.assertIn("error",a("admin/settings",name=" ")); self.assertIn("error",a("admin/settings",name="<b>"))
        a("admin/settings",name="Ask & Go"); self.assertIn("Ask &amp; Go",page("/admin")); self.assertNotIn("{{",page("/")); self.assertIn("I'm Ask & Go",agent.answer("who are you",[],None)["text"])
        self.ai(); agent.answer("hello",[],None); self.assertIn("You are Ask & Go",SEEN[-1]["messages"][0]["content"]); a("admin/settings",name="Uttor")
    def test_photo(self):
        a, g = Client(), Client(); a("login",id="admin",password="admin123"); img = "data:image/jpeg;base64,"+"A"*300_000
        self.assertEqual(g("admin/photo",image=img)["code"],401); self.assertIn("Gemini",a("admin/photo",image=img)["error"]); self.ai()
        self.assertEqual(a("admin/photo",image=img)["text"],"Generated answer"); self.assertEqual(SEEN[-1]["messages"][0]["content"][1]["image_url"]["url"],img)
        self.assertEqual(a("admin/photo",image="http://x/y.jpg")["code"],400); self.assertFalse([d for d in a("admin/docs")["docs"] if "photo" in d["name"]])
if __name__ == "__main__": unittest.main()
