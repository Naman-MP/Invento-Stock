# Invento Voice backend plan

## Product boundary

The current product is a single-shop inventory ledger. A user can read stock,
ask a stock question, or propose one or more received/sold changes by voice or
typing. Voice recognition runs in the browser; the server receives reviewed
text. Every stock change must be reviewed in the UI and explicitly confirmed.

This plan keeps the existing FastAPI, SQLAlchemy, Alembic, and Gemini integration.
Multi-shop accounts, catalog editing, purchase orders, and background jobs are
separate product decisions, not prerequisites for this flow.

## Request flow

1. The browser calls the local API directly without a login or bearer token.
   Database and Gemini credentials remain server-side.
2. `GET /api/v1/products` reads the catalog. `POST /api/v1/interpret` sends the
   edited transcript and mode (`update` or `question`).
3. Gemini extracts a structured intent when configured. The server validates
   that structure, resolves the product against the catalog, checks unit and
   quantity, and returns either a proposed operation, a stock answer from the
   database, or a clarification. A limited deterministic parser supports the
   demo when Gemini is unavailable. Interpretation never writes stock.
4. `POST /api/v1/inventory/confirm` accepts a client request UUID and the
   reviewed operations. A unique request record makes retries idempotent. In a
   short transaction, the server locks product rows in ID order, checks all
   resulting quantities, writes movements, and commits everything together.
5. `POST /api/v1/tts` sends answer or confirmation text to Gemini TTS and
   returns playable audio. TTS failure cannot undo a stock confirmation.

## Data and deployment

- `products` stores current quantity as `numeric(12,3)`, with nonnegative and
  unit constraints.
- `stock_movements` is the audit trail of each committed change, including
  before/after quantities and the request UUID.
- `inventory_requests` holds one canonical operation payload per request UUID.
  Its primary key prevents concurrent retries from applying the same request
  twice, including retries whose product lists differ.
- Keep Alembic migrations in source control. API queries use Neon's pooled
  `DATABASE_URL`; migrations use direct `DATABASE_URL_UNPOOLED`. Test migrations
  on an isolated Neon branch before applying them to production.
- Local SQLite remains a development fallback. PostgreSQL row locking is the
  concurrency authority for deployed stock writes.

## Trust and failure rules

- A transcript and any LLM response are untrusted input. The server accepts only
  known products, supported units, valid actions, positive quantities with at
  most three decimal places, and one operation per product.
- An unclear or future-dated update returns a clarification. The model cannot
  execute SQL and cannot commit an inventory change.
- An unavailable LLM falls back to the limited parser. An unavailable TTS
  returns a service error while text answers and inventory writes still work.
- Database constraints remain the final defense against invalid stock values.
  The API never exposes database URLs or the Gemini key to the browser.

## Verification

- Migrate an empty SQLite database and run API tests for interpretation,
  confirmation, retry, conflicting request UUIDs, rollback, and TTS behavior.
- Build the Vite frontend to check its API contract.
- With Neon and Gemini credentials, run the same flow against a Neon development
  branch and make one live interpretation and TTS call. Those external checks
  cannot be claimed without accessible credentials.
