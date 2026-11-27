"""Phase 4 endpoints: starting checks, the ledger (list/filter), detail, isolation, delete."""
import uuid
from datetime import datetime, timedelta, timezone

from app.models.novelty import NoveltyCandidate, NoveltyCheck

IDEA = "I want to bound prime gaps using a geometric summation over the gaps themselves."


def add_check(db, owner_id, *, text=IDEA, status="complete", verdict=None, created=None, updated=None, **kw):
    check = NoveltyCheck(owner_id=uuid.UUID(owner_id), idea_text=text, status=status, overall_verdict=verdict, confidence="low" if verdict else None, **kw)
    if created:
        check.created_at = created
    db.add(check)
    db.commit()
    if updated:
        check.updated_at = updated
        db.commit()
    return check


def utc(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=timezone.utc)


def test_start_check_creates_a_pending_check_and_logs_it(client, make_user):
    headers, _, _ = make_user()
    r = client.post("/ideas/check", json={"idea_text": IDEA}, headers=headers)
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "pending" and body["idea_text"] == IDEA and body["overall_verdict"] is None
    assert client.get(f"/ideas/checks/{body['id']}", headers=headers).status_code == 200


def test_idea_text_is_validated(client, make_user):
    headers, _, _ = make_user()
    assert client.post("/ideas/check", json={"idea_text": "too short"}, headers=headers).status_code == 422
    assert client.post("/ideas/check", json={"idea_text": "x" * 8001}, headers=headers).status_code == 422
    assert client.post("/ideas/check", json={}, headers=headers).status_code == 422


def test_requires_login(client):
    assert client.post("/ideas/check", json={"idea_text": IDEA}).status_code in (401, 403)
    assert client.get("/ideas/checks").status_code in (401, 403)


def test_only_one_check_runs_at_a_time(client, make_user):
    headers, _, _ = make_user()
    assert client.post("/ideas/check", json={"idea_text": IDEA}, headers=headers).status_code == 202
    second = client.post("/ideas/check", json={"idea_text": IDEA + " Another."}, headers=headers)
    assert second.status_code == 409 and "already running" in second.json()["detail"]


def test_a_finished_check_does_not_block_the_next(client, make_user, db):
    headers, _, user_id = make_user()
    add_check(db, user_id, status="complete", verdict="NO_OVERLAP_FOUND")
    add_check(db, user_id, status="failed")
    assert client.post("/ideas/check", json={"idea_text": IDEA}, headers=headers).status_code == 202


def test_a_stale_in_progress_check_does_not_block_forever(client, make_user, db):
    headers, _, user_id = make_user()
    add_check(db, user_id, status="comparing", updated=datetime.now(timezone.utc) - timedelta(hours=2))  # e.g. the server restarted mid-run
    assert client.post("/ideas/check", json={"idea_text": IDEA}, headers=headers).status_code == 202


def test_other_users_running_check_does_not_block_me(client, make_user, db):
    headers_a, _, _ = make_user()
    headers_b, _, _ = make_user()
    assert client.post("/ideas/check", json={"idea_text": IDEA}, headers=headers_a).status_code == 202
    assert client.post("/ideas/check", json={"idea_text": IDEA}, headers=headers_b).status_code == 202


def test_checks_are_private_to_their_owner(client, make_user, db):
    headers_a, _, user_a = make_user()
    headers_b, _, _ = make_user()
    check = add_check(db, user_a, verdict="CONFIRMED_OVERLAP")
    assert client.get(f"/ideas/checks/{check.id}", headers=headers_b).status_code == 404
    assert client.delete(f"/ideas/checks/{check.id}", headers=headers_b).status_code == 404
    assert client.get("/ideas/checks", headers=headers_b).json() == []
    assert client.get(f"/ideas/checks/{check.id}", headers=headers_a).status_code == 200


