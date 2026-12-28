# Uttor: KYAU AI Helpdesk

The name can be changed on the staff side: Settings > Chatbot name. Colours are at the top of `static/style.css`.

Final year project: an AI-based university helpdesk chatbot for Khwaja Yunus Ali University.
It is a prototype and not the university's official site. It is free to run and needs only Python 3.9 or newer.

## Start it

1. Unzip the folder. Open Terminal (Mac) or Command Prompt (Windows) in it.
2. Run `python3 app.py` (Windows: `py app.py`).
3. When the program files are updated it restarts by itself.
4. The chatbot opens at http://localhost:8000. The staff CRM is at http://localhost:8000/admin.

| Account | ID | Password |
|---|---|---|

To open it on phones on the same Wi-Fi, run `python3 app.py --lan`. Change the staff password first (Settings).

## Turn on AI answers (free)

Without an AI model, the chatbot answers from its knowledge base only. For generated answers to any question:

- **Google Gemini:** make a free key at https://aistudio.google.com/apikey. In the CRM go to Settings, choose Google Gemini, paste the key, press Save, then Test connection. Questions are sent to Google.
- **Ollama:** install it from https://ollama.com, run `ollama pull llama3.2`, then choose Ollama in Settings. It works with no internet. Its Bangla is weaker.

If the AI fails during the demo, the chatbot falls back to its knowledge base and says so.

## Voice chat

Press **Voice chat** in Google Chrome and allow the microphone. Speak, hear the answer, and it listens again. Pick English or Bangla first. It waits while you pause (choose Short, Normal or Long pause). Tap the circle to send at once, or to interrupt an answer. Every answer also has a **Listen** button.

Chrome turns speech into text. Google Gemini speaks the answers in a natural voice, which you can change in Settings. If Gemini's voice is unavailable, the computer's own voice takes over (it may not have Bangla). **Natural voice** sounds best but takes a few seconds to start, so a short "Okay, let me check that" plays first. **Fast voice** uses the computer's own voice and starts at once. Voice needs internet. It works on this computer only, not on phones over Wi-Fi, because browsers allow the microphone only on localhost or HTTPS.

## The agent, documents and accuracy test

- **Request agent:** say "I need my transcript". The chatbot asks for the missing details, fills in the form and shows it. The student checks it and presses Submit, and it reaches the right office as a ticket. The AI can never submit by itself. Details on the student's record are filled in on this computer and are not sent to the AI service. The forms and offices are samples: edit them under Request forms.
- **Documents:** in the CRM, open Documents and upload a PDF, Word or text file. The chatbot answers from it at once and names the page. Scanned photos have no text to read. Try `demo/SAMPLE bus notice.pdf` (invented data, for the demo only) and remove it afterwards.
- **Notice photos:** in Documents, press "Read a photo of a notice". Google Gemini reads the text (the photo is sent to Google). Staff compare it with the photo and correct it. Students see it only after staff save it. Each photo uses one free AI request.
- **What students need:** in the CRM, a report of the most asked topics, questions still without an answer, and what the university could publish. It counts key words on this computer and uses no AI. Test and demo chats are counted too, and "Reset demo data" empties it.
- **Banglish:** questions such as "vorti hote ki lagbe" or "amar id card hariye gese" are understood and answered in Bangla.
- **Accuracy:** in the CRM, open Accuracy and run the test. It asks 56 fixed questions: fees, admission, campus, Bangla, general knowledge, questions with no known answer, and attempts to get private data. The full AI test takes several minutes because it waits between questions to stay inside the free limit.

Marking looks for expected key words, so read some answers and correct any wrong mark. The project's author wrote the questions, so the score shows how it does on this set, not on every question students may ask.

## Connect Claude through MCP (free)

1. Install Claude Desktop, then run `python3 connect_claude.py`.
2. Quit Claude Desktop fully and open it again.
3. Ask: "Show me the open helpdesk tickets", then "Reply to the payment ticket and mark it in progress".

The calls appear in the CRM under MCP activity.

## How it works

```
Student page ─► app.py ─► agent.py (MCP client) ─► mcp_server.py (MCP server) ─► SQLite
Staff CRM   ─►    │            └─► AI model (Gemini or Ollama)          ▲
                                               Claude Desktop ──────────┘
```

1. The agent calls the MCP tool `search_knowledge` for facts (BM25 ranking, Bangla and English synonyms, typo correction).
2. The facts and the MCP tool list go to the AI model. It can call tools, then writes the answer. This is retrieval-augmented generation (RAG).
3. If there is no confirmed fact, it says so. The question goes to Unanswered in the CRM. Staff add an answer and the chatbot knows it from then on.

MCP roles: the website gets 7 student tools. Claude Desktop gets 13 tools. The server refuses staff tools to the student role.

| File | Job |
|---|---|
| app.py | Web server, login, API |
| agent.py | Chatbot logic, MCP client, AI model |
| mcp_server.py | MCP server and its tools |
| search.py | Knowledge search |
| db.py, data.py | Database and starting facts |
| campus.py, campus_data.py | CSE class routine, teachers, courses, exams and student numbers |
| static/ | Web pages |
| documents.py | Reads uploaded files |
| accuracy.py | Accuracy test |
| insights.py | "What students need" report |
| vendor/ | pypdf, a free PDF reader (BSD licence) |
| tests.py | Automatic tests: `python3 tests.py` |

## Seven-minute demo

1. Ask "How much is CSE with a 20% waiver?" Point out the MCP line and the source.
2. Press Voice chat and ask in Bangla where the hostel is.
3. Ask "When does the bus leave Belkuchi?" It says it does not know.
4. As staff, upload `demo/SAMPLE bus notice.pdf` under Documents. Say that it is sample data. Ask again: now it answers and names the page.
5. Sign in as the student (`demo` / `demo123`). Say "I need my transcript", then "2 copies, for a job application". The rest is filled in from an invented student record. Check the form and press Submit.
6. As staff, open that ticket, press Draft for me, and send the reply.
7. Show What students need, then Accuracy and MCP activity.

Before the real demo: run the full AI accuracy test, remove the sample notice, and ask a few practice questions so the report has something to show. Do not press Reset demo data after that, because it empties the report.

## Limits to state honestly

- University facts come from the public 2021-2022 prospectus, so fees and dates may have changed. The prospectus does not say whether a tuition figure covers the whole programme.
- Sample tickets and people are invented.
- It runs on one computer. A public launch would need HTTPS, email verification and hosting.
- Accounts are not linked to the university's real student records.
