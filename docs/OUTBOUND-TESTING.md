# Outbound call config & testing guide

## 1. Config settings for time delays (for testing)

Set these in your **`.env`** (root or `backend/.env`) so delays are short when testing.

| Variable | Meaning | Production example | Testing (short) |
|----------|---------|--------------------|-----------------|
| **OUTBOUND_QUALIFIED_DELAY_SECONDS** | Seconds from “lead qualified” to when the first call is **scheduled** (i.e. `next_call_at` is set). | `120` (2 min) | `30` or `60` |
| **OUTBOUND_PROCESS_PENDING_INTERVAL_SECONDS** | How often (in seconds) the app checks for leads due for a call and places the call. | `60` | `15` or `30` |
| **OUTBOUND_RETRY_INTERVAL_MINUTES** | Minutes before **retry** after no-answer/busy/failed. | `30` | `1` or `2` |
| **OUTBOUND_MAX_RETRIES** | Max call attempts per lead; after that lead goes to LOST. | `3` | `3` (or `5` for more retries in tests) |
| **BUSINESS_HOURS_START** / **BUSINESS_HOURS_END** | Outbound calls only run within this window (24h). | `9` / `17` | Same, or set to current hour so you’re inside the window |
| **BUSINESS_HOURS_TIMEZONE** | Timezone for business hours. | `Asia/Kolkata` | Your timezone |

### Example testing block for `.env`

```env
# --- Outbound testing (short delays) ---
OUTBOUND_QUALIFIED_DELAY_SECONDS=30
OUTBOUND_PROCESS_PENDING_INTERVAL_SECONDS=15
OUTBOUND_RETRY_INTERVAL_MINUTES=1
OUTBOUND_MAX_RETRIES=3

BUSINESS_HOURS_START=0
BUSINESS_HOURS_END=23
BUSINESS_HOURS_TIMEZONE=Asia/Kolkata
```

- Use `BUSINESS_HOURS_START=0` and `BUSINESS_HOURS_END=23` so calls can run at any time when testing.
- Restart the backend after changing `.env`.

---

## 2. Status flow (quick reference)

| Status    | When it’s set |
|-----------|----------------|
| **new**   | Lead just created; qualification may still be running. Qualified column = Yes/No only. |
| **queued** | Call is scheduled (`next_call_at` set); waiting for the scheduler to place the call. |
| **calling** | Call has been placed (Twilio dialing/ringing). |
| **contacted** | Call **completed** and duration **≥ 2 minutes**. |
| **waiting** | Call ended as no-answer/busy/failed; retry scheduled. |
| **lost**  | Max retries reached. |

---

## 3. Steps to test each status

### Prerequisites

- Backend and frontend running.
- Twilio configured (APP_URL reachable by Twilio).
- Default outbound bot set (Admin → Bots or `DEFAULT_OUTBOUND_BOT_NAME` in .env).
- Testing delays in `.env` as above; restart backend.

---

### Test 1: **new** → **queued**

1. Submit a lead (e.g. test form or Leads page).
2. Wait for qualification (a few seconds); refresh Admin → Leads.
3. **Expect:** Status = **new**, Qualified = **Yes** or **No**.
4. If Qualified = **Yes**, after `OUTBOUND_QUALIFIED_DELAY_SECONDS` (e.g. 30 s) the lead will be scheduled.
5. Refresh again after that delay.
6. **Expect:** Status = **queued** (and `next_call_at` is set).

---

### Test 2: **queued** → **calling**

1. From Test 1, leave the lead in **queued** (or create a new lead and wait until it’s queued).
2. Wait for the next run of the pending-calls job (`OUTBOUND_PROCESS_PENDING_INTERVAL_SECONDS`, e.g. 15 s).
3. When the job runs, it will place the call.
4. Refresh Leads quickly (or watch backend logs for “Outbound call placed”).
5. **Expect:** Status = **calling** (call is dialing/ringing).

---

### Test 3: **calling** → **contacted** (answered, ≥ 2 min)

1. From Test 2, when status is **calling**, **answer** the call on the lead’s phone.
2. Stay on the call for **at least 2 minutes** (required for CONTACTED).
3. Hang up (or let the call complete).
4. Twilio will send “completed” with duration; backend will update the lead.
5. Refresh Admin → Leads.
6. **Expect:** Status = **contacted**.

---

### Test 4: **calling** → **waiting** (no-answer, then retry)

1. Create a new lead (or use one that is **queued**).
2. When the call is placed, **do not answer** (let it ring until Twilio reports no-answer).
3. After Twilio reports no-answer, refresh Leads.
4. **Expect:** Status = **waiting** (retry scheduled).
5. Wait for `OUTBOUND_RETRY_INTERVAL_MINUTES` (e.g. 1 min).
6. Refresh; when the retry runs, status will go **queued** → **calling** again.
7. You can again answer (→ **contacted**) or ignore (→ **waiting** again, until max retries).

---

### Test 5: **waiting** → **queued** (retry run)

1. Have a lead in **waiting** (from Test 4).
2. Wait until `next_call_at` is in the past and the pending-calls job runs (e.g. after 1 min if `OUTBOUND_RETRY_INTERVAL_MINUTES=1` and `OUTBOUND_PROCESS_PENDING_INTERVAL_SECONDS=15`).
3. The job will place the call again.
4. **Expect:** Status goes **calling** when the call is placed (then **contacted** or **waiting** when it ends).

---

### Test 6: **calling** → **waiting** (busy / failed)

- Same as Test 4: don’t answer, or use a number that returns busy.
- **Expect:** Status = **waiting** after Twilio sends busy/no-answer/failed.

---

### Test 7: **lost** (max retries)

1. Use one lead and repeatedly let the call go to no-answer (so it goes **waiting** → retry → **calling** → no-answer → **waiting** …).
2. After **OUTBOUND_MAX_RETRIES** attempts (e.g. 3), the next time the job would place a call it will mark the lead as **lost** instead.
3. **Expect:** Status = **lost**, and no more outbound attempts for that lead.

---

### Test 8: Manual “Call Now” (Admin → Leads)

1. Open a lead on Admin → Leads and click **Call Now**.
2. **Expect:** Status becomes **calling** immediately (no queued step).
3. Answer and talk ≥ 2 min → **contacted**; or don’t answer → **waiting** (retry later).

---

## 4. Quick checklist

- [ ] **new** – After submit, before first call is scheduled.
- [ ] **queued** – After qualification (if Yes) and delay, before call is placed.
- [ ] **calling** – Right after call is placed (auto or manual).
- [ ] **contacted** – After call completed with duration ≥ 2 min.
- [ ] **waiting** – After no-answer/busy/failed; retry scheduled.
- [ ] **lost** – After max retries reached.

---

## 5. Optional: trigger process-pending by hand

If you don’t want to wait for the interval:

```bash
curl -X POST http://localhost:8000/api/calls/process-pending
```

(Use your real backend URL if not localhost.) This runs the same logic that places calls for leads with `next_call_at` in the past.
