# Research Paper Analyzer

Personal research assistant platform: ingests and structurally decomposes
math/physics papers, checks research ideas against literature + your own
corpus for novelty, and grows a persistent knowledge base over time.

Status: **Phases 1 (Auth), 2 (Paper Ingestion), 3 (Visualization) and 4 (Novelty Check) built.**
Recheck/monitoring (Phase 5) and the corpus explorer (Phase 7) are not yet built —
see `pipeline (current)` for the full staged plan.

## Stack

- **Backend**: FastAPI + SQLAlchemy + PostgreSQL (+ pgvector) + Alembic
- **Frontend**: Next.js 15 (App Router) + TypeScript
- **Auth**: argon2 password hashing, JWT access/refresh tokens with rotation,
  httpOnly cookies (frontend never touches raw tokens in JS)
- **Graphs**: Cytoscape.js (dependency + reference graphs), plain SVG (similarity map)
- **Ingestion**: GROBID (PDF parsing) + arXiv/CrossRef/Semantic Scholar
  (fetch + reference resolution) + Gemini (structural decomposition, novelty check) +
  sentence-transformers (local embeddings)

## Prerequisites

- Python 3.12 or newer (the dependency set is tested on 3.12 and 3.14)
- Node.js 20+
- Docker (for local Postgres + GROBID) — or your own instances of each
- A free Gemini API key from https://aistudio.google.com/app/apikey (read "Gemini setup, quotas and privacy" below first)
  (structural decomposition won't work without one)

## Setup

### 1. Database + GROBID

```bash
docker compose up -d
```

This starts:
- Postgres (with the pgvector extension pre-installed) on `localhost:5432`
- GROBID on `localhost:8070`

GROBID's image is a few GB and the first `docker compose up` will take a
while to pull. If you're using your own Postgres instance instead of the
one in `docker-compose.yml`, just point `DATABASE_URL` at it in step 2 —
pgvector must be installed on it (`CREATE EXTENSION vector`), which the
Alembic migration setup now does automatically on first run.

### 2. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

pip install -r requirements.txt
# requirements.txt is an exact, tested lock file (see "Dependencies" below). On Linux without a
# GPU, first run: pip install torch --index-url https://download.pytorch.org/whl/cpu
# to avoid ~3GB of unused CUDA libraries. On Windows/macOS the default torch is already CPU-only.

cp .env.example .env
# Edit .env:
#   - JWT_SECRET_KEY: generate with `openssl rand -hex 32`
#   - GEMINI_API_KEY: from https://aistudio.google.com/app/apikey (free tier)
#   - Everything else has a working default for local dev

alembic revision --autogenerate -m "initial schema"
alembic upgrade head

uvicorn app.main:app --reload --port 8000
```

Backend is now running at `http://localhost:8000`. API docs at
`http://localhost:8000/docs`. Check `http://localhost:8000/health` —
`grobid_available` should be `true` once GROBID's container finishes
starting (it takes longer than Postgres to become ready).

### 3. Frontend

```bash
cd frontend
npm install

echo "BACKEND_URL=http://localhost:8000" > .env.local

npm run dev
```

Frontend is now running at `http://localhost:3000`.

## Verifying it works

1. Go to `http://localhost:3000/register`, create an account, log in
2. From the dashboard, open **Paper Explorer**
3. Try ingesting a real arXiv paper — e.g. arXiv ID `1706.03762`
4. The page polls automatically while status moves through
   `pending → fetching → parsing → decomposing → embedding → complete`
5. Click into the paper once complete — you should see its abstract,
   extracted claims, structural blocks, and resolved references

If it lands on `failed`, the error message shown on the paper's page is
usually specific enough to diagnose (e.g. "GROBID unreachable" means the
container isn't up yet; a Gemini error usually means the API key is
missing or invalid).

## Testing

See [TESTING.md](TESTING.md). In short: `pytest` in `backend/` (offline, ~10s), then
`python scripts/smoke_test.py` against the running stack, then a browser check.

## Project layout

```
backend/
  app/
    core/       — config, security (hashing/JWT), auth dependency injection
    db/         — SQLAlchemy engine/session setup
    models/     — User, RefreshToken, AuditLog, Paper, StructuralBlock,
                  Claim/ClaimDependency, Reference, BlockEmbedding
    schemas/    — Pydantic request/response models
    routers/    — API routes: auth.py, papers.py (incl. graph endpoints), ideas.py
    services/
      sources/            — arXiv, CrossRef, Semantic Scholar clients
      llm/                — Gemini client
      grobid_client.py    — PDF -> TEI XML
      pdf_fallback.py     — PyMuPDF fallback when GROBID is down
      tei_parser.py       — TEI XML -> sections + bibliography
      structural_decomposition.py  — Gemini-based block tagging + claim extraction
      reference_resolution.py      — bibliography -> resolved metadata
      embedding_service.py         — local sentence-transformers embeddings
      ingestion_pipeline.py        — orchestrates all of the above per paper
      graph_builder.py             — claims/references -> node/edge JSON for the graph views
      novelty/                     — fingerprint, retrieval, ranking, comparison, verdict, pipeline
      audit.py            — reusable logging, used by every service above
  alembic/      — DB migrations

frontend/
  app/
    api/auth/     — auth proxy routes (httpOnly cookies)
    api/papers/   — paper ingest/list/detail proxy routes
    login/, register/, dashboard/  — auth pages
    papers/, papers/[id]/          — paper list (with ingest form) and detail view
  components/graphs/  — DependencyGraph, ReferenceGraph, SimilarityMap, Cytoscape hook
  components/novelty/ — NoveltyCheckView, VerdictBadge
  app/ideas/, app/api/ideas/  — Idea Checker pages and proxy routes
  lib/            — shared config, server-side auth helper, graph types
```

## How ingestion works (Stage 2)

1. **Fetch** — arXiv ID, DOI, or raw PDF upload. arXiv papers also get
   their PDF downloaded automatically; DOI papers get metadata only
   (CrossRef rarely exposes a fetchable full-text PDF).
2. **Parse** — PDF goes to GROBID for structured TEI XML extraction
   (far better than generic text extraction for papers with equations/
   references). Falls back to PyMuPDF raw text if GROBID is unreachable,
   so ingestion doesn't hard-fail just because a container isn't running.
3. **Structural decomposition** — Gemini tags each section
   (Definition/Theorem/Proof/Result/etc.) and extracts formal claims as
   `{statement, depends_on}` from theorem/lemma/result blocks specifically
   (not proofs or discussion, to conserve the free-tier rate limit).
   Claim dependencies within the same paper are linked via substring
   matching against the LLM's own free-text descriptions — intentionally
   simple for now; cross-paper and fuzzy matching are future work.
4. **Reference resolution** — each bibliography entry GROBID extracted is
   resolved via CrossRef (by DOI, then by title search) with Semantic
   Scholar as a fallback. Never fails the whole ingestion — an
   unresolved reference just keeps GROBID's raw extraction.
5. **Embedding** — each structural block gets an embedding vector (local
   sentence-transformers model, free, no API call) stored via pgvector.
   This is what Phase 4's novelty-check will query against.

This all runs as a FastAPI background task — the ingest endpoints return
immediately (202 Accepted) with a `Paper` row in `pending` status, and the
frontend polls `GET /papers/{id}` to show live progress.

## Dependencies

`backend/requirements.in` lists the direct dependencies with loose bounds; `backend/requirements.txt`
is the exact lock generated from it, and is what you install. It resolves for Windows, macOS and Linux
on Python 3.12 and newer, using prebuilt wheels only (no compiler needed). To change or refresh it:

```
pip install uv
cd backend
del requirements.txt          # uv reuses an existing output file's pins, so remove it first
uv pip compile requirements.in --universal --python-version 3.12 --only-binary :all: -o requirements.txt
```

then run `pytest` before committing the new lock.

## Gemini setup, quotas and privacy

**Check these before relying on any AI step.** Google changes Gemini model names and free-tier
limits often, and these notes reflect what was found in November 2026:

- **Models get retired.** `gemini-1.5-flash` is no longer available to new projects, and
  `gemini-2.5-flash` and `gemini-2.0-flash` have passed their shutdown dates. The defaults in
  `backend/.env.example` (`gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` and
  `gemini-3.5-flash` as fallbacks) are current as of this writing; see
  https://ai.google.dev/gemini-api/docs/deprecations. If you see "model not available" errors,
  update `GEMINI_MODEL` / `GEMINI_FALLBACK_MODELS` in `.env`. **If you created `.env` from an
  older `.env.example`, replace its `GEMINI_MODEL=gemini-1.5-flash` line.**
- **Free-tier quotas are small and unpublished.** Google no longer publishes them; independent
  measurements in October 2026 found about 5 requests/minute and 20/day for `gemini-3.5-flash`
  and about 15/minute for the lite models, and sources disagree. Check your own project's limits at
  https://aistudio.google.com/rate-limit. Quotas are counted per model, so the fallback models add
  headroom.
- **The app is built around that:** calls are spaced out, a per-minute limit is waited out, a
  per-day limit or retired model moves on to the next model, and work is batched (one call for a
  paper's claims; about 3 to 4 calls for a whole novelty check). When every model is exhausted you
  get a clear message, and a novelty check reports itself **inconclusive** rather than guessing.
- **Privacy.** On Gemini's free (unpaid) tier, Google's terms (versions archived through October
  2025; read the current terms yourself) say submitted content may be used to improve its products
  and reviewed by humans. Novelty checks send your **idea text** to Gemini and **search keywords**
  to arXiv and Semantic Scholar; ingestion sends **paper text** to Gemini. Don't put unpublished
  work you need to keep confidential through the free tier: describe it in general terms, or use a
  setup whose data terms you have read and accept. https://ai.google.dev/gemini-api/terms

## Novelty check (Stage 3)

The **Idea Checker** (`/ideas`) takes a description of an idea and reports whether similar work
already exists, as one of five graded verdicts with its reasoning, never a bare yes/no:

| Verdict | Meaning |
|---|---|
| Confirmed overlap | a paper states the same result using the same method |
| Same result, different method | same destination, different path (the method may still be new) |
| Partial overlap | adjacent work sharing some ingredients, or too little text to decide |
| No overlap found | nothing close turned up **in the sources searched**; not proof of novelty |
| Inconclusive | the check could not examine enough (all sources down, or no comparison succeeded) |

How it works: (1) the idea is **fingerprinted** (the construct, domain, method, parameters, and
search queries); (2) **arXiv, Semantic Scholar and your own ingested corpus** are searched, with
the corpus searched by embedding similarity (pgvector); (3) results are merged, de-duplicated and
ranked, and the top 12 kept; (4) Gemini compares your idea with each candidate, a few at a time;
(5) a **deterministic** rule set (not the LLM) turns the comparisons into one verdict; (6) the check
is stored in your **ledger** with its date, idea, verdict and sources (searchable by text, date and
verdict).

Guard rails that keep the output honest:

- A claimed overlap must come with a **verbatim quote** from the candidate's text, and the quote is
  checked against that text. An unverifiable claim is downgraded to "partial overlap" and flagged.
- Stated confidence is **capped by what was actually seen**: an abstract alone caps at "moderate",
  a title alone at "low"; only text from your own corpus can reach "high".
- "No overlap found" is **never "high" confidence**, and is "moderate" only if every external source
  was searched, embeddings were available, and at least 5 papers were compared.
- A source that failed, a quota that ran out mid-check, or missing embeddings all lower confidence
  and are listed under **"What would change this verdict"**, along with concrete papers to read.
- Candidates the model skipped are shown as "not compared", never silently counted as "no overlap".
- Only one check runs at a time per user, to protect the Gemini quota.

**Upgrading an existing install to Phase 4:** this adds two tables, so from `backend/` run
`pip install -r requirements.txt`, then `alembic revision --autogenerate -m "novelty checks"` and
`alembic upgrade head`.

## Visualization (Stage 2.6)

A paper's detail page gains **Dependency graph** and **Reference graph** tabs once
its status is `complete`. They render data Stage 2 already stored; the only new
backend code is two read-only endpoints that serve node/edge JSON:

- `GET /papers/{id}/graph/dependencies` — claims as nodes, "supports" edges
  pointing from a supporting claim to the claim that depends on it
- `GET /papers/{id}/graph/references` — this paper at the center, one node per
  stored reference, with year/field/abstract/resolution status

**Dependency graph** — layered layout (dagre), nodes colored by the type of block
the claim came from. Click a claim to highlight everything it transitively depends
on and everything that depends on it; the rest dims, and the side panel lists direct
dependencies and dependents (click one to jump to it).

**Reference graph** — depth-1 citation graph. Color by field or by publication year
(toggle). References that resolved against CrossRef/Semantic Scholar sit on the inner
ring; unresolved ones are hollow on the outer ring. Hover for the title, click for
authors, DOI link, and abstract.

**Similarity map** (`components/graphs/SimilarityMap.tsx`) — the novelty-check view
from the pipeline doc: your idea at the center, candidates placed by retrieval score
(closer = higher) and colored by verdict. It is used on each novelty check's page.

## Design notes / decisions made

**Carried over from Phase 1:**
- Role model: single enum column, not a separate roles table
- Token storage: httpOnly cookies, never touched by client-side JS
- Refresh rotation: every `/auth/refresh` call issues a brand new pair
- Audit log schema: generic on purpose, reused by ingestion logging here

**New in Phase 2:**
- **Vector storage: pgvector, not Chroma** — keeps everything in one
  Postgres instance, no separate service to run, integrates directly
  with the existing SQLAlchemy models via foreign keys.
- **GROBID via Docker, not a cloud API** — free, self-hosted, matches
  the pipeline doc's "free tooling" constraint. The `lfoppiano/grobid`
  lite image is used by default; swap to `grobid/grobid:0.8.0` in
  `docker-compose.yml` if parsing quality needs improving later.
- **Background task, not synchronous request** — ingestion can take
  30s–2min; the `Paper.status` field exists specifically so the frontend
  can poll and show progress rather than holding an HTTP connection open.
- **One embedding per structural block, not per paper** — so later
  novelty-check overlap can be localized ("this matches the Theorem in
  paper X"), not just "paper X is vaguely similar overall."
- **Claim-bearing block types are filtered before calling Gemini** —
  only theorem/lemma/result blocks get a claim-extraction call, per
  Stage 3.3's "don't waste LLM calls on weak candidates" principle,
  applied here to avoid wasting them on proofs/intros/discussion too.

## Known gaps / things to check before relying on this

**Carried over from Phase 1, still true:**
- No live Postgres test was possible in the sandbox this was built in.
  Model metadata was verified structurally; `alembic upgrade head` +
  the full auth flow against a real instance has not been run — do this
  first after cloning.
- Two unresolved npm audit findings (moderate/high, Next's PostCSS
  build tooling) that only resolve on Next.js 16 — not adopted yet to
  avoid unvetted breaking changes this early.
- CORS/cookie settings assume `localhost` dev.

**New in Phase 2 — the sandbox this was built in had no network access
to arXiv, CrossRef, Semantic Scholar, GROBID, Gemini, or HuggingFace, so
these specific pieces could not be live-tested, only verified against
their documented API shapes and with mocked responses:**
- **arXiv/CrossRef/Semantic Scholar clients** — ID extraction logic was
  tested directly; the actual HTTP calls were not. Try an ingest with a
  real arXiv ID first thing after setup (the README's "Verifying it
  works" section above uses one).
- **GROBID integration** — the TEI XML *parser* (`tei_parser.py`) was
  verified against a realistic hand-built sample document and parses
  correctly (title/authors/abstract/sections/bibliography all extract
  properly). What's unverified is GROBID's *own* output against a real
  PDF, since GROBID itself couldn't run in the sandbox.
- **Gemini structural decomposition** — the prompt-response handling
  (JSON parsing, markdown-fence stripping, length validation, invalid-
  type fallback) was thoroughly tested with mocked responses standing in
  for Gemini. The actual prompts have not been run against the real API —
  worth spot-checking the tagging/claim-extraction quality on a real
  paper and adjusting the prompts in `structural_decomposition.py` if
  the output quality isn't what you want.
- **Embedding generation** — `sentence-transformers` downloads model
  weights from HuggingFace on first use, which wasn't reachable in the
  sandbox. The code follows the library's documented API exactly, but
  genuinely has not been run. Test with:
  ```bash
  python -c "from app.services.embedding_service import embed_text; print(len(embed_text('test')))"
  ```
  — should print `384`.
- **Claim dependency linking** — this one WAS fully verified end-to-end
  against a real (SQLite) database session, including catching and
  fixing a bug in my own test harness along the way (a mock that didn't
  replicate SQLAlchemy's flush-time ID assignment, which initially made
  a correct implementation look broken). The linking logic itself —
  substring-matching a claim's `depends_on_summaries` against other
  claims from the same paper — is confirmed correct.

In short: control flow, data model, and error handling throughout the
pipeline are well-tested. The actual quality of GROBID's parsing and
Gemini's tagging/extraction on real papers is unverified and worth
checking first.

**New in Phase 3:**
- **Verified:** graph-builder logic against a real SQLAlchemy session (edge
  direction, orphan-edge filtering, label truncation, unresolved-reference
  fallback), and all three graph components rendered in headless Chromium with
  mock data (layout, click-to-expand dimming, side panels, color-mode toggle, no
  console errors).
- **Not verified:** the graph tabs against a live backend with a real ingested
  paper. The data path (API endpoints -> Next proxy -> components) type-checks and
  builds but was never run end to end.
- **Dependency graphs will often be sparse.** Claims are extracted only from
  theorem/lemma/result blocks, so definitions never become nodes, and links come
  from best-effort substring matching. Extracting definitions as claims would give
  the Definitions -> Theorems -> Results chains the pipeline doc describes.
- **Reference graph is depth 1.** The pipeline doc mentions shallow recursion;
  each extra level costs one Semantic Scholar call per reference, which Stage 2.4
  avoids to stay within free rate limits.

**New in Phase 4:**
- **Verified (offline):** fingerprint parsing; merging/ranking; quote verification; the
  comparison step (batching, missing/garbled replies, quota exhaustion mid-run); every verdict rule;
  the full pipeline end to end against a real database session with a fake Gemini that reads the
  actual prompts; corpus search including that it only ever sees the owner's papers; the API
  (validation, one-at-a-time rule, ownership, ledger filters); and the verdict screens rendered in
  a browser with mock data. Key rules were also checked by deliberately breaking them and
  confirming the tests fail.
- **Not verified:** anything involving the real services. Gemini's actual replies to the
  fingerprint and comparison prompts, arXiv and Semantic Scholar search quality and rate limits, the
  Gemini error formats the quota handling relies on, and the pgvector query in corpus search (tests
  use a Python fallback on SQLite). Run `python scripts/smoke_test.py --novelty` against the real
  stack, then judge a few verdicts yourself against papers you know.
- **The comparison is only as good as the text it sees.** For papers from arXiv/Semantic Scholar
  that is the abstract, so overlap that appears only in a paper's body is invisible; the verdict
  says so. Ingesting a paper into your corpus gives later checks its sections and claims.
- **Ranking is a heuristic.** The blend of embedding and keyword similarity decides which 12 papers
  get compared; it is not tuned. A relevant paper that ranks outside the top 12 is never compared.
- **Search recall is limited by the queries.** arXiv queries are ANDed keyword searches; if the idea
  uses non-standard names for its objects, relevant work can be missed. Rephrase and re-check.
- **Quota.** Each check uses roughly 4 to 5 Gemini calls plus one per ingested paper. On a small free
  quota that is a few checks a day.

**Fixed while building Phase 4 (affects Phases 1 to 2):** the Gemini SDK and default model from
Phase 2 were out of date (see "Gemini setup" above); claim extraction used one Gemini call per
theorem block and is now one call per paper; arXiv requests now use https and follow redirects;
refresh tokens issued within the same second were identical (breaking rotation), and now carry a
unique id.
