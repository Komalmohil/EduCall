# Voice Test Summary – Two Calls (06:19 & 06:23)

## Call 1 – Conversation `33cefe95` (06:19:36 – 06:20:55)

| # | User said | User @ | Assistant @ | **Delay** |
|---|-----------|--------|-------------|-----------|
| 1 | Are the types of Java? | 06:19:47.97 | 06:19:59.75 | **11.8 s** |
| 2 | Fundamental skills of Java developers. | 06:20:04.78 | 06:20:36.28 | **31.5 s** |
| 3 | Roles and responsibilities of | 06:20:36.31 | 06:20:55.85 | **19.5 s** *(call ended 06:20:55.69; answer sent after hang-up)* |

---

## Call 2 – Conversation `fffe6cce` (06:23:23 – 06:24:24)

| # | User said | User @ | Assistant @ | **Delay** |
|---|-----------|--------|-------------|-----------|
| 1 | What are the types of Java? | 06:23:35.50 | 06:23:47.76 | **12.3 s** |
| 2 | What are the skills of | 06:23:52.62 | 06:24:08.86 | **16.2 s** |
| 3 | Java developers? | 06:24:08.87 | 06:24:25.37 | **16.5 s** *(call ended 06:24:24.65; answer sent after hang-up)* |

---

## Delay summary

- **Observed:** ~12–32 s from user message to assistant message (target is ≤ 3 s).
- **Pattern:** RAG (keyword + semantic) finishes in ~0.3–0.5 s; most time is in **LLM stream + TTS**.
- **Note:** The detailed pipeline logs (`Voice RAG keyword took`, `Voice pipeline LLM first chunk at`, etc.) do **not** appear in the snippets you shared. If the backend was restarted with the latest code, ensure the app logger is at **INFO** (e.g. no override to WARNING) so those lines show up on the next run.

---

## Accuracy vs your KB

| Question | Call 1 | Call 2 |
|----------|--------|--------|
| **Types of Java** | ✓ Correct (Java SE, EE, ME) | ✓ Correct (Java SE, EE, ME) |
| **Fundamental skills** | ✓ Good (Java programming, OOP, frameworks, DBs, Git, Agile) | ✓ Good (Java programming, design & architecture, OOP, build tools, frameworks, relational DBs) |
| **Roles and responsibilities** | ✓ Correct (SDLC, technical issues, design/implement/maintain, analyze requirements) – but played after hang-up | — |
| **“Java developers?”** (follow-up after “What are the skills of”) | — | ✗ Wrong: bot answered with **Junior/Mid/Senior/Architect levels** instead of continuing **skills** |

So in Call 2, the fragment “Java developers?” right after the bot had just given fundamental skills was treated as a new question (“what are Java developers?”) and answered with the level-based section instead of “still talking about skills of Java developers.”

---

## Fix for “Java developers?” follow-up

When the **last assistant message** was about **fundamental skills** (or “skills of Java developers”) and the user then says only **“Java developers?”** or **“of Java developers?”**, treat it as the same topic and answer again from the **fundamental skills** section (or say “As I mentioned, the fundamental skills are…”), not the Junior/Mid/Senior/Architect levels.

Implementing that in the merge/query logic next.
