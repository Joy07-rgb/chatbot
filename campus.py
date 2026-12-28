"""CSE department facts: class routine, teachers, batches, courses and exams. Kept in SQLite and answered directly."""
import datetime, re, time
import campus_data as D, data, db
SCHEMA = """
CREATE TABLE IF NOT EXISTS teachers(short TEXT PRIMARY KEY, name TEXT, dept TEXT, words TEXT);
CREATE TABLE IF NOT EXISTS batches(batch INTEGER PRIMARY KEY, students TEXT);
CREATE TABLE IF NOT EXISTS routine(id INTEGER PRIMARY KEY, day TEXT, start TEXT, finish TEXT, batch INTEGER, term TEXT, section TEXT, lab TEXT, course TEXT, room TEXT, teacher TEXT);
CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, batch INTEGER, term TEXT, code TEXT, title TEXT, credit REAL, hours REAL);
CREATE TABLE IF NOT EXISTS exams(id INTEGER PRIMARY KEY, batch INTEGER, course TEXT, date TEXT, shift TEXT);
"""
DAYS = ["Saturday","Sunday","Monday","Tuesday","Wednesday","Thursday","Friday"]
BN_DAY = dict(zip(DAYS,["শনিবার","রবিবার","সোমবার","মঙ্গলবার","বুধবার","বৃহস্পতিবার","শুক্রবার"]))
DAY_WORDS = {"Saturday":"saturday sat shonibar sonibar শনিবার","Sunday":"sunday robibar robibaar রবিবার","Monday":"monday shombar sombar somobar shomobar সোমবার","Tuesday":"tuesday mongolbar mongalbar মঙ্গলবার","Wednesday":"wednesday budhbar budhobar বুধবার","Thursday":"thursday brihospotibar brihoshpotibar বৃহস্পতিবার","Friday":"friday shukrobar sukrobar শুক্রবার"}
SHIFT = {"Morning":"9:30 to 11:30 AM","Evening":"1:00 to 3:00 PM"}
TUESDAY = "No regular classes. Departmental meeting 8:35 to 9:50 AM, makeup classes 9:50 AM to 1:35 PM, IQAC and club activities 1:35 to 4:05 PM."
OLD = "The Spring 2027 class routine has not been added yet, so check with the CSE department."
def init():
    with db.connect() as c: c.executescript(SCHEMA)
    new = next(k for k in data.KB if k[1] == "Hostels") # the girls' hostel moved, so an older database gets the new answer, unless staff already changed it
    db.run("UPDATE kb SET keywords=?,en=?,bn=?,source=?,updated=? WHERE title='Hostels' AND en LIKE '%dormitory inside the KYAMCH compound, capacity 256%'",new[2],new[3],new[4],new[5],time.time())
    if db.setting("campus_version") == D.VERSION: return
    with db.connect() as c:
        for t in ("teachers","batches","routine","courses","exams"): c.execute("DELETE FROM "+t)
        c.executemany("INSERT INTO teachers VALUES(?,?,?,?)",D.TEACHERS); c.executemany("INSERT INTO batches VALUES(?,?)",D.BATCHES)
        c.executemany("INSERT INTO routine(day,start,finish,batch,term,section,lab,course,room,teacher) VALUES(?,?,?,?,?,?,?,?,?,?)",D.ROUTINE)
        c.executemany("INSERT INTO courses(batch,term,code,title,credit,hours) VALUES(?,?,?,?,?,?)",D.COURSES); c.executemany("INSERT INTO exams(batch,course,date,shift) VALUES(?,?,?,?)",D.EXAMS)
    db.set_setting("campus_version",D.VERSION)
def today(): return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=6))) # Bangladesh time
def clock(t):
    h, m = map(int,t.split(":")); return "%d:%02d %s" % ((h-1)%12+1,m,"AM" if h < 12 else "PM")
