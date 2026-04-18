# Scope of Work  
## AI Voice & Chat Lead Handling System

---

**Document type:** Scope of Work (Client-Facing)  
**Audience:** Client / Business stakeholders (non-technical)  
**Purpose:** Define the system delivered, what is in scope, and what is expected of both parties.

---

### Table of Contents

1. [Introduction](#1-introduction)  
2. [Scope of Services](#2-scope-of-services)  
3. [Deliverables](#3-deliverables)  
4. [How the System Works](#4-how-the-system-works)  
5. [Third-Party Services Used](#5-third-party-services-used)  
6. [Out of Scope](#6-out-of-scope)  
7. [Client Responsibilities](#7-client-responsibilities)  
8. [Optional Future Work](#8-optional-future-work)

---

## 1. Introduction

This Scope of Work describes the **AI Voice & Chat Lead Handling System** (the “System”) delivered under this engagement. The System is an AI-powered customer contact platform that serves as your business’s first point of contact for website visitors and callers.

**What the System does:**

- Answers questions using content you provide (documents, website pages, FAQs).
- Conducts real-time chat and voice conversations (in the browser and over the phone).
- Captures lead information and qualification details through conversation.
- Books appointments using your calendar (Calendly).
- Hands off to your human team when a visitor or caller needs a live person (by chat or by phone).

**Business benefits:**

- **24/7 availability** — The AI responds around the clock without additional staff.
- **Faster response** — Visitors and callers get immediate answers.
- **Consistent messaging** — Answers are based on the same, up-to-date content you provide.
- **Automatic lead capture** — Contact and qualification data are captured during the conversation.
- **Fewer missed opportunities** — Inbound and outbound calls are handled by the same AI, with the option to transfer to a human when needed.

This document is written in plain language and avoids technical jargon. It defines what has been built, what you will receive, and what is excluded from this engagement.

---

## 2. Scope of Services

The following describes the **in-scope** features and capabilities of the System. All items below are implemented and delivered as part of this engagement.

### 2.1 Customer-Facing Features

| Feature | Description |
|--------|-------------|
| **Website chat** | A floating chat window for your website. Visitors type messages and receive instant AI replies based on your content. Includes typing indicators and a “Call” button to switch to voice in the browser. |
| **Browser voice** | From the chat widget, visitors can talk using their device’s microphone. The AI listens and speaks back; no phone number is required for the visitor. |
| **Phone calls (inbound)** | When someone calls your business number, the same AI answers and conducts the conversation. |
| **Phone calls (outbound)** | You can trigger an AI call to a lead (e.g. from the admin or after a form submission). The System dials the lead and the AI runs the conversation (e.g. qualification or booking). |
| **Lead capture** | The System creates and updates lead records when contact details (name, email, phone, company) are shared in chat or via a form. Qualification answers (e.g. project type, timeline, budget) can be collected and stored on the lead. |
| **Appointment booking** | The AI checks available times (via your calendar) and books an appointment for the visitor or caller. Bookings are recorded on the lead and synced with Calendly. |
| **Handoff to human** | When the AI cannot help or the person asks for a human, the conversation can escalate: by **chat** (an agent takes over in the Agent Portal) or by **phone** (caller is placed in a conference and an agent’s phone is rung to join the call). |

### 2.2 Knowledge & Content

| Feature | Description |
|--------|-------------|
| **Document upload** | Upload documents (e.g. PDF, Word, text) so the AI can answer using your products, services, and policies. |
| **Website content** | Add content by providing a URL; the System pulls in that content for the AI to use. |
| **Manual text & FAQs** | Add or paste text and FAQ entries directly. |
| **Knowledge bases** | Content is organized into knowledge bases. You choose which “bot” uses which knowledge base. The AI searches this content when answering. |

### 2.3 Bots

| Feature | Description |
|--------|-------------|
| **Multiple bots** | Create several bots, each with its own name, tone, and settings. |
| **Per-bot configuration** | Customize greeting, fallback messages, and escalation messages per bot. Each bot can use different knowledge bases and escalation rules (e.g. which agents, assignment method, timeouts). |

### 2.4 Human Agent Tools

| Feature | Description |
|--------|-------------|
| **Agent portal** | Dedicated login (email/password) for your team members who handle escalated conversations. |
| **Escalation queue** | Agents see a list of conversations waiting for a human and can take control of a chat. |
| **Active conversations** | Agents see their current conversations and can send messages, use pre-written (canned) responses, and request AI-suggested replies. |
| **Hand back to AI** | When finished, the agent can pass the conversation back to the AI and add a short summary so the AI can continue in context. |
| **Transfer** | An agent can request to transfer a conversation to another agent; the receiving agent can accept or decline. |
| **Availability** | Agents can set their status (e.g. available or away). |

### 2.5 Supervisor Tools

| Feature | Description |
|--------|-------------|
| **Live view** | Supervisors see which agents are online, busy, or away and which conversations they are handling. |
| **Conversation list** | All active and queued conversations are visible; supervisors can reassign a conversation to a different agent. |
| **Whisper** | A supervisor can send a private message to an agent during a conversation (not visible to the customer), e.g. for coaching or hints. |
| **Service level (SLA)** | The System can track targets (e.g. first response time, resolution time) and show warnings or breaches. |
| **Quality ratings** | Supervisors can rate agent conversations (e.g. score and feedback) for training and performance. |
| **Force offline** | A supervisor can set an agent to offline when needed. |

### 2.6 Voice & Follow-Up

| Feature | Description |
|--------|-------------|
| **Call recordings** | Voice calls can be recorded; recordings and, where supported, transcripts are available in the admin area. |
| **Call notes by email** | After a call, the System can send an email summary (e.g. to a manager or the lead) using your email settings. |

### 2.7 Training & Improvement (Fine-Tuning)

| Feature | Description |
|--------|-------------|
| **Review conversations** | Review past conversations and mark AI replies as approved or in need of improvement. |
| **Improve responses** | Edit or improve an AI reply and save it as training data. The System stores and manages this data for future model improvement. Applying this data to a live AI model may require separate steps or services. |

### 2.8 Admin & Testing

| Feature | Description |
|--------|-------------|
| **Playground** | Test a bot in a separate window without creating real leads or conversations. |
| **Chat logs** | Browse and search past conversations and read full transcripts. |
| **Recordings** | View call recordings and transcripts (where available). |
| **Settings** | View and adjust system settings (e.g. business hours). Sensitive values (e.g. keys) are masked. |

---

## 3. Deliverables

The Client will receive the following as part of this engagement.

| # | Deliverable | Description |
|---|-------------|-------------|
| 1 | **Working System** | The full application: website with chat widget, Admin Dashboard, Agent Portal, and Supervisor Dashboard, plus backend services that power chat, voice, leads, booking, and escalations. |
| 2 | **Admin Dashboard** | A single place to: view dashboard metrics; manage bots (create, edit, prompts, knowledge bases, escalation); manage human agents and assign them to bots; create knowledge bases and add sources (files, URLs, manual text, FAQs); manage leads (list, view, edit, trigger outbound call); view call history and chat logs; access recordings; manage fine-tuning data; use the Playground; and adjust settings. |
| 3 | **Agent Portal** | Login, escalation queue, active conversations list, and a chat screen per conversation (history, send message, canned responses, AI suggestions, transfer, pass back to AI). |
| 4 | **Supervisor Dashboard** | Live overview (agents, queue, conversations), agent status, conversation list with reassignment, SLA view and configuration, and quality ratings. |
| 5 | **Website & Widget** | Landing/demo page with the chat widget and a test lead form for submitting sample leads. |
| 6 | **Documentation & Setup** | Setup and run instructions (e.g. using Docker and environment variables) and an example environment file listing required keys and options. |
| 7 | **Integrations (as implemented)** | The System is built to connect to: your phone provider (Twilio) for inbound/outbound calls and escalation; your calendar (Calendly) for availability and booking; your email (SMTP) for call notes; and AI/voice services as described in Section 5. |

---

## 4. How the System Works

### 4.1 Chat on Your Website

1. A visitor opens your site and sees the chat bubble.  
2. They open the chat and may receive an automatic greeting from the bot.  
3. They type a question; the System looks up your content and the AI sends a reply.  
4. If they click “Call,” a voice session starts in the browser: they speak, the System turns speech to text, the AI answers, and the answer is turned back into speech.  
5. If they ask for a human, the conversation can escalate: it enters a queue, an agent takes over in the Agent Portal, and the agent can later hand back to the AI with a summary.

### 4.2 Phone Calls

- **Inbound:** A caller dials your business number. The System connects them to the AI. If they ask for a person, the System can place them in a conference and ring an agent’s phone to join.  
- **Outbound:** From the Admin (e.g. “Call now” on a lead), you start a call. The System dials the lead and the AI runs the conversation (e.g. greeting, qualification, booking, or escalation as configured).

### 4.3 Booking an Appointment

1. The visitor or caller indicates they want to book a meeting.  
2. The AI fetches available slots from your calendar (Calendly).  
3. The AI offers times; the person chooses one.  
4. The AI books that slot and records it on the lead; confirmations can be sent per your setup.

### 4.4 Lead Capture

1. When contact details are shared in conversation (or via the test lead form), the System creates or updates a lead with name, email, phone, company, and any qualification answers.  
2. Leads are viewable and editable in the Admin under Leads.

---

## 5. Third-Party Services Used

The System uses the following external services. The Client (or their IT team) is responsible for obtaining accounts and keys where required. Costs and terms are between the Client and each provider.

| Purpose | Service | What it does (plain language) |
|--------|---------|------------------------------|
| AI replies & understanding | OpenAI | Powers the bot’s written and spoken answers and helps it search your content. |
| Speech to text | Deepgram | Converts the caller’s or visitor’s speech into text for the AI. |
| Text to speech | ElevenLabs | Converts the AI’s text replies into natural-sounding voice. |
| Phone calls | Twilio | Provides your business phone number and handles placing/receiving calls and connecting the caller to an agent (conference). |
| Browser voice | LiveKit | Handles the real-time voice connection when someone uses “Call” in the chat (no phone number needed for the visitor). |
| Scheduling | Calendly | Provides available times and creates bookings so your calendar stays in sync. |
| Email | Your email (SMTP) | Sends call summary emails (e.g. to manager or lead). You provide your email server details. |
| Data & files | PostgreSQL, Redis, MinIO | Used to store application data (leads, conversations, agents, knowledge metadata) and uploaded files. These are part of the delivered setup (e.g. via Docker); no separate sign-up required for these components. |

---

## 6. Out of Scope

The following are **not** included in this engagement unless explicitly agreed in writing:

- **Hosting and infrastructure** — The Client is responsible for running the System (e.g. on their own servers or cloud) and for associated hosting costs.  
- **Custom branding or white-label** — The UI is provided with a standard look; full rebranding or multi-tenant white-label is out of scope.  
- **Integrations not listed in this document** — e.g. other CRMs (Salesforce, HubSpot), WhatsApp, SMS, or social channels.  
- **Uptime or support guarantees** — The software is delivered as described; any uptime or support agreements must be agreed separately.  
- **End-user training or change management** — Training your staff and rollout planning are the Client’s responsibility.  
- **Data migration** — Moving existing leads or history from another system into this System is out of scope unless specifically agreed.  
- **Applying fine-tuning to a live model** — The System collects and stores training data; turning that into an updated AI model (e.g. via OpenAI) may require separate steps or services.  
- **Mobile apps** — Only web interfaces are delivered; native iOS/Android apps are out of scope.  
- **Advanced analytics or BI** — The dashboards and statistics described in this document are in scope; custom reports or integration with external BI tools are out of scope.

---

## 7. Client Responsibilities

For the System to operate as intended, the Client is expected to:

1. **Obtain and provide accounts/keys** — Secure accounts and keys for OpenAI, Deepgram, ElevenLabs, Twilio, Calendly, and SMTP email as needed. The Client is responsible for the security and cost of these services.  
2. **Provide content** — Supply the documents, URLs, or text the AI should use (via Knowledge Bases). The deliverable includes the tooling; it does not include creating or maintaining the Client’s business content.  
3. **Phone number** — For phone features, obtain and configure a Twilio phone number to point to the System’s webhook URLs as documented.  
4. **Agents and supervisors** — Create agent and supervisor accounts and train staff on the Agent and Supervisor dashboards. Formal training or change management is not part of this engagement.  
5. **Environment** — Run the application in a suitable environment (e.g. as per the setup documentation) and ensure required network access (including for Twilio, LiveKit, and voice/media) is available.  
6. **Backups and compliance** — Maintain backups, secure credentials, and comply with applicable data and privacy policies.  
7. **Browser use** — Use supported modern browsers (e.g. Chrome, Firefox, Safari) for voice in the browser; support for very old or all mobile browsers is not guaranteed.

---

## 8. Optional Future Work

The following are **not** part of the current delivery. They are examples of work that could be scoped and agreed separately:

- Multi-language support.  
- Extension to other channels (e.g. SMS, WhatsApp).  
- CRM connections (e.g. Salesforce, HubSpot).  
- Agent groups or skills-based routing.  
- Auto-escalation (e.g. on sentiment or SLA breach).  
- Agent schedules and capacity display.  
- Additional analytics or reporting.  
- Screen sharing or co-browsing.

Any such work would be subject to a separate scope and agreement.

---

*This Scope of Work describes the System as delivered. It is intended for client communication and alignment. For legal or contractual use, it should be reviewed by appropriate parties.*
