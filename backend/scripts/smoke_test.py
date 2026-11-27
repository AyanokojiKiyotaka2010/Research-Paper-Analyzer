#!/usr/bin/env python3
"""
Live end-to-end smoke test against a RUNNING backend (real Postgres, GROBID,
Gemini, arXiv). Exercises everything built so far:

  Phase 1  health, register, login, /me, refresh-token rotation + replay rejection
  Phase 2  ingest a real arXiv paper, poll status to completion, check the
           extracted blocks / claims / references
  Phase 3  both graph endpoints, cross-checked against the paper detail
  Phase 4  (opt-in with --novelty) a novelty check end to end: verdict, sources,
           candidates, the honesty invariants, and the ledger filters
  cleanup  list, delete (skip with --keep)

Usage (backend running on :8000, venv active):
    python scripts/smoke_test.py
    python scripts/smoke_test.py --arxiv-id 2401.00001 --timeout 600 --keep
    python scripts/smoke_test.py --novelty        # also runs a novelty check (spends ~5 Gemini calls)

Exit code 0 = no failures (warnings are allowed), 1 = at least one failure.
"""
import argparse
import sys
import time
import uuid

import httpx

PASS, FAIL, WARN = "PASS", "FAIL", "WARN"
results: list[tuple[str, str]] = []


def report(status: str, name: str, detail: str = "") -> bool:
    results.append((status, name))
    print(f"  [{status}] {name}" + (f"  — {detail}" if detail else ""))
    return status != FAIL


def check(name: str, condition: bool, detail: str = "") -> bool:
    return report(PASS if condition else FAIL, name, "" if condition else detail)


def section(title: str) -> None:
    print(f"\n{title}")


