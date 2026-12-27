"""Reads uploaded PDF, Word and text files into page-sized pieces the chatbot can search."""
import io, os, re, sys, time, zipfile
import db
sys.path.insert(1, os.path.join(db.HERE,"vendor")) # pypdf (BSD licence), bundled so nothing needs installing
MAX_PAGES = 400
def pages(name, blob):
    ext = os.path.splitext(name)[1].lower()
    if ext == ".pdf":
        import logging; logging.getLogger("pypdf").setLevel(logging.ERROR)
        import pypdf
        try:
            r = pypdf.PdfReader(io.BytesIO(blob))
            if r.is_encrypted and not r.decrypt(""): raise ValueError("This PDF is locked with a password.")
            if len(r.pages) > MAX_PAGES: raise ValueError("This PDF has more than %d pages. Split it first." % MAX_PAGES)
            return [p.extract_text() or "" for p in r.pages]
        except ValueError: raise
        except Exception: raise ValueError("This PDF could not be read.")
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                if z.getinfo("word/document.xml").file_size > 30_000_000: raise ValueError("This file is too large.")
                x = z.read("word/document.xml").decode("utf-8","replace")
        except (zipfile.BadZipFile, KeyError): raise ValueError("This Word file could not be read.")
        x = re.sub(r"</w:p>|<w:br[^>]*>","\n",x); x = re.sub(r"</w:tc>"," | ",x); x = re.sub(r"<[^>]+>","",x)
        for a, b in (("&lt;","<"),("&gt;",">"),("&quot;",'"'),("&apos;","'"),("&amp;","&")): x = x.replace(a,b)
        return [x] # Word files hold no fixed page numbers
    if ext in (".txt",".md"): return [blob.decode("utf-8-sig","replace")]
    raise ValueError("Upload a PDF, Word (.docx) or text file.")
def split(text, size=900):
    """Pieces of about `size` characters, cut at line or sentence ends, sharing one line with the piece before."""
    parts = [p.strip() for line in text.splitlines() for p in (re.split(r"(?<=[.!?।])\s+", line) if len(line) > size else [line]) if p.strip()]
    out, cur = [], []
    for p in parts:
        if cur and sum(map(len,cur)) + len(p) > size: out.append("\n".join(cur)); cur = cur[-1:] if len(cur[-1]) < 200 else []
        cur.append(p[:size*3])
    if cur: out.append("\n".join(cur))
    return out
def add(name, blob):
    name = re.sub(r"[\x00-\x1f/\\\\]","",name).strip()[:120] or "Document"
    pp = pages(name, blob); empty = sum(1 for p in pp if len(p.strip()) < 20)
    if empty == len(pp): raise ValueError("No text was found. If this is a scan or photo, export a text PDF or type the notice in Knowledge.")
    old = db.one("SELECT id FROM docs WHERE name=?", name)
    if old: remove(old["id"])
    with db.connect() as c:
        i = c.execute("INSERT INTO docs(name,pages,empty,created) VALUES(?,?,?,?)",(name,len(pp),empty,time.time())).lastrowid
        c.executemany("INSERT INTO chunks(doc_id,page,text) VALUES(?,?,?)",[(i,n if name.lower().endswith(".pdf") else 0,t) for n, p in enumerate(pp,1) for t in split(p)])
    return {"id":i,"pages":len(pp),"empty":empty,"replaced":bool(old)}
def remove(i):
    with db.connect() as c: c.execute("DELETE FROM chunks WHERE doc_id=?",(i,)); c.execute("DELETE FROM docs WHERE id=?",(i,))
def entries():
    """Pieces shaped like knowledge entries, for search.search()."""
    return [{"title":"","keywords":r["name"].rsplit(".",1)[0],"en":r["text"],"bn":"","category":"Document","added":time.strftime("%d %b %Y",time.localtime(r["created"])),"source":r["name"]+(", page %d" % r["page"] if r["page"] else "")}
            for r in db.rows("SELECT c.page,c.text,d.name,d.created FROM chunks c JOIN docs d ON d.id=c.doc_id")]