def names(): return {t["short"]:t["name"] for t in db.rows("SELECT * FROM teachers")}
def titles(): return dict({"0542-2201":"Probability and Statistics"}, **{c["code"]:c["title"] for c in db.rows("SELECT code,title FROM courses")})
def named(code, batch): return batch != 19 or code == "0542-2201" # the 2.2 syllabus changed, so new titles may not fit the 19th batch's old codes
def course(code, t, batch=0): return "CSE "+code+(" "+t[code] if code in t and named(code,batch) else "")
def ordinal(n): return "%d%s" % (n, "th" if 10 < n % 100 < 14 else {1:"st",2:"nd",3:"rd"}.get(n % 10,"th"))
def has(low, words): return any(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(w),low) if w.isascii() else w in low for w in words.split())
def find_day(low):
    d = next((d for d in DAYS if has(low,DAY_WORDS[d])),None)
    if d: return d
    if has(low,"today aj ajke ajker now ekhon আজ আজকে আজকের এখন"): return today().strftime("%A")
    if has(low,"tomorrow kal kalke agamikal কাল আগামীকাল কালকে"): return (today()+datetime.timedelta(1)).strftime("%A")
def find_batch(low):
    low = low.translate(str.maketrans("০১২৩৪৫৬৭৮৯","0123456789"))
    m = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th|tom|তম)?\s*(?:no\.?\s*)?(?:batch|bach|ব্যাচ)|(?:batch|ব্যাচ(?:ের)?)\s*(?:no\.?|number|-)?\s*(\d{1,2})\b|\bcse\s*-?\s*(\d{2})\b(?!\s*(?:%|percent|credit|taka|tk))",low)
    return int(next(g for g in m.groups() if g)) if m else None
def lines(rs, by_teacher, days=None, label=False):
    n, t, out = names(), titles(), []
    for d in days or DAYS:
        day = sorted((r for r in rs if r["day"] == d), key=lambda r: r["start"])
        if not day: continue
        out.append("**%s**" % d)
        for r in day:
            who = "%s batch%s" % (ordinal(r["batch"])," section "+r["section"] if r["section"] else "") if by_teacher else " and ".join(n.get(x,x) for x in r["teacher"].split("/"))
            sec = " (section %s)" % r["section"] if r["section"] and not by_teacher else ""
            out.append("- %s to %s: %s%s, %s, room %s%s" % (clock(r["start"]),clock(r["finish"]),course(r["course"],t,r["batch"]),sec,who,r["room"],(", Lab "+r["lab"][1] if r["lab"] else "")+(", %s batch" % ordinal(r["batch"]) if label else "")))
    return "\n".join(out)
def counts_people(q):
    """A question about how many students or teachers there are. If no table has the number, the answer is unknown."""
    return bool(re.search(r"how many|number of|koto ?jon|koyjon|কতজন|কত জন",q.lower())) and has(q.lower(),"student students teacher teachers faculty chatro ছাত্র শিক্ষার্থী শিক্ষক")
def hit(title, en, source, bn=""):
    return {"title":title,"category":"Exact","en":en,"bn":bn or "","source":source,"added":"","score":99,"confidence":1}
