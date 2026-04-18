# Task: Remove Docker dependency and enable non-Docker local run (SQLite DB, no Redis/voice)

## Analysis
- docker-compose.yml has redis:7 service causing Docker error
- backend/app/config.py defaults database_url='sqlite:///./aivoice.db' 
- backend/app/db/database.py supports SQLite fully (create_all, migrations)
- backend/app/cache/redis_cache.py is optional (lazy init, fallback if no REDIS_URL)
- No code changes needed

## Steps:
- [x] Analyzed files and confirmed SQLite + no-Redis works out-of-box
- [ ] Rename docker-compose.yml → docker-compose.yml.disabled
- [ ] Backend: cd backend &amp;&amp; python -m venv venv &amp;&amp; venv\\Scripts\\activate &amp;&amp; pip install -r requirements.txt
- [ ] Run backend: cd backend &amp;&amp; venv\\Scripts\\activate &amp;&amp; uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
- [ ] Frontend: cd frontend &amp;&amp; npm install &amp;&amp; npm run dev
- [ ] Access:
  * Backend API: http://localhost:8000/docs 
  * Frontend: http://localhost:3001/admin (create admin via API or first login)
- [ ] Test chat (KB upload works), skip voice/calls (no Docker services/API keys)

