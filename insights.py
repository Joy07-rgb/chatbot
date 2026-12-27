"""The "What students need" report. Counts questions by topic on this computer: nothing is sent to an AI service."""
import re, time
import agent, db, search
# topic: (search words after synonyms are applied, text pattern, what the university could publish)
TOPICS = {
 "Transport": ({"bus","shuttle","transport","বাস","পরিবহন"}, r"\bbus(es)?\b|shuttle|transport|বাসের|পরিবহন", "a bus timetable with stops and times"),
 "Exams and results": ({"exam","routine","result","porikkha","পরীক্ষা","রুটিন","grade"}, r"\bexams?\b|routine|result|porik+ha|পরীক্ষা|রুটিন|ফলাফল|\bmarks?\b", "the exam routine, result dates and grading rules"),
 "Hostel": ({"hostel"}, r"hostel|হোস্টেল", "hostel seats, monthly cost and rules"),
 "Library": ({"library"}, r"library|লাইব্রেরি", "library hours and membership steps"),
 "Waivers": ({"waiver"}, r"waiver|scholarship|ছাড়|বৃত্তি", "the waiver list and who can get each one"),
 "Fees": ({"fee"}, r"\bfees?\b|tuition|\btaka\b|টিউশন", "this year's fees for every programme"),
 "Admission": ({"admission","eligibility"}, r"admission|vorti|bhorti|ভর্তি", "admission dates, steps and requirements"),
 "Certificates and requests": ({"transcript","certificate","document"}, r"transcript|certificate|\bid card\b|testimonial|ট্রান্সক্রিপ্ট|সনদ", "how to ask for a transcript, certificate or ID card"),
 "IT and Wi-Fi": ({"wifi","password","portal","internet"}, r"wi-?fi|password|portal|internet|ওয়াইফাই", "how to get Wi-Fi and portal access"),
 "Teachers and staff": ({"teacher","chairman","dean"}, r"\bteachers?\b|\bhead of\b|chairman|\bdean\b|\bsir\b|শিক্ষক", "a staff list with offices and hours"),
 "Programmes": ({"program","semester","credit"}, r"programmes?|department|\bcredits?\b|semester|বিভাগ", "a page for each programme with credits and length"),
 "Contact": ({"contact"}, r"phone|address|e-?mail|ঠিকানা|ফোন", "phone numbers and office hours"),
}
OTHER = "Other"
def topic(q):
    toks = set(search.tokens(q)); low = search.clean(q)
    for name, (words, pattern, _) in TOPICS.items():
        if words & toks or re.search(search.clean(pattern), low): return name
    return OTHER
def small_talk(q):
    low = q.strip().lower()
    return bool(re.fullmatch(r"\W*(hi+|hello|hey|salam|assalamu ?alaikum|thanks?( you)?( so much)?|dhonnobad|yes|no|ok|হাই|হ্যালো|সালাম|ধন্যবাদ)\W*(there)?\W*", low) or any(re.fullmatch(r"\W*(?:%s)\W*" % p, low) for p, _, _ in agent.SMALL_TALK))
def language(q): return "Bangla" if agent.bangla(q) else "Banglish" if agent.banglish(q) else "English"
def times(n): return "once" if n == 1 else "%d times" % n
def report(days=0):
    now = time.time(); since = now-days*86400 if days else 0
    asked = [r for r in db.rows("SELECT text,created FROM chats WHERE role='user' AND created>=? ORDER BY id", since) if not small_talk(r["text"])]
    before = sum(not small_talk(r["text"]) for r in db.rows("SELECT text FROM chats WHERE role='user' AND created>=? AND created<?", since-days*86400, since)) if days else None
    T = {}; langs = {"English":0,"Bangla":0,"Banglish":0}
    row = lambda name: T.setdefault(name, {"topic":name,"asked":0,"gaps":0,"bad":0,"tickets":0,"questions":[]})
    for r in asked: row(topic(r["text"]))["asked"] += 1; langs[language(r["text"])] += 1
    gaps = db.rows("SELECT question,times FROM unanswered WHERE created>=? ORDER BY times DESC,created DESC", since)
    for g in gaps: x = row(topic(g["question"])); x["gaps"] += g["times"]; x["questions"].append(g)
    # a thumbs-down belongs to the student's question just before that answer
    for r in db.rows("SELECT (SELECT text FROM chats q WHERE q.conv=a.conv AND q.role='user' AND q.id<a.id ORDER BY q.id DESC LIMIT 1) q FROM chats a WHERE a.rating=-1 AND a.created>=?", since):
        if r["q"]: row(topic(r["q"]))["bad"] += 1
    for t in db.rows("SELECT subject FROM tickets WHERE sample=0 AND created>=?", since): row(topic(t["subject"]))["tickets"] += 1
    topics = sorted(T.values(), key=lambda x: (x["topic"]==OTHER, -x["asked"], -x["gaps"]))
    todo = []
    for x in topics:
        if x["topic"] == OTHER: continue
        what = TOPICS[x["topic"]][2]
        if x["gaps"]: todo.append({"weight":x["gaps"]*3+x["bad"]*2+x["asked"],"topic":x["topic"],"do":"Publish "+what+".","why":"The chatbot had no confirmed answer %s." % times(x["gaps"]),"action":"gaps"})
        elif x["bad"]: todo.append({"weight":x["bad"]*2+x["asked"],"topic":x["topic"],"do":"Check the saved answers about this topic.","why":"Students marked an answer as not helpful %s." % times(x["bad"]),"action":"kb"})
        elif x["asked"] >= 5: todo.append({"weight":x["asked"],"topic":x["topic"],"do":"Make this easy to find: "+what+".","why":"Asked %d times. The chatbot could answer." % x["asked"],"action":""})
    todo.sort(key=lambda x: -x["weight"])
    return {"days":days,"total":len(asked),"before":before,"unanswered":sum(g["times"] for g in gaps),"tickets":sum(x["tickets"] for x in topics),"languages":langs,"topics":topics,"todo":todo[:5]}
