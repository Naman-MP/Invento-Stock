# Invento Voice

A responsive inventory web MVP for Indian retailers. Phones use a compact bottom navigation and large voice control; desktop browsers use a persistent sidebar and a wider searchable stock workspace. Speak an update, correct the transcript, review every operation, and confirm one atomic stock change. Questions read current quantities from the database.

The backend design and request flow are documented in
[backend/ARCHITECTURE.md](backend/ARCHITECTURE.md).

## Run locally

Run `npm run dev` or open **Start Invento.command**. Keep the terminal open. Startup checks the database, applies checked-in migrations, seeds an empty catalog, starts FastAPI on 8001, and then starts the website on 3427. Stop an older frontend with Ctrl+C first. Existing inventory quantities are preserved. An unversioned existing schema is reported for review instead of being overwritten.

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm install
npm run dev
```

Open `http://localhost:3427` directly; this local hackathon demo has no login or admin account. The API binds to localhost. Old `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `JWT_SECRET` env entries are ignored and may be removed. `npm run setup` initializes the schema without starting servers; `npm run api` starts only the backend; `npm run dev:web` starts only Vite. To run the scenario tests, use `npm run test:api`; to build the web app, use `npm run build`.

## Configuration

For local SQLite, copy `backend/.env.example` to `backend/.env`. For Neon, the backend reads the existing `DATABASE_URL` and `DATABASE_URL_UNPOOLED` from the workspace `.env.local`. Run `npm run db:migrate` before starting the API, then `npm run db:seed` to add the 20 demo products when the catalog is empty. Keep connection strings and the Gemini key server-side. The backend accepts either `GEMINI_API_KEY` or `GOOGLE_API_KEY`. Without a Gemini key, a limited deterministic parser handles the included English and Hindi-English examples and asks for clarification on unsupported phrases.
The Gemini key enables both LLM intent extraction and TTS; set
`GEMINI_LLM_MODEL` and `GEMINI_TTS_MODEL` in the backend environment to choose
their models independently.

Keep your existing Neon project. Configuration priority is process environment, then `backend/.env`, project env files, and finally workspace env files. The app uses the pooled URL; migrations use the direct URL. If a Neon URL marked unpooled contains `-pooler`, the backend derives its direct endpoint automatically. The browser never receives a database URL.

On HTTPS or localhost, tap **Speak to update** and allow microphone access. Browser recognition uses Indian English. When speech ends, review the editable transcript and continue to interpretation. Review the proposed stock changes, then confirm to save. Stock questions use the same voice flow and return the current database balance.

With a server-side `GEMINI_API_KEY`, compatible browsers can also record a short clip for Gemini transcription. This is the microphone fallback when browser recognition is unavailable. After a recognition error, **Record with Gemini** selects it explicitly. Tap the microphone again to finish a clip. Keyboard dictation and typed entry are also available.

This repository is a responsive Vite web app with a FastAPI backend. A native Expo/React Native client is not included.

## Safety model

The frontend never writes stock during interpretation. The confirmation endpoint validates products, positive quantities, available stock, and duplicate request IDs. It locks product rows and commits the batch in one transaction on PostgreSQL. Stock movements record the before and after quantity. The LLM cannot execute SQL or change inventory directly.
