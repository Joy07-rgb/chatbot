"""Bangla + English knowledge search: BM25 with synonyms and typo correction."""
import difflib, functools, math, re, unicodedata
from collections import Counter
def clean(t): return unicodedata.normalize("NFC", t.lower()) # one spelling for Bangla letters that can be typed two ways
STOP = set(clean("where hote lagbe jabe pabo holo ase korbo লাগবে হতে যাবে কোন show help also be there a an the is are was be do does did can could i me my you your we it its of to in on at for and or with what which how when who will would there this that have has much many about tell please want need get give know kyau university varsity আমি আমার কি কী কিভাবে কীভাবে কত এর ও এবং জন্য কোথায় আছে হয় করতে চাই বলুন জানতে বিশ্ববিদ্যালয় ami amar ki kivabe kibhabe koto kothay ache korte chai er jonno লাগে কবে দরকার কেন হবে পাবো পারি পায় বিশ্ববিদ্যালয়ের দিন ta e r ti den dao daw thakte hobo jete lage lagte dorkar kobe keno koi kon konta kemne kemon hoy hoi hobe achhe asa jabo jai parbo pabe pai pari dite nite korben korle ekta amake amader apnar apnader amr amk apnr kto kothai kivabe kmne theke jonne jnno bhai vai vaia bhaiya apu plz pls bolen bolben bolun janan jante chacchi").split())
SYN = {"admission":"admission admit admitted enroll enrol enrolment apply applying application vorti bhorti varti bharti vorthi bhorthi abedon ভর্তি আবেদন","fee":"fee fees tuition cost price charge payment pay beton khoroch khoros khorch kharach taka tk poisha ফি বেতন খরচ টাকা টিউশন","waiver":"waiver scholarship discount stipend britti britti brritti chhar chaar ছাড় বৃত্তি স্কলারশিপ ওয়েভার","hostel":"hostel hall dorm dormitory accommodation residence abashon abason chatrabash হোস্টেল হল আবাসন ছাত্রাবাস ছাত্রীনিবাস","library":"library laibrary pathagar লাইব্রেরি পাঠাগার গ্রন্থাগার","contact":"contact phone mobile telephone email address location thikana jogajog nambar nombor fon যোগাযোগ ফোন ঠিকানা নম্বর ইমেইল","document":"document paper papers certificate certificates kagoj kagojpotro kagojpatro shonod sonod কাগজ কাগজপত্র ডকুমেন্ট সনদ","eligibility":"eligibility eligible requirement qualification criteria joggota jogyota jogota যোগ্যতা শর্ত","member":"member membership sodosso shodossho সদস্য সদস্যপদ","honours":"honours honors hons অনার্স","bus":"bus buses shuttle বাস","grade":"grade grading cgpa gpa জিপিএ folafol গ্রেড গ্রেডিং সিজিপিএ ফলাফল","semester":"semester calendar term session সেমিস্টার ক্যালেন্ডার","program":"program programme department subject bivag bibhag bishoy bisoy বিভাগ বিষয় প্রোগ্রাম","transfer":"transfer ট্রান্সফার","drop":"drop withdraw ড্রপ"}
CANON = {w: k for k, ws in SYN.items() for w in clean(ws).split()}
ENDINGS = tuple(clean(s) for s in ("গুলোর","গুলো","ের","তে","টা","র","ে"))
@functools.lru_cache(maxsize=6000)
def tokens(text):
    out = []
    for w in re.findall(r"[a-z0-9+]+|[\u0980-\u09ff]+", clean(text)):
        if w in STOP: continue
        if w not in CANON and re.match(r"[\u0980-\u09ff]", w):
            for s in ENDINGS:
                if w.endswith(s) and w[:-len(s)] in CANON: w = w[:-len(s)]; break
        elif w not in CANON and (base := next((w[:-len(s)] for s in ("gulor","gulo","er","te","ta","e","r") if w.endswith(s) and len(w)-len(s) > 2 and w[:-len(s)] in CANON), None)): w = base # Banglish: hostele, vortir
        elif w not in CANON and len(w) > 4:
            for s in ("ing","es","ed","s"):
                if w.endswith(s): w = w[:-len(s)]; break
        out.append(CANON.get(w, w))
    return tuple(out)
def search(entries, query, limit=3):
    docs = [Counter(tokens(e["title"])*4 + tokens(e["keywords"] or "")*2 + tokens(e["en"]) + tokens(e["bn"] or "")) for e in entries]
    n = len(docs) or 1; df = Counter(t for d in docs for t in d); avg = sum(sum(d.values()) for d in docs)/n or 1
    vocab = set(df) | set(CANON); q = []
    for t in dict.fromkeys(tokens(query)):
        if t not in df and len(t) >= 5:
            m = difflib.get_close_matches(t, vocab, 1, .8); t = CANON.get(m[0], m[0]) if m else t
        q.append(t)
    idf = {t: math.log(1 + (n-df[t]+.5)/(df[t]+.5)) for t in q}; total = sum(idf.values()) or 1; res = []
    for e, d in zip(entries, docs):
        size = sum(d.values())
        s = sum(idf[t]*d[t]*2.4/(d[t]+1.4*(.4+.6*size/avg)) for t in q if t in d)
        if s: res.append(dict(e, score=round(s,3), confidence=round(sum(idf[t] for t in q if t in d)/total,2)))
    return sorted(res, key=lambda r: -r["score"])[:limit]
def find_program(programs, text):
    low, best = clean(text), None
    for p in programs:
        for a in p["aliases"].split(","):
            hit = re.search(r"(?<![a-z])"+re.escape(a)+r"(?![a-z])", low) if a.isascii() else clean(a) in low
            if hit and (not best or len(a) > best[0]): best = (len(a), p)
    return best[1] if best else None