def test_detail_returns_candidates_in_rank_order_with_comparison_fields(client, make_user, db):
    headers, _, user_id = make_user()
    check = add_check(db, user_id, verdict="PARTIAL_OVERLAP", summary="s", verification_notes=["read it"],
                      sources_report=[{"name": "arxiv", "status": "ok", "queries_run": 2, "queries_failed": 0, "count": 5, "error": None}],
                      fingerprint={"core_construct": "x"})
    for rank, title in ((2, "Second"), (1, "First")):
        db.add(NoveltyCandidate(check_id=check.id, rank=rank, title=title, evidence_level="abstract_only", lexical_score=0.2,
                                combined_score=0.5 / rank, compared=True, relation="PARTIAL_OVERLAP", confidence="low",
                                evidence_quote="a quote", quote_verified=True, sources=["arxiv"]))
    db.commit()

    body = client.get(f"/ideas/checks/{check.id}", headers=headers).json()
    assert [c["title"] for c in body["candidates"]] == ["First", "Second"]
    assert body["candidates"][0]["quote_verified"] is True and body["candidates"][0]["relation"] == "PARTIAL_OVERLAP"
    assert body["verification_notes"] == ["read it"] and body["sources_report"][0]["name"] == "arxiv"
    assert body["fingerprint"] == {"core_construct": "x"}


def test_ledger_lists_newest_first_with_previews(client, make_user, db):
    headers, _, user_id = make_user()
    add_check(db, user_id, text="older idea about knots " * 20, verdict="NO_OVERLAP_FOUND", created=utc(2026, 1, 5))
    add_check(db, user_id, text="newer idea about primes", verdict="CONFIRMED_OVERLAP", created=utc(2026, 3, 9))
    items = client.get("/ideas/checks", headers=headers).json()
    assert [i["idea_preview"][:5] for i in items] == ["newer", "older"]
    assert len(items[1]["idea_preview"]) <= 200 and items[0]["overall_verdict"] == "CONFIRMED_OVERLAP"


def test_ledger_filters_by_date_verdict_and_text(client, make_user, db):
    headers, _, user_id = make_user()
    add_check(db, user_id, text="primes and gaps", verdict="CONFIRMED_OVERLAP", created=utc(2026, 1, 10))
    add_check(db, user_id, text="knots and braids", verdict="NO_OVERLAP_FOUND", created=utc(2026, 2, 10))
    add_check(db, user_id, text="primes in arithmetic progressions", verdict="NO_OVERLAP_FOUND", created=utc(2026, 3, 10))

    def previews(**params):
        return sorted(i["idea_preview"] for i in client.get("/ideas/checks", params=params, headers=headers).json())

    assert previews(since="2026-02-01") == ["knots and braids", "primes in arithmetic progressions"]
    assert previews(until="2026-02-10") == ["knots and braids", "primes and gaps"]  # 'until' includes that whole day
    assert previews(since="2026-02-01", until="2026-02-28") == ["knots and braids"]
    assert previews(verdict="NO_OVERLAP_FOUND") == ["knots and braids", "primes in arithmetic progressions"]
    assert previews(q="PRIMES") == ["primes and gaps", "primes in arithmetic progressions"]  # case-insensitive
    assert previews(q="primes", verdict="NO_OVERLAP_FOUND") == ["primes in arithmetic progressions"]
    assert len(client.get("/ideas/checks", params={"limit": 2}, headers=headers).json()) == 2


def test_text_search_treats_percent_and_underscore_literally(client, make_user, db):
    headers, _, user_id = make_user()
    add_check(db, user_id, text="a 100% sure bound", verdict="NO_OVERLAP_FOUND")
    add_check(db, user_id, text="an unrelated idea", verdict="NO_OVERLAP_FOUND")
    assert len(client.get("/ideas/checks", params={"q": "%"}, headers=headers).json()) == 1
    assert len(client.get("/ideas/checks", params={"q": "_"}, headers=headers).json()) == 0


def test_bad_filters_are_rejected(client, make_user):
    headers, _, _ = make_user()
    assert client.get("/ideas/checks", params={"verdict": "SURE_WHY_NOT"}, headers=headers).status_code == 422
    assert client.get("/ideas/checks", params={"since": "not-a-date"}, headers=headers).status_code == 422
    assert client.get("/ideas/checks", params={"limit": 0}, headers=headers).status_code == 422


def test_delete_removes_the_check(client, make_user, db):
    headers, _, user_id = make_user()
    check = add_check(db, user_id, verdict="NO_OVERLAP_FOUND")
    assert client.delete(f"/ideas/checks/{check.id}", headers=headers).status_code == 204
    assert client.get(f"/ideas/checks/{check.id}", headers=headers).status_code == 404