def failure_hint(error: str) -> str:
    low = error.lower()
    if "grobid" in low:
        return "GROBID container not reachable: check `docker ps` and http://localhost:8070/api/isalive"
    if "gemini" in low or "api key" in low or "api_key" in low:
        return "Gemini problem: set GEMINI_API_KEY in backend/.env (free key: aistudio.google.com/app/apikey), then restart the backend"
    if "huggingface" in low or "sentence" in low or "model" in low:
        return "Embedding model could not load/download (needs internet on first use)"
    if "arxiv" in low:
        return "arXiv fetch failed: check internet access and the arXiv id"
    return "see the error above and the uvicorn terminal output"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--arxiv-id", default="1706.03762", help="paper to ingest (default: Attention Is All You Need)")
    parser.add_argument("--timeout", type=int, default=300, help="seconds to wait for ingestion")
    parser.add_argument("--keep", action="store_true", help="do not delete the ingested paper or novelty check afterwards")
    parser.add_argument("--novelty", action="store_true", help="also run a novelty check (uses Gemini quota; the idea text is sent to Google)")
    parser.add_argument("--idea", default="Bound the gaps between consecutive primes using a geometric summation over the gaps themselves, with a ratio parameter.",
                        help="idea text for --novelty (generic by default; do not use unpublished work here)")
    parser.add_argument("--novelty-timeout", type=int, default=420, help="seconds to wait for the novelty check")
    args = parser.parse_args()

    http = httpx.Client(base_url=args.base_url, timeout=30)
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    password = "smoke-test-password-123"

    # ---------------------------------------------------------------- Phase 1
    section("Phase 1 — foundation")
    try:
        health = http.get("/health")
    except httpx.ConnectError:
        print(f"\nCannot reach {args.base_url}. Is `uvicorn app.main:app --port 8000` running?")
        return 1
    check("GET /health returns ok", health.status_code == 200 and health.json().get("status") == "ok", health.text)
    if health.json().get("grobid_available"):
        report(PASS, "GROBID reachable from the backend")
    else:
        report(WARN, "GROBID not reachable", "ingestion will fall back to PyMuPDF with weaker structure; run `docker compose up -d` and wait a minute or two")

    reg = http.post("/auth/register", json={"email": email, "password": password})
    if not check("register new user", reg.status_code == 201, reg.text):
        return 1
    login = http.post("/auth/login", json={"email": email, "password": password})
    if not check("login", login.status_code == 200, login.text):
        return 1
    tokens = login.json()
    check("wrong password is rejected", http.post("/auth/login", json={"email": email, "password": "nope-nope-nope"}).status_code == 401)

    me = http.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    check("/auth/me returns this user", me.status_code == 200 and me.json().get("email") == email, me.text)

    rot = http.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    if check("refresh issues a new token pair", rot.status_code == 200, rot.text):
        new = rot.json()
        check("new refresh token differs from the old one", new["refresh_token"] != tokens["refresh_token"])
        replay = http.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        check("replaying the old refresh token is rejected", replay.status_code == 401, f"got {replay.status_code}")
        tokens = new
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # ---------------------------------------------------------------- Phase 2
    section(f"Phase 2 — ingesting arXiv:{args.arxiv_id}")
    start = http.post("/papers/ingest/arxiv", json={"arxiv_id": args.arxiv_id}, headers=headers)
    if not check("ingest request accepted (202)", start.status_code == 202, start.text):
        return 1
    paper_id = start.json()["id"]
    print(f"  paper id: {paper_id}")

    last_status, begun = None, time.time()
    detail = None
    while time.time() - begun < args.timeout:
        resp = http.get(f"/papers/{paper_id}", headers=headers)
        if resp.status_code == 401:  # access token (15 min) expired during a long wait
            tokens = http.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
            headers = {"Authorization": f"Bearer {tokens['access_token']}"}
            continue
        detail = resp.json()
        if detail["status"] != last_status:
            last_status = detail["status"]
            print(f"  … status: {last_status} ({time.time() - begun:.0f}s)")
        if last_status in ("complete", "failed"):
            break
        time.sleep(3)

    if last_status == "failed":
        report(FAIL, "ingestion completed", f"status=failed; error: {detail.get('error_message')}")
        print(f"\n  Hint: {failure_hint(detail.get('error_message') or '')}")
        return 1
    if not check(f"ingestion finished within {args.timeout}s", last_status == "complete", f"stuck at status={last_status}"):
        return 1

    check("title extracted", bool(detail.get("title")), "title is empty")
    check("abstract extracted", bool(detail.get("abstract")), "abstract is empty")
    blocks, claims, refs = detail["blocks"], detail["claims"], detail["references"]
    print(f"  extracted: {len(blocks)} blocks, {len(claims)} claims, {len(refs)} references")
    if blocks:
        report(PASS, "structural blocks stored")
    else:
        report(WARN, "no structural blocks", "GROBID returned no sections or the paper had none")
    if not claims:
        report(WARN, "no claims extracted", "normal for papers without formal theorems (e.g. ML papers); try a math paper with --arxiv-id")
    if refs:
        resolved = sum(1 for r in refs if r["resolved_via"])
        report(PASS, "references stored", f"{resolved}/{len(refs)} resolved via CrossRef/Semantic Scholar")
    else:
        report(WARN, "no references", "expected if GROBID was unavailable (PyMuPDF fallback has no bibliography)")

    # ---------------------------------------------------------------- Phase 3
    section("Phase 3 — graph endpoints")
    dep = http.get(f"/papers/{paper_id}/graph/dependencies", headers=headers)
    if check("dependency graph endpoint", dep.status_code == 200, dep.text):
        g = dep.json()
        expected_edges = sum(len(c["depends_on"]) for c in claims)
        check("one graph node per claim", len(g["nodes"]) == len(claims), f"{len(g['nodes'])} nodes vs {len(claims)} claims")
        check("graph edges match claim dependencies", len(g["edges"]) == expected_edges, f"{len(g['edges'])} vs {expected_edges}")
    refg = http.get(f"/papers/{paper_id}/graph/references", headers=headers)
    if check("reference graph endpoint", refg.status_code == 200, refg.text):
        g = refg.json()
        check("reference graph = paper + one node per reference", len(g["nodes"]) == 1 + len(refs), f"{len(g['nodes'])} nodes vs 1+{len(refs)}")
        check("reference graph has one citing edge per reference", len(g["edges"]) == len(refs))

    # ---------------------------------------------------------------- Phase 4
    check_id = None
    if args.novelty:
        section("Phase 4 — novelty check")
        start = http.post("/ideas/check", json={"idea_text": args.idea}, headers=headers)
        if check("novelty check accepted (202)", start.status_code == 202, start.text):
            check_id = start.json()["id"]
            dup = http.post("/ideas/check", json={"idea_text": args.idea + " (second)"}, headers=headers)
            check("a second check is refused while one is running (409)", dup.status_code == 409, f"got {dup.status_code}")

            last, begun, nc = None, time.time(), None
            while time.time() - begun < args.novelty_timeout:
                resp = http.get(f"/ideas/checks/{check_id}", headers=headers)
                if resp.status_code == 401:
                    tokens = http.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
                    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
                    continue
                nc = resp.json()
                if nc["status"] != last:
                    last = nc["status"]
                    print(f"  … status: {last} ({time.time() - begun:.0f}s)")
                if last in ("complete", "failed"):
                    break
                time.sleep(3)

            if last == "failed":
                report(FAIL, "novelty check completed", f"status=failed; error: {nc.get('error_message')}")
                print(f"\n  Hint: {failure_hint(nc.get('error_message') or '')}")
            elif check(f"novelty check finished within {args.novelty_timeout}s", last == "complete", f"stuck at status={last}"):
                verdicts = {"CONFIRMED_OVERLAP", "RESULT_OVERLAP_METHOD_DIFFERS", "PARTIAL_OVERLAP", "NO_OVERLAP_FOUND", "INCONCLUSIVE"}
                cands = nc["candidates"]
                print(f"  verdict: {nc['overall_verdict']} (confidence {nc['confidence']}); {len(cands)} candidates")
                print(f"  summary: {nc['summary']}")
                check("verdict is a known category", nc["overall_verdict"] in verdicts, str(nc["overall_verdict"]))
                check("confidence is low/moderate/high", nc["confidence"] in ("low", "moderate", "high"), str(nc["confidence"]))
                check("summary and verification notes present", bool(nc["summary"]) and isinstance(nc["verification_notes"], list))
                fp = nc.get("fingerprint") or {}
                check("idea was fingerprinted", bool(fp.get("core_construct")) and bool(fp.get("search_queries")), str(fp))

                sources = {r["name"]: r for r in (nc["sources_report"] or [])}
                check("all three sources reported", set(sources) == {"arxiv", "semantic_scholar", "corpus"}, str(list(sources)))
                for name, r in sources.items():
                    detail = f"{r['status']}, {r['count']} papers" + (f" ({r['error']})" if r["error"] else "")
                    (report(WARN, f"source {name}", detail) if r["status"] in ("failed", "partial") else report(PASS, f"source {name}", detail))

                check("candidate ranks are 1..n in order", [c["rank"] for c in cands] == list(range(1, len(cands) + 1)))
                for c in cands:
                    if c["compared"]:
                        if c["relation"] not in verdicts - {"INCONCLUSIVE"}:
                            check("compared candidates have a valid relation", False, f"{c['title']}: {c['relation']}")
                            break
                else:
                    report(PASS, "compared candidates have valid relations")
                unverified = [c["title"] for c in cands if c["relation"] in ("CONFIRMED_OVERLAP", "RESULT_OVERLAP_METHOD_DIFFERS") and c["quote_verified"] is not True]
                check("every claimed overlap has a verified supporting quote", not unverified, f"unverified: {unverified}")
                if nc["overall_verdict"] == "NO_OVERLAP_FOUND":
                    check("'no overlap found' is never reported with high confidence", nc["confidence"] != "high", f"got {nc['confidence']}")
                if nc["overall_verdict"] == "INCONCLUSIVE":
                    report(WARN, "check was inconclusive", "usually Gemini quota or sources being down; see the summary above")

                word = max(args.idea.split(), key=len)
                led = http.get("/ideas/checks", params={"q": word}, headers=headers)
                check("ledger text search finds the check", led.status_code == 200 and any(i["id"] == check_id for i in led.json()), led.text[:200])
                led = http.get("/ideas/checks", params={"verdict": nc["overall_verdict"]}, headers=headers)
                check("ledger verdict filter finds the check", led.status_code == 200 and any(i["id"] == check_id for i in led.json()))

    # ---------------------------------------------------------------- cleanup
    section("Listing and cleanup")
    listing = http.get("/papers", headers=headers)
    check("paper appears in the list", listing.status_code == 200 and any(p["id"] == paper_id for p in listing.json()))
    if args.keep:
        report(WARN, "paper kept (--keep)", f"view it in the UI: /papers/{paper_id}" + (f" and /ideas/{check_id}" if check_id else ""))
    else:
        check("delete paper", http.delete(f"/papers/{paper_id}", headers=headers).status_code == 204)
        check("deleted paper is gone", http.get(f"/papers/{paper_id}", headers=headers).status_code == 404)
        if check_id:
            check("delete novelty check", http.delete(f"/ideas/checks/{check_id}", headers=headers).status_code == 204)
            check("deleted check is gone", http.get(f"/ideas/checks/{check_id}", headers=headers).status_code == 404)

    # ---------------------------------------------------------------- summary
    failures = [n for s, n in results if s == FAIL]
    warnings = [n for s, n in results if s == WARN]
    print(f"\n{len(results) - len(failures) - len(warnings)} passed, {len(warnings)} warnings, {len(failures)} failed")
    for n in failures:
        print(f"  FAILED: {n}")
    print("\nNot covered here (check by eye in the browser): the graph tabs and the Idea Checker pages render correctly.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
