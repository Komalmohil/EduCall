# Twilio + Ngrok: Why You Get 404 on Voice/Status Webhooks

## What’s going wrong

Twilio is calling:

- `https://YOUR_NGROK_URL/api/twilio/voice/...`
- `https://YOUR_NGROK_URL/api/twilio/status/...`

and getting **404 Not Found**.

Those routes exist only on the **FastAPI backend** (port **8000**).  
If your ngrok tunnel is started with **port 3000**, then all traffic to the ngrok URL goes to the **Next.js frontend**. The frontend has no `/api/twilio/...` routes, so it returns **404**.

So:

- **Ngrok → port 3000** → you see the website in the browser ✅  
- **Twilio → same ngrok URL** → request hits Next.js → **404** ❌  

## Fix: Expose the backend (port 8000) to Twilio

1. **Start ngrok for the backend:**
   ```bash
   ngrok http 8000
   ```
   (Use **8000**, not 3000.)

2. **Copy the HTTPS URL** ngrok shows (e.g. `https://xxxx-xx-xx-xx-xx.ngrok-free.app`).

3. **Set that URL as `APP_URL`** in your `.env` (project root and/or backend, depending on where your app reads env):
   ```env
   APP_URL=https://xxxx-xx-xx-xx-xx.ngrok-free.app
   ```
   No trailing slash.

4. **Restart the backend** (e.g. restart `docker compose` or the backend container) so it reloads `APP_URL`.

5. **Place a new outbound call.** Twilio will use this ngrok URL for voice and status webhooks and should get **200** instead of 404.

## Two tunnels if you want both

- **Website in browser via ngrok:** run a tunnel to the frontend:
  ```bash
  ngrok http 3000
  ```
  Open the given URL in the browser to use the site.

- **Twilio webhooks:** run a **separate** ngrok tunnel to the backend:
  ```bash
  ngrok http 8000
  ```
  Use **this** URL as `APP_URL` so Twilio hits the backend and gets 200 for `/api/twilio/voice/...` and `/api/twilio/status/...`.

Summary: **404 = webhooks are hitting the wrong app. Point ngrok at port 8000 (backend) and set that URL as `APP_URL` for Twilio.**
