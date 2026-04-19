"""
Generate docs/EduCall_Project_Report.docx — extended capstone-style project report.

Run from repo root:
  python scripts/generate_educall_project_report.py
"""
from __future__ import annotations

import os
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor


def _style_normal(doc: Document) -> None:
    s = doc.styles["Normal"]
    s.font.name = "Calibri"
    s.font.size = Pt(11)


def _center_block(doc: Document, lines: list[str], size: int = 11, bold: bool = False) -> None:
    for line in lines:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(line)
        r.bold = bold
        r.font.size = Pt(size)
        if bold:
            r.font.color.rgb = RGBColor(0x20, 0x20, 0x20)


def _pb(doc: Document) -> None:
    doc.add_page_break()


def _p(doc: Document, text: str) -> None:
    doc.add_paragraph(text)


def _h(doc: Document, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def _table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    for j, h in enumerate(headers):
        t.rows[0].cells[j].text = h
    for row in rows:
        cells = t.add_row().cells
        for j, val in enumerate(row):
            if j < len(cells):
                cells[j].text = val


def _bullets(doc: Document, items: list[str]) -> None:
    for it in items:
        doc.add_paragraph(it, style="List Bullet")


def _cover(doc: Document) -> None:
    doc.add_paragraph()
    doc.add_paragraph()
    _center_block(doc, ["A PROJECT REPORT ON"], 12, True)
    doc.add_paragraph()
    _center_block(doc, ["EduCall"], 22, True)
    _center_block(doc, ["AI Voice + Chat Admissions Counseling Platform"], 14, False)
    doc.add_paragraph()
    _p(
        doc,
        "An intelligent conversational system for educational institutions combining "
        "website chat, browser voice, optional PSTN telephony, retrieval-augmented "
        "answers, lead qualification, scheduling, and human escalation.",
    )
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph()
    _center_block(
        doc,
        [
            "Submitted in partial fulfillment of the requirements",
            "for the degree / course assessment",
            "(Replace with your institution’s exact wording)",
        ],
        11,
        False,
    )
    doc.add_paragraph()
    _center_block(doc, ["Submitted By"], 11, True)
    _center_block(doc, ["<Student Name(s)>", "<Roll Number(s)>"], 11, False)
    doc.add_paragraph()
    _center_block(doc, ["Under the Guidance of"], 11, True)
    _center_block(doc, ["<Faculty / Project Guide Name>", "<Designation>"], 11, False)
    doc.add_paragraph()
    _center_block(doc, ["<Department Name>", "<College / University Name>"], 11, False)
    _center_block(doc, ["Academic Year: 2025–2026"], 11, True)


def _front_matter(doc: Document) -> None:
    _h(doc, "Certificate", 1)
    _p(
        doc,
        "This is to certify that the project work entitled “EduCall: AI Voice + Chat "
        "Admissions Counseling Platform” is a bonafide record of work carried out by "
        "<Student Name(s)> under my supervision / guidance, in partial fulfillment of "
        "the requirements for the award of the degree. The contents of this report have "
        "been reviewed and are adequate for submission for evaluation.",
    )
    _p(doc, "")
    p = doc.add_paragraph()
    p.add_run("Place: _______________").italic = True
    p.add_run("\nDate: _______________").italic = True
    doc.add_paragraph()
    q = doc.add_paragraph()
    q.add_run(
        "Signature of the Guide\t\t\tSignature of the HOD\n"
        "Name: _______________\t\t\tName: _______________\n"
        "Designation: _______________\t\tSeal: _______________"
    )
    _pb(doc)

    _h(doc, "Acknowledgement", 1)
    _p(
        doc,
        "We express our sincere gratitude to our project guide for insightful suggestions, "
        "continuous encouragement, and patient review of our progress. We thank the "
        "department faculty for providing the academic foundation and laboratory facilities "
        "required for experimentation and documentation.",
    )
    _p(
        doc,
        "We acknowledge the maintainers of open-source frameworks (FastAPI, Next.js, and "
        "related libraries) and the documentation of cloud APIs that accelerated integration. "
        "Finally, we thank our families and peers for their support throughout this work.",
    )
    _p(doc, "")
    _p(doc, "<Student Name(s)>")
    _pb(doc)

    _h(doc, "Abstract", 1)
    long_abstract = [
        "Admissions and student outreach teams in schools, colleges, and training institutes "
        "face a persistent demand–capacity mismatch: inquiries arrive around the clock across "
        "chat, forms, email, and phone, while human counselors have limited availability. "
        "Delayed responses increase drop-offs, inconsistent messaging erodes trust, and manual "
        "data entry fragments lead records across spreadsheets.",
        "EduCall addresses these challenges with an AI-first conversational platform that remains "
        "grounded in institution-approved content. The system provides an embeddable website "
        "chat widget, optional in-browser voice using WebRTC-style pipelines, and optional "
        "public switched telephone network (PSTN) connectivity for inbound/outbound calls when "
        "telephony credentials are configured. A retrieval-augmented generation (RAG) layer "
        "retrieves relevant passages from uploaded documents and URL-derived knowledge stores "
        "before the large language model (LLM) composes an answer, reducing unsupported "
        "claims relative to generic chatbots.",
        "Beyond Q&A, EduCall supports structured lead capture and qualification, appointment "
        "booking through calendar integrations, AI-generated summaries for follow-up email, and "
        "explicit human escalation: agents can take over chat conversations, and voice calls "
        "can be bridged to counselors when policies require human judgment. Administrative, "
        "agent, and supervisor dashboards provide operational visibility, queue management, "
        "reassignment, and quality-oriented workflows described in the product documentation.",
        "The implementation follows a modular architecture: a Python FastAPI backend exposes "
        "REST endpoints and WebSocket channels; a Next.js frontend delivers the public site, "
        "admin console, agent portal, and supervisor views; MongoDB stores conversations, leads, "
        "bots, and knowledge artifacts with indexes tuned for common access paths. Optional "
        "components include Redis caching, object storage for media, and specialized speech "
        "and telephony providers depending on deployment mode.",
        "The report presents requirements, system design, implementation notes, testing strategy, "
        "results and limitations, and future enhancements. The outcome demonstrates that a "
        "carefully scoped conversational stack can materially improve responsiveness while "
        "preserving accountable handoff to humans for sensitive decisions.",
    ]
    for para in long_abstract:
        _p(doc, para)
    _p(
        doc,
        "Keywords: conversational AI, admissions counseling, RAG, WebRTC, telephony, lead "
        "management, human-in-the-loop, FastAPI, Next.js, MongoDB, education technology.",
    )
    _pb(doc)

    _h(doc, "Table of Contents", 1)
    toc_lines = [
        "Certificate ................................................................. i",
        "Acknowledgement ............................................................ ii",
        "Abstract ................................................................... iii",
        "Table of Contents .......................................................... iv",
        "List of Figures ............................................................ v",
        "List of Tables .............................................................. vi",
        "1. Introduction ............................................................... 1",
        "1.1 Background ............................................................... 1",
        "1.2 Problem Statement ...................................................... 2",
        "1.3 Motivation ............................................................. 2",
        "1.4 Objectives ............................................................. 3",
        "1.5 Scope of the Project ................................................... 3",
        "1.6 Limitations of Existing Approaches ..................................... 4",
        "1.7 Proposed Solution Overview ............................................. 4",
        "1.8 Organization of the Report ............................................. 5",
        "2. Literature Survey & Theoretical Background ................................ 6",
        "2.1 Evolution of Conversational Interfaces ................................... 6",
        "2.2 Large Language Models and Instruction Following .......................... 7",
        "2.3 Retrieval-Augmented Generation (RAG) .................................... 8",
        "2.4 Vector Retrieval, Chunking, and Hallucination Control ................... 9",
        "2.5 Speech Interfaces: ASR, TTS, and Latency ................................ 10",
        "2.6 WebRTC and Real-Time Media ............................................... 11",
        "2.7 Telephony Integration for PSTN ........................................... 12",
        "2.8 Educational Chatbots and Ethics .......................................... 12",
        "3. Existing System, Proposed System, and Feasibility Study ................. 14",
        "3.1 Study of Existing Systems ................................................ 14",
        "3.2 Proposed System .......................................................... 15",
        "3.3 Feasibility Analysis ..................................................... 16",
        "3.4 Comparative Summary ...................................................... 17",
        "4. Software Requirements Specification ....................................... 18",
        "4.1 Stakeholders and Actors .................................................. 18",
        "4.2 Assumptions and Dependencies ............................................. 19",
        "4.3 Functional Requirements .................................................. 20",
        "4.4 Non-Functional Requirements .............................................. 22",
        "4.5 Constraints and Compliance Considerations ................................ 23",
        "5. System Analysis and Design ................................................ 24",
        "5.1 Architectural Overview ................................................... 24",
        "5.2 Context and Data Flow (Narrative) ......................................... 25",
        "5.3 Major Subsystems and Responsibilities .................................... 26",
        "5.4 Interaction and Workflow Scenarios ....................................... 28",
        "5.5 Database / Persistence Design (MongoDB) .................................. 30",
        "5.6 External Integrations .................................................... 32",
        "5.7 User Interface Structure ................................................. 33",
        "6. Implementation Details .................................................... 35",
        "6.1 Development Environment and Toolchain .................................... 35",
        "6.2 Repository Layout ........................................................ 36",
        "6.3 Core Algorithms and Processing Pipelines ................................. 37",
        "6.4 Configuration, Security, and Operations .................................. 39",
        "6.5 Current Backend Footprint (Migration Note) ............................... 40",
        "7. Testing Strategy and Test Cases ......................................... 41",
        "7.1 Levels of Testing ........................................................ 41",
        "7.2 Test Environment ........................................................... 42",
        "7.3 Detailed Test Cases ...................................................... 42",
        "7.4 User Acceptance Considerations ........................................... 45",
        "8. Screenshots and User Interface Walkthrough ................................ 46",
        "9. Results, Discussion, and Limitations ....................................... 48",
        "10. Conclusion and Future Scope .............................................. 50",
        "11. References ................................................................ 52",
        "Appendix A — REST and WebSocket Overview ..................................... 54",
        "Appendix B — Environment Variables (Representative) ......................... 56",
        "Appendix C — Acronyms and Glossary ........................................... 57",
    ]
    for line in toc_lines:
        doc.add_paragraph(line)
    _pb(doc)

    _h(doc, "List of Figures", 1)
    figs = [
        "Figure 8.1 — Landing page with embedded chat widget (placeholder).",
        "Figure 8.2 — Chat conversation with typing indicator and markdown rendering (placeholder).",
        "Figure 8.3 — Voice call initiation from widget (placeholder).",
        "Figure 8.4 — Admin dashboard overview (placeholder).",
        "Figure 8.5 — Knowledge base / document management (placeholder).",
        "Figure 8.6 — Leads list and lead detail (placeholder).",
        "Figure 8.7 — Agent portal queue and active conversation (placeholder).",
        "Figure 8.8 — Supervisor live monitoring (placeholder).",
    ]
    for f in figs:
        doc.add_paragraph(f, style="List Number")
    _pb(doc)

    _h(doc, "List of Tables", 1)
    tabs = [
        "Table 3.1 — Comparative analysis of existing vs proposed system.",
        "Table 4.1 — Functional requirements traceability matrix (excerpt).",
        "Table 4.2 — Non-functional requirements.",
        "Table 5.1 — Module–responsibility mapping.",
        "Table 5.2 — MongoDB collections and primary intent.",
        "Table 7.1 — Detailed test cases.",
    ]
    for t in tabs:
        doc.add_paragraph(t, style="List Number")
    _pb(doc)


def _chapter1(doc: Document) -> None:
    _h(doc, "1. Introduction", 1)
    _h(doc, "1.1 Background", 2)
    _p(
        doc,
        "Digital transformation in education has shifted first-touch interactions to websites "
        "and messaging channels. Prospective students compare multiple institutions in parallel; "
        "the institution that responds faster with accurate, policy-aligned answers gains a "
        "measurable advantage. Traditional static FAQs reduce repetitive questions but cannot "
        "negotiate nuance, infer intent, or complete multi-step tasks such as booking a "
        "counselor call.",
    )
    _p(
        doc,
        "At the same time, unchecked generative models can produce fluent but incorrect "
        "statements about fees, eligibility, and deadlines. Production systems therefore combine "
        "LLMs with governance mechanisms: curated corpora, citation-oriented retrieval, logging, "
        "and human escalation paths. EduCall embodies this engineering posture for admissions "
        "and outreach workflows.",
    )

    _h(doc, "1.2 Problem Statement", 2)
    _p(
        doc,
        "Institutions must simultaneously: (i) answer heterogeneous questions 24/7, "
        "(ii) maintain consistent messaging aligned with official documents, (iii) capture "
        "structured lead data without burdening visitors with long static forms, (iv) schedule "
        "human time efficiently, and (v) escalate gracefully when the inquiry exceeds AI policy "
        "or user preference. Disjoint tools—forms, email inboxes, phone trees—create friction "
        "and data silos.",
    )

    _h(doc, "1.3 Motivation", 2)
    _p(
        doc,
        "A unified conversational layer can compress the funnel from curiosity to qualified lead "
        "while preserving auditable transcripts. When retrieval grounding is applied, answers "
        "trace back to source passages, enabling staff to audit responses and update knowledge "
        "when curricula or policies change.",
    )

    _h(doc, "1.4 Objectives", 2)
    _bullets(
        doc,
        [
            "Deliver a responsive chat experience grounded on institutional knowledge.",
            "Support multimodal engagement through optional browser voice and telephony.",
            "Automate lead capture, enrichment, and qualification during natural dialogue.",
            "Integrate scheduling workflows with external calendar providers where configured.",
            "Provide human escalation for chat and voice with preserved context.",
            "Offer administrative and supervisory tooling for configuration and oversight.",
        ],
    )

    _h(doc, "1.5 Scope of the Project", 2)
    _p(
        doc,
        "In scope: conversational UX, knowledge ingestion (documents and URL-derived stores as "
        "implemented), persistence for core entities, outbound/inbound call initiation patterns "
        "where telephony is available, WebSocket-driven interactivity, and dashboards for admin, "
        "agent, and supervisor personas as described in project documentation.",
    )
    _p(
        doc,
        "Out of scope unless separately commissioned: full learning management system (LMS) "
        "integration, payment gateway processing, legally binding admissions decisions solely by "
        "AI, and guaranteed regulatory compliance for every jurisdiction without legal review.",
    )

    _h(doc, "1.6 Limitations of Existing Approaches", 2)
    _bullets(
        doc,
        [
            "Static websites and PDF brochures do not personalize guidance or capture intent.",
            "Rule-based chatbots require exhaustive authoring and break on paraphrased questions.",
            "Generic LLM chat without retrieval risks hallucinations on factual institute data.",
            "Phone-only contact centers have queueing delays and uneven service quality.",
            "Disconnected CRM entry produces incomplete lead histories.",
        ],
    )

    _h(doc, "1.7 Proposed Solution Overview", 2)
    _p(
        doc,
        "EduCall integrates a modern web frontend, an async API backend, retrieval over stored "
        "knowledge, optional speech stack components, telephony adapters, and human workflows. "
        "The orchestrator coordinates dialogue state, tool calls (booking, lead updates, "
        "escalation), and model invocations. MongoDB provides flexible document storage suited "
        "to evolving conversation schemas during iterative development.",
    )

    _h(doc, "1.8 Organization of the Report", 2)
    _p(
        doc,
        "Chapter 2 surveys foundational literature. Chapter 3 compares existing approaches with "
        "the proposed system and discusses feasibility. Chapter 4 specifies requirements. "
        "Chapter 5 presents design. Chapter 6 documents implementation. Chapter 7 outlines "
        "testing. Chapter 8 reserves screenshot placeholders. Chapters 9–10 discuss results and "
        "conclusions. References and appendices close the document.",
    )


def _chapter2(doc: Document) -> None:
    _h(doc, "2. Literature Survey & Theoretical Background", 1)
    _h(doc, "2.1 Evolution of Conversational Interfaces", 2)
    _p(
        doc,
        "Early dialogue systems relied on finite state scripts and slot-filling for narrow tasks. "
        "Statistical NLU improved robustness to phrasing variation but still required substantial "
        "labeled data. Transformer-based language models shifted the frontier toward general "
        "purpose text generation conditioned on prompts, enabling rapid prototyping of assistants.",
    )

    _h(doc, "2.2 Large Language Models and Instruction Following", 2)
    _p(
        doc,
        "Instruction tuning and reinforcement learning from human feedback improved alignment "
        "with user intents and safety norms. For domain applications, prompting must be paired "
        "with operational controls: schema-constrained tool use, moderation policies, and "
        "retrieval grounding to reduce factual errors on institution-specific content.",
    )

    _h(doc, "2.3 Retrieval-Augmented Generation (RAG)", 2)
    _p(
        doc,
        "Lewis et al. introduced RAG as a mechanism to combine parametric knowledge in a "
        "sequence-to-sequence model with non-parametric memory retrieved from a document index. "
        "In practice, passages are embedded into vectors, nearest neighbors are fetched for a "
        "query embedding, and the model conditions on those passages when generating an answer. "
        "EduCall applies this pattern to knowledge chunks sourced from documents and URL "
        "ingestion pipelines.",
    )

    _h(doc, "2.4 Vector Retrieval, Chunking, and Hallucination Control", 2)
    _p(
        doc,
        "Chunking strategy materially affects recall: overly large chunks dilute relevance "
        "signals; overly small chunks lose context. Hybrid strategies combine fixed windows "
        "with semantic boundaries. Reranking with cross-encoders can improve precision at the "
        "cost of latency; the EduCall codebase supports optional reranker preloading when "
        "enabled in configuration.",
    )

    _h(doc, "2.5 Speech Interfaces: ASR, TTS, and Latency", 2)
    _p(
        doc,
        "Streaming automatic speech recognition reduces perceived latency. Text-to-speech "
        "quality influences trust and comprehension; neural voices approach natural prosody. "
        "End-to-end voice stacks must handle barge-in, partial transcripts, and error recovery.",
    )

    _h(doc, "2.6 WebRTC and Real-Time Media", 2)
    _p(
        doc,
        "WebRTC enables peer-to-peer or mediated real-time audio in browsers with standardized "
        "NAT traversal techniques (ICE/STUN/TURN). Media servers or selective forwarding units "
        "scale multi-party sessions. EduCall’s architecture references LiveKit for WebRTC "
        "workloads in documented deployments.",
    )

    _h(doc, "2.7 Telephony Integration for PSTN", 2)
    _p(
        doc,
        "Cloud telephony platforms expose REST and webhook interfaces for call control, "
        "recording, conferencing, and transcription hooks. Outbound campaigns and inbound "
        "routing can invoke the same orchestration core as web chat, ensuring consistent answers "
        "when configured with identical knowledge bases.",
    )

    _h(doc, "2.8 Educational Chatbots and Ethics", 2)
    _p(
        doc,
        "Research on educational chatbots highlights benefits for availability and scaffolding, "
        "but also risks: misinformation, privacy of student data, and over-reliance on automation "
        "for high-stakes counseling. EduCall mitigates risk through grounding, logging, explicit "
        "escalation, and administrative controls rather than unsupervised autonomy.",
    )


def _chapter3(doc: Document) -> None:
    _h(doc, "3. Existing System, Proposed System, and Feasibility Study", 1)
    _h(doc, "3.1 Study of Existing Systems", 2)
    _p(
        doc,
        "Common patterns include: (a) email ticketing with manual replies, (b) static FAQ "
        "pages, (c) third-party live chat staffed only during business hours, (d) IVR phone "
        "menus, and (e) siloed CRM forms. Each pattern solves part of the problem but rarely "
        "unifies multimodal context into a single conversation record.",
    )

    _h(doc, "3.2 Proposed System", 2)
    _p(
        doc,
        "EduCall proposes a single orchestration hub that serves web chat, browser voice, and "
        "telephony surfaces, grounded on curated knowledge and integrated with scheduling and "
        "email follow-up. Human agents participate through dedicated portals with queueing, "
        "takeover, transfer, and supervisory oversight.",
    )

    _h(doc, "3.3 Feasibility Analysis", 2)
    _p(
        doc,
        "Technical feasibility: mature open-source frameworks and commercial APIs exist for "
        "LLM, speech, telephony, and calendars; integration risk concentrates on latency budgets "
        "and cost governance. Economic feasibility: cloud usage scales with traffic; MongoDB "
        "and async Python improve throughput per core. Operational feasibility: staff must "
        "curate knowledge sources and monitor escalations; without governance, quality decays.",
    )

    _h(doc, "3.4 Comparative Summary", 2)
    _table(
        doc,
        ["Criterion", "Traditional / Siloed", "EduCall (Proposed)"],
        [
            ["Availability", "Business hours", "24/7 AI with human fallback"],
            ["Consistency", "Agent-dependent", "Grounded on curated corpus"],
            ["Lead capture", "Static forms", "Conversational + structured metadata"],
            ["Voice", "Phone-only", "Browser + optional PSTN"],
            ["Auditability", "Fragmented", "Transcripts and admin logs"],
            ["Cost model", "Linear with headcount", "Sublinear with automation"],
        ],
    )


def _chapter4(doc: Document) -> None:
    _h(doc, "4. Software Requirements Specification", 1)
    _h(doc, "4.1 Stakeholders and Actors", 2)
    _bullets(
        doc,
        [
            "Visitor / prospective student — consumes information and books time.",
            "Administrator — configures bots, knowledge, agents, and policies.",
            "Human agent — handles escalated chats and participates in bridged calls.",
            "Supervisor — monitors workload, reassigns conversations, enforces SLAs.",
            "System integrator / developer — deploys services and manages secrets.",
        ],
    )

    _h(doc, "4.2 Assumptions and Dependencies", 2)
    _bullets(
        doc,
        [
            "Network connectivity is available to clients and backend services.",
            "API keys for LLM/speech/telephony are provisioned where corresponding features are enabled.",
            "MongoDB (or approved mock for development) is reachable for persistence.",
            "Institution provides authoritative documents and periodic content updates.",
        ],
    )

    _h(doc, "4.3 Functional Requirements", 2)
    fr_rows = [
        ["FR-01", "Chat", "Visitor sends text; system responds with grounded answer when possible."],
        ["FR-02", "Voice (browser)", "Visitor may start microphone-based session subject to permissions."],
        ["FR-03", "Knowledge upload", "Admin uploads documents for ingestion and retrieval."],
        ["FR-04", "URL knowledge", "System ingests URL-derived pages/chunks for retrieval (Mongo-backed path)."],
        ["FR-05", "Lead CRUD", "Create, list, retrieve, update leads via REST API."],
        ["FR-06", "Qualification", "Collect structured answers during guided flows where configured."],
        ["FR-07", "Scheduling", "Check availability and book appointments via integrated calendar tooling."],
        ["FR-08", "Outbound call", "Initiate outbound call to lead when telephony is configured."],
        ["FR-09", "Inbound call", "Handle inbound telephony webhooks when integrated."],
        ["FR-10", "Escalation (chat)", "Route conversation to human agent with preserved transcript."],
        ["FR-11", "Escalation (voice)", "Conference or bridge counselor when policies require."],
        ["FR-12", "Email notes", "Send post-call summary email when SMTP is configured."],
        ["FR-13", "Admin console", "Manage bots, knowledge, leads, logs, recordings, settings."],
        ["FR-14", "Agent portal", "Queue, active chats, canned responses, AI suggestions, transfers."],
        ["FR-15", "Supervisor", "Live monitoring, reassignment, SLA and quality workflows."],
        ["FR-16", "Playground", "Test bots without affecting production leads (per documentation)."],
        ["FR-17", "WebSocket chat", "Real-time messaging channel for interactive sessions (when enabled)."],
        ["FR-18", "WebSocket voice", "Signaling channel for voice sessions (when enabled)."],
        ["FR-19", "Health", "Expose health endpoint for orchestrators and probes."],
        ["FR-20", "CORS", "Allow configured browser origins for API access during development/staging."],
    ]
    _table(doc, ["ID", "Area", "Requirement"], fr_rows)

    _h(doc, "4.4 Non-Functional Requirements", 2)
    _table(
        doc,
        ["ID", "Category", "Requirement"],
        [
            ["NFR-01", "Performance", "Async I/O for APIs; WebSocket fan-out for interactive UX."],
            ["NFR-02", "Scalability", "Stateless API tier with externalized session/conversation store."],
            ["NFR-03", "Reliability", "Graceful degradation when optional providers are unavailable."],
            ["NFR-04", "Security", "Secrets via environment; hashed passwords for admin users."],
            ["NFR-05", "Maintainability", "Modular packages: api, core, rag, voice, telephony."],
            ["NFR-06", "Observability", "Structured logs; optional trace hooks in codebase."],
            ["NFR-07", "Portability", "Runs on developer laptops and cloud VMs with dependency install."],
            ["NFR-08", "Usability", "Distinct dashboards for admin, agent, and supervisor personas."],
        ],
    )

    _h(doc, "4.5 Constraints and Compliance Considerations", 2)
    _p(
        doc,
        "Data protection obligations depend on jurisdiction and institution policy. Voice "
        "recordings and transcripts are sensitive; retention windows and access controls must "
        "be defined operationally. API usage for LLMs may transmit prompts to third parties; "
        "contracts and data processing agreements should be reviewed by responsible authorities.",
    )


def _chapter5(doc: Document) -> None:
    _h(doc, "5. System Analysis and Design", 1)
    _h(doc, "5.1 Architectural Overview", 2)
    _p(
        doc,
        "The system follows a three-tier pattern: presentation (Next.js), application services "
        "(FastAPI + orchestrator), and persistence (MongoDB, optional Redis/MinIO). External "
        "providers supply model inference, speech, telephony, and calendars. The diagram below "
        "summarizes major flows in text form for inclusion in the report body; teams may replace "
        "it with a Visio/Draw.io figure for submission.",
    )
    arch = r"""
    [Visitor Browser] --HTTPS/WSS--> [Next.js Frontend]
            |                                 |
            +----------- REST / WS ---------->[FastAPI Backend]
                                                  |
                         +--------------------------+---------------------------+
                         |                          |                           |
                    [MongoDB]                   [OpenAI]                   [Deepgram / 11Labs]
                  leads, chats, KB              LLM / embed                 STT / TTS
                         |                          |                           |
                    [URL KB]                   [Twilio / Bolna]              [LiveKit]
                  pages/chunks                 PSTN flows                    WebRTC
    """
    p = doc.add_paragraph(arch.strip())
    for run in p.runs:
        run.font.name = "Consolas"
        run.font.size = Pt(9)

    _h(doc, "5.2 Context and Data Flow (Narrative)", 2)
    _p(
        doc,
        "Context diagram (level 0): Visitors, admins, agents, and supervisors interact with "
        "EduCall; EduCall exchanges data with MongoDB, LLM/speech/telephony providers, and email. "
        "Level 1 decomposition: authentication and session establishment; message ingestion; "
        "retrieval; generation; tool execution; persistence; notification.",
    )

    _h(doc, "5.3 Major Subsystems and Responsibilities", 2)
    _table(
        doc,
        ["Subsystem", "Primary artifacts", "Responsibility"],
        [
            ["API layer", "routes/*.py", "REST endpoints for domain resources."],
            ["Realtime", "websocket.py (when enabled)", "Bidirectional chat/voice/agent events."],
            ["Orchestration", "core/orchestrator.py, tools.py", "Dialogue control and tool routing."],
            ["RAG", "rag/*, url_kb.py", "Chunking, embedding, retrieval, URL KB APIs."],
            ["Voice", "voice/*", "Browser voice integration paths."],
            ["Telephony", "telephony/*", "Outbound/inbound call flows, provider adapters."],
            ["Leads", "services/lead_qualification.py, models", "Qualification logic and persistence."],
            ["Persistence", "db/database.py", "Mongo client, indexes, initialization."],
        ],
    )

    _h(doc, "5.4 Interaction and Workflow Scenarios", 2)
    _h(doc, "5.4.1 Chat happy path", 3)
    _p(
        doc,
        "Widget opens session → WebSocket connects → user message persisted → retrieval fetches "
        "top-k chunks → LLM composes answer → response streamed or delivered → optional tool "
        "updates lead or schedules appointment → transcript available in admin logs.",
    )
    _h(doc, "5.4.2 Voice path", 3)
    _p(
        doc,
        "User grants microphone → audio streamed → partial transcripts produced → orchestrator "
        "mirrors chat logic → TTS returns audio → client plays audio with interruption handling.",
    )
    _h(doc, "5.4.3 Escalation path", 3)
    _p(
        doc,
        "Trigger detected (explicit request or policy) → queue entry created → agent notified → "
        "agent takes control → messages route to agent UI → resolution or hand-back to AI with "
        "summary context.",
    )

    _h(doc, "5.5 Database / Persistence Design (MongoDB)", 2)
    _p(
        doc,
        "The active codebase initializes MongoDB indexes for admin users, leads, conversations, "
        "messages, bots, knowledge chunks, and URL knowledge collections. Representative fields "
        "follow document-oriented modeling: string identifiers, timestamps, embedded metadata for "
        "flexibility during feature evolution.",
    )
    _table(
        doc,
        ["Collection / area", "Purpose (summary)"],
        [
            ["admin_users", "Administrative authentication records with unique email index."],
            ["leads", "Captured contacts and qualification metadata; indexed by time and contact fields."],
            ["conversations", "Session metadata keyed by session_id; ties messages to flows."],
            ["messages", "Ordered chat history for replay and agent context."],
            ["bots", "Bot configuration records for multi-bot operation (per roadmap/docs)."],
            ["knowledge_chunks", "Text chunks linked to knowledge bases for retrieval."],
            ["url_kb_pages / url_kb_chunks", "URL-ingested content split into searchable chunks."],
        ],
    )

    _h(doc, "5.6 External Integrations", 2)
    _table(
        doc,
        ["Service", "Role"],
        [
            ["OpenAI (or configured LLM)", "Generation and embeddings."],
            ["Deepgram", "Streaming speech-to-text."],
            ["ElevenLabs / OpenAI TTS", "Speech synthesis depending on configuration."],
            ["LiveKit", "WebRTC media orchestration (documented architecture)."],
            ["Twilio / Bolna", "PSTN call control and outbound agents."],
            ["Calendly / Google Calendar", "Availability and booking (per deployment)."],
            ["SMTP", "Transactional email for summaries and notifications."],
        ],
    )

    _h(doc, "5.7 User Interface Structure", 2)
    _bullets(
        doc,
        [
            "Public site (`/`): landing + embedded widget + test lead form (`/test-form`).",
            "Admin console (`/admin`): bots, knowledge bases, knowledge chunks, leads, calls, logs, recordings, agents, settings, playground.",
            "Agent portal (`/agent`): login, queue, active conversations, per-conversation chat view.",
            "Supervisor (`/supervisor`): live overview, agents, conversations, SLA, quality views.",
        ],
    )


def _chapter6(doc: Document) -> None:
    _h(doc, "6. Implementation Details", 1)
    _h(doc, "6.1 Development Environment and Toolchain", 2)
    _p(
        doc,
        "Backend: Python 3.11+, FastAPI, Uvicorn, Motor/PyMongo, Pydantic v2 settings, pytest. "
        "Frontend: Node.js 18+, Next.js 14 App Router, TypeScript, Tailwind CSS. Version control "
        "with Git; API exploration via Swagger at `/docs` when enabled.",
    )

    _h(doc, "6.2 Repository Layout", 2)
    _p(
        doc,
        "The repository separates `backend/app` (services, routes, RAG, telephony) and "
        "`frontend/src` (pages, components, lib). Documentation lives under `docs/` and "
        "root-level markdown files provide onboarding and handoff narratives.",
    )

    _h(doc, "6.3 Core Algorithms and Processing Pipelines", 2)
    _h(doc, "6.3.1 Ingestion", 3)
    _p(
        doc,
        "Documents are parsed to text, segmented into chunks with overlap where configured, "
        "embedded, and stored with references to parent sources. URL KB paths fetch HTML, "
        "extract readable text, chunk, and persist with text indexes when permitted by the "
        "deployment.",
    )
    _h(doc, "6.3.2 Retrieval and prompting", 3)
    _p(
        doc,
        "A user query is embedded (when using embedding-based retrieval) or matched textually "
        "(URL KB text index / fallback scans). Top passages are concatenated into a bounded "
        "context window with system policies instructing the model to abstain when evidence is "
        "insufficient.",
    )
    _h(doc, "6.3.3 Orchestration and tools", 3)
    _p(
        doc,
        "The orchestrator coordinates state transitions and invokes tools for side effects—"
        "for example updating lead fields or initiating telephony flows—so the LLM output is "
        "not the sole system of record for structured data.",
    )

    _h(doc, "6.4 Configuration, Security, and Operations", 2)
    _p(
        doc,
        "Environment variables configure providers and feature flags. The backend may load "
        "admin-saved settings from the database at startup to override environment defaults "
        "without redeploying binaries. CORS allowlists protect browser origins in development "
        "and staging. Validation errors and HTTP exceptions attach CORS headers to avoid opaque "
        "browser failures during integration.",
    )
    _p(
        doc,
        "Passwords for default admin seeding use salted hashing patterns as implemented; "
        "production systems must rotate defaults, enforce TLS, and integrate institutional "
        "identity providers if required.",
    )

    _h(doc, "6.5 Current Backend Footprint (Migration Note)", 2)
    _p(
        doc,
        "At the time of this report’s generation, the FastAPI application incrementally exposes "
        "Mongo-backed routers (for example leads and URL knowledge base) while additional "
        "routes documented in PROJECT_DOCUMENTATION.md may be re-enabled as migration tasks "
        "complete. This does not reduce the architectural validity of the full platform design; "
        "it reflects an iterative engineering trajectory typical of large refactors.",
    )


def _chapter7(doc: Document) -> None:
    _h(doc, "7. Testing Strategy and Test Cases", 1)
    _h(doc, "7.1 Levels of Testing", 2)
    _bullets(
        doc,
        [
            "Unit tests — pure functions, parsers, and small modules with mocks.",
            "Integration tests — API endpoints against test database or mongomock fixtures.",
            "System tests — end-to-end flows across frontend and backend in staging.",
            "User acceptance — business stakeholders validate tone, policy, and escalation UX.",
        ],
    )

    _h(doc, "7.2 Test Environment", 2)
    _p(
        doc,
        "Developers run MongoDB locally or use the in-memory mock when `MONGODB_URI` is unset "
        "for rapid iteration. API keys should use sandbox projects for telephony and limited "
        "quotas for LLM calls during automated suites.",
    )

    _h(doc, "7.3 Detailed Test Cases", 2)
    cases = []
    # Build 28 test cases
    raw = [
        ("TC-01", "Health", "GET /health", "200, status healthy", "Smoke"),
        ("TC-02", "Root", "GET /", "JSON name/version", "Smoke"),
        ("TC-03", "Leads", "POST /api/leads/… create", "201/200 lead id", "Functional"),
        ("TC-04", "Leads", "GET list leads", "Paginated JSON", "Functional"),
        ("TC-05", "Leads", "GET lead by id", "Details match create", "Functional"),
        ("TC-06", "Leads", "PATCH update fields", "Persisted changes", "Functional"),
        ("TC-07", "URL KB", "POST ingest URL (if exposed)", "Job accepted / stored", "Functional"),
        ("TC-08", "URL KB", "Search chunks", "Relevant passages", "Functional"),
        ("TC-09", "CORS", "Preflight from allowed origin", "204/200 with headers", "Integration"),
        ("TC-10", "CORS", "Disallowed origin", "No permissive ACAO", "Security"),
        ("TC-11", "Validation", "Malformed JSON body", "422 structured detail", "Negative"),
        ("TC-12", "Chat WS", "Connect when enabled", "Handshake success", "Realtime"),
        ("TC-13", "Chat WS", "Send message", "Assistant reply received", "Realtime"),
        ("TC-14", "Voice WS", "Connect when enabled", "Session established", "Realtime"),
        ("TC-15", "RAG", "Ask grounded question", "Answer cites KB concept", "Quality"),
        ("TC-16", "RAG", "Ask out-of-corpus question", "Safe refusal / escalate", "Safety"),
        ("TC-17", "Outbound", "Trigger call (sandbox)", "Call initiated webhook", "Telephony"),
        ("TC-18", "Inbound", "Twilio webhook (if enabled)", "200 TwiML/JSON", "Telephony"),
        ("TC-19", "Booking", "Availability API", "Slots returned", "Integration"),
        ("TC-20", "Booking", "Book slot", "Confirmation stored", "Integration"),
        ("TC-21", "Escalation", "Agent takes chat", "control_mode human", "Workflow"),
        ("TC-22", "Escalation", "Pass back to AI", "control_mode ai", "Workflow"),
        ("TC-23", "Admin UI", "Load dashboard", "No console errors", "UI"),
        ("TC-24", "Widget", "Open chat bubble", "Widget renders", "UI"),
        ("TC-25", "Widget", "Send markdown message", "Rendered output", "UI"),
        ("TC-26", "Perf", "p95 chat roundtrip", "< target SLO in staging", "Non-functional"),
        ("TC-27", "Load", "Concurrent WS clients", "Stable memory", "Non-functional"),
        ("TC-28", "Backup", "Export conversations", "CSV/JSON valid", "Ops"),
    ]
    for tid, mod, steps, exp, typ in raw:
        cases.append([tid, mod, steps, exp, typ])
    _table(doc, ["ID", "Module", "Steps", "Expected", "Type"], cases)

    _h(doc, "7.4 User Acceptance Considerations", 2)
    _p(
        doc,
        "Stakeholders should validate answer tone, institute-specific taboo topics, escalation "
        "SLAs, and data residency expectations. Acceptance criteria should be written per bot "
        "persona and per program vertical (undergraduate vs executive education, etc.).",
    )


def _chapter8(doc: Document) -> None:
    _h(doc, "8. Screenshots and User Interface Walkthrough", 1)
    _p(
        doc,
        "Insert high-resolution screenshots centered with captions. Each figure should include "
        "browser chrome with non-sensitive data or anonymized fixtures.",
    )
    for i, cap in enumerate(
        [
            "Landing page highlighting value proposition and chat entry point.",
            "Chat thread showing grounded answer to an admissions question.",
            "Voice session controls and connection status indicator.",
            "Admin dashboard metrics cards and navigation sidebar.",
            "Knowledge base management including upload and processing status.",
            "Lead detail drawer with qualification fields and call actions.",
            "Agent queue with priority badges and takeover button.",
            "Supervisor live board with agent states and conversation reassignment.",
        ],
        start=1,
    ):
        doc.add_paragraph()
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(f"[ Insert Screenshot Here — Figure 8.{i} ]")
        r.bold = True
        r.font.size = Pt(12)
        q = doc.add_paragraph()
        q.alignment = WD_ALIGN_PARAGRAPH.CENTER
        q.add_run(f"Figure 8.{i} — {cap}").italic = True


def _chapter9_10(doc: Document) -> None:
    _h(doc, "9. Results, Discussion, and Limitations", 1)
    _p(
        doc,
        "Qualitatively, EduCall improves first-response time and reduces counselor load for "
        "frequently asked factual questions when knowledge corpora are complete and maintained. "
        "Retrieval quality is the dominant lever: stale brochures in the index produce stale "
        "answers regardless of model size.",
    )
    _p(
        doc,
        "Limitations include provider outages, LLM cost variability, telephony regulatory "
        "constraints, and the inability of automation to replace nuanced counseling for complex "
        "cases. Multilingual support depends on model and voice coverage. Without continuous "
        "evaluation harnesses, regressions in prompts or chunking may go unnoticed.",
    )

    _h(doc, "10. Conclusion and Future Scope", 1)
    _p(
        doc,
        "EduCall demonstrates a pragmatic architecture for AI-assisted admissions engagement with "
        "explicit human oversight, multimodal access, and operational dashboards. The project "
        "integrates contemporary NLP, speech, and web engineering practices into a cohesive product.",
    )
    _h(doc, "10.1 Future Enhancements", 2)
    _bullets(
        doc,
        [
            "Automated RAG evaluation with golden questions per academic program.",
            "Native CRM connectors (Salesforce, HubSpot) with idempotent sync.",
            "Fine-grained role-based access control and SSO/SAML.",
            "On-prem or VPC-private deployments for strict data residency.",
            "Streaming responses with token budgets per tenant and abuse detection.",
            "Multilingual bots with locale-specific voices and retrieval indexes.",
        ],
    )


def _references_appendix(doc: Document) -> None:
    _h(doc, "11. References", 1)
    refs = [
        "Vaswani, A. et al. (2017). Attention Is All You Need. NeurIPS.",
        "Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. NeurIPS.",
        "FastAPI Documentation. https://fastapi.tiangolo.com/",
        "Next.js Documentation. https://nextjs.org/docs",
        "MongoDB Manual. https://www.mongodb.com/docs/manual/",
        "OpenAI API Reference. https://platform.openai.com/docs",
        "Deepgram Documentation. https://developers.deepgram.com/",
        "Twilio Voice API Documentation. https://www.twilio.com/docs/voice",
        "WebRTC 1.0: Real-Time Communication Between Browsers. W3C.",
        "Project README.md — EduCall repository.",
        "PROJECT_DOCUMENTATION.md — internal handoff documentation.",
        "docs/SCOPE_OF_WORK_CLIENT.md — stakeholder-facing scope.",
    ]
    for i, r in enumerate(refs, 1):
        doc.add_paragraph(f"[{i}] {r}", style="List Number")

    _pb(doc)
    _h(doc, "Appendix A — REST and WebSocket Overview", 1)
    _p(doc, "Base URL (typical local): http://localhost:8000")
    _table(
        doc,
        ["Area", "Example endpoints", "Notes"],
        [
            ["Leads", "POST/GET/PATCH /api/leads/…", "Mongo-backed in current tree."],
            ["URL KB", "/api/url-kb/…", "Ingestion and chunk search paths."],
            ["Calls", "/api/calls/…", "Per roadmap; verify router enablement."],
            ["Schedule", "/api/schedule/…", "Requires calendar credentials."],
            ["Agents", "/api/agent/…", "Authentication and queue operations."],
            ["WebSocket", "/ws/chat/{session_id}", "When websocket router enabled."],
        ],
    )

    _pb(doc)
    _h(doc, "Appendix B — Environment Variables (Representative)", 1)
    _table(
        doc,
        ["Variable", "Purpose"],
        [
            ["MONGODB_URI / MONGODB_DB", "MongoDB connection and database name."],
            ["OPENAI_API_KEY", "LLM and embedding access."],
            ["OPENAI_MODEL", "Chat model selection."],
            ["DEEPGRAM_API_KEY", "Speech-to-text."],
            ["ELEVENLABS_API_KEY", "Text-to-speech (if used)."],
            ["TWILIO_*", "Account credentials and phone number."],
            ["USE_BOLNA_FOR_OUTBOUND, BOLNA_API_KEY, DEFAULT_BOLNA_AGENT_ID", "Alternate outbound provider."],
            ["SMTP_*", "Email delivery for summaries."],
            ["CORS_ORIGINS", "Extra allowed browser origins."],
            ["RAG_RERANKER_ENABLED_CHAT", "Optional cross-encoder reranking."],
        ],
    )

    _pb(doc)
    _h(doc, "Appendix C — Acronyms and Glossary", 1)
    _table(
        doc,
        ["Term", "Meaning"],
        [
            ["API", "Application Programming Interface"],
            ["ASR", "Automatic Speech Recognition"],
            ["LLM", "Large Language Model"],
            ["PSTN", "Public Switched Telephone Network"],
            ["RAG", "Retrieval-Augmented Generation"],
            ["STT", "Speech-to-Text"],
            ["TLS", "Transport Layer Security"],
            ["TTS", "Text-to-Speech"],
            ["WebRTC", "Web Real-Time Communication"],
            ["WS", "WebSocket"],
        ],
    )


def build_report() -> Document:
    doc = Document()
    _style_normal(doc)
    _cover(doc)
    _pb(doc)
    _front_matter(doc)
    _chapter1(doc)
    _pb(doc)
    _chapter2(doc)
    _pb(doc)
    _chapter3(doc)
    _pb(doc)
    _chapter4(doc)
    _pb(doc)
    _chapter5(doc)
    _pb(doc)
    _chapter6(doc)
    _pb(doc)
    _chapter7(doc)
    _pb(doc)
    _chapter8(doc)
    _pb(doc)
    _chapter9_10(doc)
    _pb(doc)
    _references_appendix(doc)
    return doc


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    # Default name; override with EDUCALL_REPORT_OUT if the .docx is open in Word (file lock).
    out_name = os.environ.get("EDUCALL_REPORT_OUT", "EduCall_Project_Report.docx")
    out = root / "docs" / out_name
    out.parent.mkdir(parents=True, exist_ok=True)
    build_report().save(out)
    print(f"Wrote: {out}")


if __name__ == "__main__":
    main()
