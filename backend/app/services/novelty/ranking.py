"""
Stage 3.3 — merge, de-duplicate, score and rank candidates from every source.

Scoring is a heuristic, not a tuned model: a weighted blend of embedding
similarity (idea vs candidate text) and lexical coverage of the fingerprint's
terms, plus a small bonus when independent sources both surfaced the paper. It
only decides WHICH candidates get the (expensive) LLM comparison; the verdict
itself never depends on these scores.
"""
import logging

from app.core.config import get_settings
from app.services import embedding_service
from app.services.novelty.text_utils import (
    clip, cosine, normalize_arxiv_id, normalize_doi, normalize_title, tokenize,
)
from app.services.novelty.types import Candidate, Fingerprint

settings = get_settings()
log = logging.getLogger(__name__)

EVIDENCE_CHARS = 2500
_SOURCE_BONUS = 0.03
_MAX_BONUS = 0.06


def fingerprint_terms(fp: Fingerprint) -> set[str]:
    terms: set[str] = set()
    for text in (fp.core_construct, fp.method_type, fp.target_domain, *fp.key_parameters, *fp.search_queries):
        terms |= tokenize(text)
    return terms


def lexical_score(terms: set[str], text: str) -> float:
    """Fraction of the fingerprint's terms that appear in the candidate's text."""
    if not terms:
        return 0.0
    return len(terms & tokenize(text)) / len(terms)


def _keys(c: Candidate) -> list[str]:
    keys = []
    if c.arxiv_id:
        keys.append(f"arxiv:{normalize_arxiv_id(c.arxiv_id)}")
    if c.doi:
        keys.append(f"doi:{normalize_doi(c.doi)}")
    if c.semantic_scholar_id:
        keys.append(f"s2:{c.semantic_scholar_id}")
    title = normalize_title(c.title)
    if title:
        keys.append(f"title:{title}")
    return keys


def _merge_into(base: Candidate, other: Candidate) -> None:
    for name in ("url", "arxiv_id", "doi", "semantic_scholar_id", "year", "corpus_paper_id"):
        if getattr(base, name) is None:
            setattr(base, name, getattr(other, name))
    if not base.authors:
        base.authors = other.authors
    for source in other.sources:
        if source not in base.sources:
            base.sources.append(source)
    if len(other.abstract or "") > len(base.abstract or ""):
        base.abstract = other.abstract
    # Full-text corpus evidence beats an abstract from the web.
    if other.evidence_level == "corpus_full_text" and base.evidence_level != "corpus_full_text":
        base.evidence_text, base.evidence_level = other.evidence_text, other.evidence_level
    if other.embedding_score is not None:
        base.embedding_score = max(base.embedding_score or 0.0, other.embedding_score)


def merge_candidates(candidates: list[Candidate]) -> list[Candidate]:
    """Collapses duplicates (same arXiv id, DOI, Semantic Scholar id, or title) across sources."""
    merged: list[Candidate] = []
    index: dict[str, Candidate] = {}
    for cand in candidates:
        existing = next((index[k] for k in _keys(cand) if k in index), None)
        if existing is None:
            merged.append(cand)
            target = cand
        else:
            _merge_into(existing, cand)
            target = existing
        for key in _keys(target):
            index[key] = target
    return merged


def finalize_evidence(c: Candidate) -> None:
    """Sets what the comparison will be shown, and how much weight it can bear."""
    if c.evidence_level == "corpus_full_text" and c.evidence_text:
        return
    abstract = clip(c.abstract, EVIDENCE_CHARS)
    if abstract:
        c.evidence_text = f"Title: {c.title}\nAbstract: {abstract}"
        c.evidence_level = "abstract_only"
    else:
        c.evidence_text = f"Title: {c.title}\n(No abstract was available for this paper.)"
        c.evidence_level = "title_only"


def score_candidates(
    candidates: list[Candidate], terms: set[str], idea_vec: list[float] | None
) -> bool:
    """
    Fills lexical/embedding/combined scores in place. Returns whether embedding
    similarity was available (it needs the local model; if that fails, ranking
    falls back to lexical-only and the verdict's confidence says so).
    """
    embedding_ok = idea_vec is not None
    if embedding_ok:
        needs_embedding = [c for c in candidates if c.embedding_score is None]
        if needs_embedding:
            try:
                vectors = embedding_service.embed_batch([f"{c.title}. {c.abstract or ''}" for c in needs_embedding])
                for cand, vec in zip(needs_embedding, vectors):
                    cand.embedding_score = max(0.0, cosine(idea_vec, vec))
            except Exception as exc:  # noqa: BLE001 — model download/load failures vary widely
                log.warning("Embedding scoring failed, ranking lexically: %s", exc)
                embedding_ok = False

    weight = settings.novelty_embedding_weight
    for c in candidates:
        c.lexical_score = lexical_score(terms, f"{c.title} {c.abstract or ''} {c.evidence_text}")
        if embedding_ok and c.embedding_score is not None:
            base = weight * c.embedding_score + (1 - weight) * c.lexical_score
        else:
            base = c.lexical_score
        bonus = min(_MAX_BONUS, _SOURCE_BONUS * max(0, len(c.sources) - 1))
        c.combined_score = min(1.0, base + bonus)
    return embedding_ok


def rank_and_filter(candidates: list[Candidate], top_n: int) -> list[Candidate]:
    return sorted(candidates, key=lambda c: c.combined_score, reverse=True)[:top_n]
