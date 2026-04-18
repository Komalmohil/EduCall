# Voice Conversation Analysis (2026-02-19, 05:48 call)

## Delay (user message → assistant message)

| # | User question | User @ | Assistant @ | **Delay** |
|---|----------------|--------|-------------|-----------|
| 1 | What are the roles and responsibilities of Java developers? | 05:48:23.28 | 05:49:03.37 | **40.1 s** |
| 2 | What are the fundamental skills of Java developers? | 05:49:08.98 | 05:49:25.20 | **16.2 s** |
| 3 | What makes Java one of the most referred language? *(STT: "referred" = "preferred")* | 05:49:32.38 | 05:49:41.56 | **9.2 s** *(call ended 05:49:41.47; answer sent after hang-up)* |

- **Target:** ≤ 3 s to first audio.
- **Actual:** 16–40 s per turn; one answer arrived after the user had already hung up.
- **Note:** The new pipeline timing logs (Voice RAG keyword/semantic, Voice pipeline LLM first chunk, etc.) do not appear in the snippet you shared—ensure the backend was restarted after adding them so the next run shows where time is spent.

---

## Accuracy vs your KB

| # | Question | Accuracy | Notes |
|---|----------|----------|--------|
| 1 | Roles and responsibilities of Java developers | **Wrong section** | Bot described **experience levels** (Junior / Mid-Level / Senior / Java Architect) instead of the KB section *"Java developers roles and responsibilities"* (contribute to SDLC, identify/resolve technical issues, design/implement/maintain Java apps, analyze requirements, develop/test software, etc.). So retrieval or model chose the wrong part of the KB. |
| 2 | Fundamental skills of Java developers | **Partial** | Mentioned Java programming, OOP, frameworks and tools. KB also lists: design & architecture, Java build tools (Apache, Gradle, etc.), Java framework (Spring, Hibernate, Struts), relational databases, Java testing tools (TestNG, Selenium). Several specifics omitted. |
| 3 | What makes Java one of the most referred/preferred language? | **Wrong** | Bot said *"I don't have information"* even though the KB has *"What makes Java one of the most preferred languages?"* (versatile, platform-independent, strong community, easy to learn, rich APIs). RAG query did include "preferred" and "languages" in keyword search—so either the right chunk was not in the merged top 5, or the LLM ignored it. Also violated the rule not to say "I don't have information." |

---

## Fixes applied in code

1. **"referred" → "preferred" for RAG:** Query expansion now treats "referred" like "preferred" so the phrase *"what makes Java one of the most preferred languages"* is used for retrieval when the user says "referred language."
2. **Prompt:** Added that "referred language" should be interpreted as "preferred language" in context.

---

## Recommendations

1. **Delay:** Restart the backend so the new timing logs appear; run another call and share logs containing `Voice RAG`, `Voice pipeline` to see whether time is in RAG, LLM, or TTS.
2. **Roles vs levels:** In the system prompt when KB context is present, add: *"For 'roles and responsibilities of Java developers' use only the section that lists the bullet points (SDLC, technical issues, design/implement/maintain, etc.), not the Junior/Mid/Senior/Architect level descriptions."*
3. **Never say no information:** When RAG returns the "preferred languages" chunk, the model must not say "I don't have information." Consider re-checking that the "preferred languages" section is in the top chunks when the expanded query is used.
