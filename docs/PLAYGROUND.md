# Playground Feature

## Role and Purpose

The **Playground** (Admin → Playground) is a **testing and validation environment** for your AI bots. It lets you:

1. **Try bots without going live**  
   Select any bot, send text messages, and see how it responds. No voice, no real conversations—just you and the bot.

2. **Validate knowledge and prompts**  
   After linking knowledge bases and editing prompts (e.g. under Bots → [Bot] → Prompts), use the Playground to ask questions and confirm the bot uses the right content and tone.

3. **Debug and iterate**  
   See the raw reply and optional source citations (which knowledge base chunks were used). The bot is constrained to answer only from the linked knowledge bases to reduce hallucination.

4. **Compare bots**  
   Switch between bots in the dropdown and run the same queries to compare personalities, models, and knowledge.

## How to Use

- **Select a bot** from the dropdown (optional: open with `?bot=<bot_id>` in the URL).
- **Type a message** and send; the bot replies using **only** its linked knowledge bases and system prompt (strict, no hallucination).
- **Inspect the response** and any shown sources. Replies appear with a human-like typing effect; no "thinking" or token counts are shown.

## Controlling prompt and behavior

- **Prompts and behavior**: Use **Edit prompts & behavior** in the Playground sidebar, or go to **Admin → Bots → [Bot name] → Prompts** to edit the system prompt, greeting, fallback, and escalation text per bot.
- **Personality, model, temperature**: Configured when creating or editing a bot (Admin → Bots → Create/Edit). Lower temperature (e.g. 0.3–0.5) keeps replies more focused on the knowledge base.
- **Profile image**: Set a **Profile image URL** when creating or editing a bot; it appears in the Playground chat header and next to bot messages.

## What It Does Not Do

- It does **not** create leads or conversations.
- It does **not** trigger voice, transfers, or escalations.
- It does **not** change bot or knowledge base configuration; it only *uses* the current config.

Use the Playground to test and refine bot behavior; use Bots, Knowledge Bases, and Human Agents to configure the live system.
