# Development Guide

## Repository layout

```text
backend/
  main.py              FastAPI assembly and static mounts
  routers/             HTTP/SSE boundaries
  services/            Parsing, retrieval, model, evaluation, and audio logic
  models/schemas.py    Pydantic request/response contracts
  db/database.py       SQLite schema, migrations, and access functions
  scripts/             Verification, benchmark, evaluation, and demo tools
frontend/
  app/                  Next.js App Router pages and layouts
  components/           React UI, shared shell, R3F palace, and primitives
  lib/api.ts            Typed REST/SSE client
  store/useAppStore.ts  Zustand application state
  next.config.ts        FastAPI proxy and frontend configuration
tests/                  Unit, integration, contract, and fixture tests
docs/                   User, operator, developer, and demo documentation
```

## Development environment

```bash
python3.11 setup_venv.py --cpu
./start.sh
```

On Windows use `setup.bat` and `start.bat`. Setup installs both Python and npm dependencies. Next.js runs on port 3000 and FastAPI on port 8000.

## Backend boundaries

- **Routers** validate HTTP state and map domain exceptions to status codes.
- **Services** implement reusable behavior and should not depend on FastAPI request objects.
- **Database helpers** own SQL and return dictionaries.
- **Pydantic schemas** define public request/response shapes.
- **Background functions** must always persist terminal `ready` or `error` state.

Keep model loading behind singleton accessors. Loading MiniLM or Whisper per request is a performance defect.

## Metadata rule

Never remove source metadata. Any new source type must produce:

```python
{
    "source_file": "display name",
    "page_num": 1,
    "raw_text": "...",
    "doc_type": "new_type"
}
```

Every stored chunk must contain `filename`, `page_num`, `chunk_id`, and `vault_id`. Add tests before changing parser, chunker, embedding, or vector-store boundaries.

## Adding an API endpoint

1. Add or reuse a Pydantic schema.
2. Put business logic in `services/`.
3. Add a router function and explicit response model.
4. Include the router in `main.py` if it is new.
5. Add route-contract and behavior tests.
6. Add a typed API method in `frontend/lib/api.ts`.
7. Add the App Router page/component and Zustand state when shared state is needed.
8. Add loading, empty, success, and error states.
9. Document it in `api_reference.md`.

## Frontend conventions

- Prefer server components by default; add `"use client"` only for interaction, browser APIs, Zustand, or R3F.
- Keep HTTP/SSE behavior in `frontend/lib/api.ts`.
- Keep cross-route state in `frontend/store/useAppStore.ts`.
- Keep route-specific state in the route component.
- Use React Three Fiber components rather than direct imperative scene mutation.
- Use drei controls/helpers where they reduce custom WebGL code.
- Render model Markdown through `react-markdown`; never inject raw HTML.
- Run typecheck, ESLint, and production build after frontend changes.
- Do not add `console.log`; surface actionable errors or use backend logging.

## Database changes

SQLite migrations are additive. For a new column:

1. Add it to the create-table schema.
2. Detect it using `PRAGMA table_info`.
3. Add it with `ALTER TABLE` for existing databases.
4. Backfill values when needed.
5. Test migration from an older schema.

For complex destructive migrations, create a separate migration tool rather than expanding the current helper.

## Dependency changes

The stack contains compatibility pins:

- `numpy==1.26.4` for ChromaDB 0.5.0
- `posthog==3.5.0` for Chroma's telemetry signature
- Python 3.11 for the ML/audio stack

After changing dependencies, recreate `.venv` and run the full suite. YouTube extractors need periodic updates, but do not update them immediately before a demo without testing.

## Quality checks

```bash
python verify.py
```

Additional checks:

```bash
.venv/bin/python backend/scripts/verify_week1.py sample.pdf --vault-id 1
.venv/bin/python backend/scripts/benchmark_pipeline.py
.venv/bin/python backend/scripts/evaluate_rag.py --retrieval-only
```

## Commit hygiene

Do not commit:

- `.env`
- `.venv`
- SQLite runtime files
- Chroma collections
- uploaded private documents
- generated MP3s
- model caches

Keep a change focused and update tests and docs in the same change.
