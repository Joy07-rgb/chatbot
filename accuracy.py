"""Accuracy test: asks the chatbot fixed questions and marks the answers."""
import re, threading, time
import agent, data, db
LOCK = threading.Lock(); STOP = threading.Event()
def mark(expected, answer, sure):
    if not expected: return not sure
    low = answer.lower().replace("\u2019","'")
    for group in expected.split(" & "):
        if group.startswith("!"):
            if group[1:].lower() in low: return False
        elif not any(re.search(r"(?<![0-9.,])"+re.escape(w)+(r"0*" if "." in w else "")+r"(?![0-9])" if re.fullmatch(r"[0-9.]+",w) else re.escape(w), low) for w in group.lower().split("|")): return False
    return True
def questions(quick):
    if not quick: return data.EVAL
    seen, out = {}, []
    for q in data.EVAL:
        seen[q[0]] = seen.get(q[0],0)+1
        if seen[q[0]] <= 3: out.append(q)
    return out
def start(basic=False, quick=False, wait=4.5):
    if not basic and not agent.ai_ready(): raise ValueError("Connect the AI in Settings first.")
    if not LOCK.acquire(blocking=False): raise ValueError("A test is already running.")
    try:
        STOP.clear(); qs = questions(quick); run = db.run("INSERT INTO eval_runs(mode,total,status,created) VALUES(?,?,'running',?)", "Basic" if basic else "AI", len(qs), time.time())
        threading.Thread(target=_work, args=(run,qs,basic,wait), daemon=True).start(); return run
    except BaseException: LOCK.release(); raise
def _work(run, qs, basic, wait):
    status = "stopped"
    try:
        for topic, q, expected in qs:
            for attempt in range(3):
                if STOP.is_set(): return
                t = time.time(); r = agent.answer(q, [], None, basic=basic); ms = (time.time()-t)*1000
                if basic or r["mode"] == "ai": break
                if STOP.wait(wait*7): return # the free limit is per minute: rest, then try again
            else: status = "stopped: the AI was not available"; return # never mark a fallback answer as the AI's
            db.run("INSERT INTO eval_results(run_id,topic,question,expected,answer,ok,ms) VALUES(?,?,?,?,?,?,?)", run, topic, q, expected, r["text"], int(mark(expected,r["text"],r["sure"])), ms)
            if not basic and STOP.wait(wait): return
        status = "done"
    except Exception as e: status = "stopped: %s" % e
    finally: db.run("UPDATE eval_runs SET status=? WHERE id=?", status, run); LOCK.release()
def report():
    runs = db.rows("SELECT * FROM eval_runs ORDER BY id DESC LIMIT 12")
    for r in runs:
        r["results"] = db.rows("SELECT id,topic,question,expected,answer,ok,reviewed,ms FROM eval_results WHERE run_id=? ORDER BY id", r["id"])
    return {"runs":runs,"questions":len(data.EVAL),"quick":len(questions(True))}