def lookup(q):
    """An exact answer from the tables, or None when the question is about something else."""
    low = q.lower(); batch, day = find_batch(low), find_day(low); src = D.ROUTINE_FROM
    exam = has(low,"exam exams examination final porikkha porikha পরীক্ষা পরীক্ষার"); many = bool(re.search(r"how many|number of|total|koto ?jon|koyjon|koto|কতজন|কত জন|কত",low))
    klass = has(low,"class classes routine schedule room rooms lab period klas rutin ক্লাস ক্লাসের রুটিন রুম ল্যাব"); offer = has(low,"course courses subject subjects credit credits offer offered bishoy কোর্স বিষয় সাবজেক্ট")
    teach = has(low,"teacher teachers sir madam mam miss faculty lecturer lecturers instructor shikkhok shikkhika teaches teach শিক্ষক শিক্ষকের স্যার ম্যাডাম"); cse = has(low,"cse computer সিএসই")
    others = [w for w in ("eee","bba","llb","english","pharmacy","textile","microbiology","mba","ete","law","ফার্মেসি","বিবিএ","ইইই") if has(low,w)]
    if re.search(r"20%|waiver|tuition|\bfees?\b|taka|ফি|hostel|admission",low): return None
    known = {b["batch"]:b["students"] for b in db.rows("SELECT * FROM batches ORDER BY batch")}
    # how many students
    if many and has(low,"student students chatro chatrochatri ছাত্র শিক্ষার্থী ছাত্রছাত্রী") and not teach:
        src = D.EXAM_FROM+" (student numbers by batch)"
        if batch in known: return hit("Students in batch",("The %s batch of CSE has **%s** students%s." % (ordinal(batch),sum(map(int,known[batch].split("+"))) ," (section A and B: %s)" % known[batch] if "+" in known[batch] else ""))+" This was the number on the Summer 2026 exam routine.",src)
        if cse and batch is None and not others:
            return hit("Students in CSE","The CSE department had **%d** students in batches 15 to 22 on the Summer 2026 exam routine:\n" % sum(sum(map(int,s.split("+"))) for s in known.values())+"\n".join("- %s batch: %s" % (ordinal(b),s) for b,s in known.items())+"\n\nThis does not count older batches or the new 23rd batch. I don't have the total for the whole university.",src)
        return None
    # teachers
    ts = db.rows("SELECT * FROM teachers"); who = next((t for t in ts if has(low,t["words"])),None) or (next((t for t in ts if t["short"] != "AS" and re.search(r"\b%s\b" % t["short"],q)),None) if teach or klass else None)
    if re.search(r"\b(?:head|chairman|chairperson)\b",low) and cse and not others and "lab" not in low: return hit("Head of CSE","The head of the CSE department is **F M Javed Mehedi Shamrat**, Assistant Professor.",D.OFFER_FROM)
    if re.search(r"co-?ordinator",low) and cse and not others: return hit("CSE program coordinator","**Rokeya Akter**, Lecturer, is the PC (program coordinator) of the CSE department.",src)
    if who and not exam and (teach or klass or day or offer or len(low.split()) < 4 or re.search(r"\b(?:who|when|where|which|room|about|ke|kobe|kothay)\b|কে|কোথায়|কবে",low)):
        rs = [r for r in db.rows("SELECT * FROM routine") if who["short"] in r["teacher"].split("/")]
        head = "**%s** (%s), %s department.\n" % (who["name"],who["short"],who["dept"])
        if day in ("Friday","Saturday"): body = "The routine has no classes on %s." % day
        elif day == "Tuesday": body = TUESDAY
        else: body = lines(rs,True,[day] if day else None) or "No class with CSE batches on %s." % day
        return hit("Teacher "+who["name"],head+"Classes in the Summer 2026 CSE routine:\n"+body+"\n\n"+OLD,src)
    # exams of one batch
    if exam and batch in known:
        t = titles(); es = db.rows("SELECT * FROM exams WHERE batch=? ORDER BY date",batch)
        return hit("Exams of batch","Summer 2026 final exams of the %s batch of CSE:\n" % ordinal(batch)+"\n".join("- %s, %s: %s" % (datetime.date.fromisoformat(e["date"]).strftime("%a %d %b %Y"),SHIFT[e["shift"]],course(e["course"],t,batch)) for e in es)+("\n\nThese exams are over. The Spring 2027 exam dates have not been added yet." if today().date().isoformat() > "2026-12-10" else "")+" Retake and incomplete exams are not listed here.",D.EXAM_FROM)
    if exam: return None
    # who teaches a course, or where it is
    m = re.search(r"\b(\d{4}-\d{4})\b",low); t = titles(); base = lambda x: re.sub(r"[^a-z ]"," ",x.lower().replace("-"," ")).strip()
    code = m[1] if m else None; plain = " ".join(re.sub(r"[^a-z ]"," ",low.replace("-"," ")).split())
    same = [c for c,x in t.items() if c == code or (not code and len(base(x)) > 6 and " ".join(base(x).split()) in plain)]
    if same and not code: # the longest title wins, so "operating system lab" is not "operating system"
        top = max(len(t[c]) for c in same); same = [c for c in same if len(t[c]) == top]
    if same and (teach or klass or offer or day or re.search(r"\bwho\b|\bwhen\b|\bwhere\b|kothay|kobe|\bke\b",low)):
        rs = [r for r in db.rows("SELECT * FROM routine") if r["course"] in same and (code or named(r["course"],r["batch"])) and (batch is None or r["batch"] == batch) and (not day or r["day"] == day)]
        cs = [c for c in db.rows("SELECT * FROM courses") if c["code"] in same]
        info = "".join("- CSE %s %s: %g credits, offered to the %s batch in Spring 2027\n" % (c["code"],c["title"],c["credit"],ordinal(c["batch"])) for c in cs)
        if rs or info: return hit("Course "+t[same[0]],"**%s**\n%s" % (t[same[0]],info)+("\nIn the Summer 2026 routine:\n"+lines(rs,False,label=True)+"\n\n"+OLD if rs else "\nTeachers for Spring 2027 are not in the course list yet."),D.OFFER_FROM+"; "+D.ROUTINE_FROM if rs else D.OFFER_FROM)
    # one batch
    offered = {c["batch"] for c in db.rows("SELECT batch FROM courses")}
    if batch and offer and not klass and batch in offered and not others:
        cs = db.rows("SELECT * FROM courses WHERE batch=? ORDER BY id",batch)
        return hit("Courses of batch","Courses offered to the %s batch of CSE in **Spring 2027** (year %s, semester %s):\n" % (ordinal(batch),cs[0]["term"][0],cs[0]["term"][2])+"\n".join("- CSE %s %s (%g)" % (c["code"],c["title"],c["credit"]) for c in cs)+"\n\nTotal: **%g credits**. The number in brackets is the credit." % sum(c["credit"] for c in cs),D.OFFER_FROM)
    if batch and (klass or day or teach) and not others:
        if batch not in known: return hit("Class routine","The class routine I have covers CSE batches 15 to 22 only, so I have no classes for the %s batch." % ordinal(batch),src)
        s = re.search(r"\b(?:section|sec|shakha)\s*-?\s*([ab])\b|\bs([ab])\b",low); s = next(g for g in s.groups() if g).upper() if s else ""
        rs = [r for r in db.rows("SELECT * FROM routine WHERE batch=?",batch) if not s or r["section"] in ("",s)]
        if day in ("Friday","Saturday"): body = "The routine has no classes on %s." % day
        elif day == "Tuesday": body = "**Tuesday**\n"+TUESDAY
        else: body = lines(rs,False,[day] if day else None) or "No class on %s." % day
        if not day: body += "\n**Tuesday**\n"+TUESDAY
        return hit("Class routine of batch","Summer 2026 class routine of the %s batch of CSE%s:\n%s\n\n%s" % (ordinal(batch)," section "+s if s else "",body,OLD),src)
    # lists
    if teach and cse and not batch and not others and (many or has(low,"name names list all who ke kara nam নাম তালিকা কারা")):
        mine = [x["name"]+(" (head)" if x["short"] == "JMS" else " (program coordinator)" if x["short"] == "RA" else "") for x in ts if x["dept"] == "CSE"]
        return hit("CSE teachers","The Summer 2026 routine lists **%d** teachers from the CSE department:\n" % len(mine)+"\n".join("- "+x for x in mine),src)
    if klass and re.search(r"\b(?:time|times|timing|start|begin|somoy)\b|সময়",low) and cse and not batch: return hit("Class times","CSE classes run Sunday, Monday, Wednesday and Thursday, from **8:35 AM to 4:05 PM**, in six periods of 1 hour 15 minutes. Tuesday is for makeup classes, meetings and clubs.",src)
    return None
