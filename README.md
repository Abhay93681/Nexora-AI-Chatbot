# Nexora AI
Local development MVP. Python 3.11+ and Node 20+ recommended.

## Backend (Windows PowerShell)
```
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```
Paste generated secret into JWT_SECRET and your Google AI Studio key into GEMINI_API_KEY in .env. Set GEMINI_MODEL to an available model for your account.
```
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```
## Frontend (second terminal)
```
cd frontend
npm install
npm run dev
```
Open http://localhost:5173 and register. API docs: http://localhost:8000/docs.

## Manual checks
Register two accounts and verify isolated history. Send a message, refresh, reopen chat, rename and delete. Toggle themes. Test voice in Chrome/Edge on localhost or HTTPS. Browser speech services may process audio remotely; app stores only transcripts. Wave animation is illustrative, not measured audio. Voice mode is turn-by-turn, not full duplex.

## Deployment
Build frontend with npm run build; deploy dist to static hosting. Run backend with uvicorn main:app --host 0.0.0.0 --port $PORT. Set CLIENT_URL to frontend origin, VITE_API_URL to backend URL ending /api, JWT_SECRET and GEMINI_API_KEY. Use persistent SQLite storage or PostgreSQL with postgresql+psycopg:// URL. Before public deployment add rate limits, migrations, HTTPS, monitoring and stronger session management.

## Scope
MVP: authentication, streaming Gemini, persistent history, search/rename/delete, themes, Markdown, assistant modes, browser voice. Not included: file uploads, archive/pin, export, feedback, regenerate/edit, continuous hands-free voice, server STT/TTS, guest mode, alternative model providers, Docker or migrations. No live API/browser integration test performed.
