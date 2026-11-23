# Testing guide

Three layers, from fastest/most isolated to most realistic. Run them in this order.

## 1. Offline tests (no Docker, no API keys, ~10 seconds)

```
cd backend
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

Expected: all tests pass. What they cover:

| File | Covers |
|---|---|
| `test_auth_api.py` | register/login/me, duplicate + weak-password rejection, token-type separation, refresh rotation + replay rejection, logout, audit log |
| `test_papers_api.py` | ingest endpoints (arXiv/DOI/upload), validation, list/detail, **per-user isolation**, graph endpoints, delete |
| `test_ingestion_pipeline.py` | every ingestion stage, the GROBID→PyMuPDF fallback, claim-dependency linking, and a full run through all stages |
| `test_graph_builder.py` | graph edge direction, truncation, orphan-edge filtering |
| `test_structural_decomposition.py`, `test_reference_resolution.py`, `test_tei_parser.py`, `test_sources.py`, `test_security.py` | the individual services |

**What these cannot tell you:** they run on SQLite with every external service mocked, so
they do not exercise real Postgres/pgvector, GROBID's output on a real PDF, Gemini's
real tagging quality, CrossRef/Semantic Scholar responses, or the embedding model.
That is what layers 2 and 3 are for.

## 2. Live smoke test (needs the full stack running)

Prerequisites: `docker compose up -d` (wait ~2 min for GROBID: http://localhost:8070/api/isalive
should say `true`), `backend/.env` filled in (`JWT_SECRET_KEY`, `GEMINI_API_KEY`),
`alembic upgrade head` done, and the backend running (`uvicorn app.main:app --port 8000`).

In a second terminal:

```
cd backend
.venv\Scripts\activate
python scripts\smoke_test.py
```

It registers a throwaway user, ingests a real arXiv paper, waits for completion, checks the
extracted data and both graph endpoints, then deletes the paper. Options:

- `--arxiv-id <id>` — use a math paper (e.g. one from math.NT) to exercise claim extraction;
  the default ML paper usually yields no formal claims, which is a warning, not a failure
- `--keep` — don't delete the paper, so you can open it in the UI afterwards
- `--timeout 600` — allow longer for slow first runs (the embedding model downloads on first use)

If ingestion fails, the script prints the paper's error message plus a hint
(GROBID down, missing Gemini key, model download, arXiv fetch).

## 3. Database spot-check

```
docker compose exec postgres psql -U postgres -d research_analyzer
```

then paste:

```
\dx
select status, count(*) from papers group by status;
select count(*) from structural_blocks;
select count(*) from claims;
select count(*) from claim_dependencies;
select count(*) from "references";
select count(*) from block_embeddings;
select action_type, count(*) from audit_log group by action_type;
\q
```

`\dx` should list `vector`. After one ingested paper, `block_embeddings` should equal
`structural_blocks` for that paper — this confirms pgvector storage, which no offline test can.

## 4. Browser check (the part no script covers)

```
cd frontend
npm install
echo BACKEND_URL=http://localhost:8000 > .env.local
npm run dev
```

1. http://localhost:3000/register → create an account → log in → dashboard shows your email
2. Refresh the page: you should stay logged in
3. **Paper Explorer** → ingest `1706.03762` (or your own paper) → watch status advance to Complete
4. Open the paper: abstract, claims, structure, references should be populated
5. **Dependency graph** tab: nodes for claims; click one → related claims highlight, others dim, side panel lists what it depends on / supports
6. **Reference graph** tab: paper in the center, references around it; toggle color by field/year; click a node for details
7. Log out → you land on the login page; `/papers` redirects to login

## Component checks worth doing once

```
cd backend
python -c "from app.services.embedding_service import embed_text; print(len(embed_text('test')))"
```
Should print `384` (downloads ~90MB of model weights the first time).

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `alembic upgrade head` errors on `vector` | Postgres isn't the pgvector image; use `docker compose up -d` from this repo |
| Paper stuck at `fetching` | no internet from the backend, or arXiv is rate limiting; check the uvicorn terminal |
| Paper `failed`: GROBID | container still starting; wait and re-ingest |
| Paper `failed`: Gemini / API key | `GEMINI_API_KEY` missing in `backend/.env`; restart the backend after editing |
| Claims tab empty | normal for non-math papers; also check Gemini free-tier rate limits |
| Frontend 401 loops back to login | backend not running, or `BACKEND_URL` wrong in `frontend/.env.local` |
