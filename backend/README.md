# Invento Voice API

The request flow, trust boundaries, schema, and verification plan are in
[ARCHITECTURE.md](ARCHITECTURE.md).

## Run locally

From the project root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm run db:migrate
npm run db:seed
npm run api
```

Swagger UI: `http://localhost:8001/docs`

The local default database is SQLite. The API reads the pooled `DATABASE_URL`; Alembic uses the direct `DATABASE_URL_UNPOOLED`. Values in `backend/.env` take precedence over project and workspace env files. `npm run api` prepares the schema and seeds an empty catalog before starting. Existing quantities are preserved. This local hackathon demo requires no login, password, or JWT. Never commit database or Gemini credentials.

For an existing database created by an older version of Invento, back it up and inspect the schema before applying this initial migration. It creates tables and is meant for a fresh database.

Gemini TTS stays disabled until `GEMINI_API_KEY` is set. The API key must remain in the backend `.env`; never expose it through a `VITE_` variable.
The same key enables Gemini intent extraction. `GEMINI_LLM_MODEL` and
`GEMINI_TTS_MODEL` select their models independently. When Gemini is unavailable,
the API uses its limited local intent parser; TTS returns 503 when no key is set.

Inventory confirmations now record the canonical reviewed request under its
UUID. Repeating the same UUID and operations returns the original movements;
reusing the UUID for different operations returns 409. Apply the
`20261129_02_inventory_requests` migration before running this version of the
API. Existing stock movements remain available for pre-migration retries.
