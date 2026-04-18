# Embed SignityBot on Signity Website

## Which snippet to embed

Use this snippet. It loads the chat widget in a fixed corner of the page.

**Replace `YOUR_CHATBOT_APP_URL`** with the URL where this AI voice assistant app runs:
- **Local testing:** `http://localhost:3000`
- **Production:** e.g. `https://assistant.signitysolutions.com` (where you deploy this project — no trailing slash)

**Replace `SIGNITYBOT_ID`** with your SignityBot’s ID (from Admin → Bots → SignityBot; or copy from the embed modal in the app). Example: `64c0e6b7-546d-4481-a226-d60006d9b15c`.

```html
<div id="ai-voice-chat-root"></div>
<script>
(function() {
  var iframe = document.createElement('iframe');
  iframe.src = 'YOUR_CHATBOT_APP_URL/embed?bot=SIGNITYBOT_ID';
  iframe.style.cssText = 'position:fixed;bottom:20px;right:20px;width:400px;height:600px;max-height:80vh;border:0;border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,0.15);z-index:999999;';
  document.getElementById('ai-voice-chat-root').appendChild(iframe);
})();
</script>
```

**Example for production (SignityBot ID = 64c0e6b7-546d-4481-a226-d60006d9b15c, app at assistant.signitysolutions.com):**

```html
<div id="ai-voice-chat-root"></div>
<script>
(function() {
  var iframe = document.createElement('iframe');
  iframe.src = 'https://assistant.signitysolutions.com/embed?bot=64c0e6b7-546d-4481-a226-d60006d9b15c';
  iframe.style.cssText = 'position:fixed;bottom:20px;right:20px;width:400px;height:600px;max-height:80vh;border:0;border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,0.15);z-index:999999;';
  document.getElementById('ai-voice-chat-root').appendChild(iframe);
})();
</script>
```

---

## Where to add it on the Signity website

1. **Location:** Paste the snippet **once**, in your **global layout** (so it appears on every page), **right before the closing `</body>` tag**.

2. **How (by setup):**
   - **Static HTML:** Open the main layout file (e.g. `index.html` or the template that wraps all pages) and paste the snippet before `</body>`.
   - **React/Next.js:** Paste it in the root layout (e.g. `app/layout.tsx` or `pages/_app.tsx`) before the closing `</body>` (or inside a component that renders at the end of `<body>`).
   - **WordPress:** Theme Editor → `footer.php` (or a theme part that loads on every page), paste before `</body>`.
   - **Other CMS:** In the theme/layout that outputs the end of every page, paste before `</body>`.

3. **Result:** The widget will show as a floating chat bubble in the bottom-right on all pages that use that layout.

---

## Quick copy from the app

In this project: **Admin → Bots → SignityBot → Embed** (or “Embed chatbot”). The modal shows the same snippet with your bot ID and current `NEXT_PUBLIC_APP_URL`. Use **Copy** there to get the exact snippet, then paste it before `</body>` in the Signity website’s layout as above.
