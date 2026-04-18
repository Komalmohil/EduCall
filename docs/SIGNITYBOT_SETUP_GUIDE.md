# SignityBot Setup Guide

This guide walks you through:
1. **Creating** a bot named **SignityBot**
2. **Web crawling** the Signity website so the bot can answer questions from that content
3. **Integrating** the bot on the Signity website (embed widget)
4. **Testing** the bot with questions about the crawled information

---

## Prerequisites

- Backend and frontend are running (see project README).
- You have admin access to the dashboard (e.g. `/admin`).
- Signity website URL you want to crawl (e.g. `https://www.signity.com` or your staging URL).

---

## Step 1: Create a Knowledge Base for Signity

The bot will use a **Knowledge Base** that holds the crawled website content.

1. Open the admin dashboard: **Admin → Knowledge Bases** (e.g. `http://localhost:3000/admin/knowledge-bases`).
2. Click **Create Knowledge Base**.
3. Fill in:
   - **Name:** `Signity Website`
   - **Description:** `Content crawled from Signity website for SignityBot`
4. Save. Note the **Knowledge Base ID** (you’ll use it when creating the bot) or you’ll select it by name in the next step.

---

## Step 2: Add Web Crawl Source (Crawl Signity Website)

1. Open the knowledge base you just created: **Knowledge Bases → [Signity Website] → Sources** (or `.../admin/knowledge-bases/[id]/sources`).
2. Add a **Web Page** source:
   - Click **Add Source** (or the option that adds a “Web Page” / “Web URL” source).
   - In the **Web Crawl** form set:
     - **Name:** e.g. `Signity Home & Pages`
     - **URL:** Your Signity site URL, e.g. `https://www.signity.com`
     - **Max depth:** e.g. `1` (only start page + direct links) or `2` for one more level.
     - **Max pages:** e.g. `20`–`50` depending on how much of the site you want.
3. Click **Start Crawling**.
4. Wait for the crawl to finish. You can watch progress if the UI shows crawl status. When it’s done, the knowledge base will have chunks indexed from the crawled pages.

**Optional:** To re-crawl later (e.g. after site updates), use **Sync (re-crawl)** on that web source.

---

## Step 3: Create the SignityBot

1. Go to **Admin → Bots** (e.g. `http://localhost:3000/admin/bots`).
2. Click **Create Bot** (wizard).
3. **Step 1 – Basic info:**
   - **Bot Name:** `SignityBot`
   - **Description:** e.g. `AI assistant for Signity website visitors`
   - **Bot Nickname:** e.g. `SignityBot` or `Signity Assistant`
   - **Organization Name:** `Signity`
   - Optionally set **Profile image URL** if you have an avatar.
4. **Step 2 – Personality & model:**
   - **Personality:** e.g. **Customer Support** or **Marketing** (as fits your brand).
   - **Model:** e.g. **GPT-4o Mini** (or another if you prefer).
   - **Temperature:** e.g. `0.5` for more focused, factual answers from the crawled content.
5. **Step 3 – Knowledge & fallback:**
   - Under **Link Knowledge Bases**, select **Signity Website** (the knowledge base you created and crawled).
   - Set **Fallback action** (e.g. “Contact support”) and **Fallback contact** (email/phone) if needed.
6. Click **Create Bot**. Copy or note the **Bot ID** (you need it for the embed).

---

## Step 4: (Optional) Tune SignityBot Prompts

For better answers based on the crawled content:

1. Go to **Admin → Bots → [SignityBot] → Prompts** (or **Edit** bot → Prompts).
2. Edit the **System** prompt to say the bot should:
   - Answer only from the provided context (Signity website content).
   - Identify itself as SignityBot / Signity’s assistant.
3. Optionally adjust **Greeting** to mention Signity and that it can answer questions about the website.

---

## Step 5: Integrate SignityBot on the Signity Website

1. In **Admin → Bots**, open **SignityBot** (or the bot you created).
2. Find the **Embed** or **Website integration** section. You should see an **embed snippet** and an **Embed URL**.
3. **Embed URL** format:
   ```text
   https://<YOUR_APP_DOMAIN>/embed?bot=<SIGNITYBOT_ID>
   ```
   Example (if your app is at `https://assistant.yourcompany.com`):
   ```text
   https://assistant.yourcompany.com/embed?bot=abc-123-def-456
   ```
4. **Snippet to add to the Signity website** (replace `EMBED_URL` with the URL above):

   ```html
   <div id="ai-voice-chat-root"></div>
   <script>
   (function() {
     var iframe = document.createElement('iframe');
     iframe.src = 'EMBED_URL';  <!-- e.g. https://your-app.com/embed?bot=SIGNITYBOT_ID -->
     iframe.style.cssText = 'position:fixed;bottom:20px;right:20px;width:400px;height:600px;max-height:80vh;border:0;border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,0.15);z-index:999999;';
     document.getElementById('ai-voice-chat-root').appendChild(iframe);
   })();
   </script>
   ```

5. Add this snippet to every page where the widget should appear (e.g. global footer or layout), or only on specific pages.

**Important:**  
- Use your **real** frontend URL (and HTTPS in production).  
- Ensure your frontend is allowed in the Signity site’s CSP if you use one (e.g. `frame-src` for the iframe origin).

---

## Step 6: Test SignityBot (Questions from Crawled Content)

1. **Playground (recommended first):**
   - Go to **Admin → Playground**.
   - Select **SignityBot**.
   - Ask questions that should be answerable from the Signity site, e.g.:
     - “What services does Signity offer?”
     - “How can I contact Signity?”
     - “What is Signity?”
   - Check that answers are grounded in the crawled content.

2. **Embed / live site:**
   - Open a page on the Signity website where the embed is installed.
   - Open the chat widget and ask the same kinds of questions.
   - Optionally try the **voice** button to test voice with the same bot.

3. **API test (optional):**
   - You can call `POST /api/bots/{bot_id}/test` with body `{"query": "What does Signity do?"}` to get a direct response and sources (useful for automation).

---

## Summary Checklist

| Step | Action |
|------|--------|
| 1 | Create Knowledge Base “Signity Website” |
| 2 | Add Web Crawl source with Signity URL; run crawl and wait for completion |
| 3 | Create bot “SignityBot”, link “Signity Website” KB, set personality/model |
| 4 | (Optional) Edit System/Greeting prompts for Signity |
| 5 | Copy embed URL and snippet; add snippet to Signity website |
| 6 | Test in Playground and on the live site with questions about the crawled content |

---

## Troubleshooting

- **Bot doesn’t know site content:** Ensure the crawl finished and the knowledge base has chunks (check Sources → chunk count). Re-sync the web source if needed.
- **Widget not showing:** Check that `EMBED_URL` is correct and the frontend is reachable; check browser console and CSP.
- **Wrong bot in embed:** Ensure the URL has `?bot=<SignityBot_ID>` with the correct bot ID.

For more on crawl limits and RAG, see `PROJECT_DOCUMENTATION.md` and `DETAILED_PROJECT_DOCUMENTATION.md`.
