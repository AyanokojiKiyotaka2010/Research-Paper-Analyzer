"""
Stage 3.5 — turns per-candidate comparisons into one graded verdict. This is
plain deterministic code on purpose: the LLM judges individual candidates, but
what the check as a whole is allowed to CLAIM is decided here by explicit rules.

Rules worth knowing:
  * the verdict is the strongest overlap found among candidates whose claims
    survived verification
  * NO_OVERLAP_FOUND is never reported with "high" confidence (absence of
    evidence is not evidence of absence), and only "moderate" when every
    external source was searched, embeddings were available, and at least 5
    candidates were actually compared
  * if nothing could actually be examined (all sources failed, or no
    comparison succeeded) the verdict is INCONCLUSIVE, not "no overlap"
  * every verdict carries "what would change it": concrete next checks
"""
from dataclasses import dataclass, field

from app.services.novelty.types import CONFIDENCE_RANK, SEVERITY, Candidate, SourceReport

LABELS = {
    "CONFIRMED_OVERLAP": "Confirmed overlap",
    "RESULT_OVERLAP_METHOD_DIFFERS": "Same result, different method",
    "PARTIAL_OVERLAP": "Partial overlap",
    "NO_OVERLAP_FOUND": "No overlap found",
    "INCONCLUSIVE": "Inconclusive",
}

MIN_COMPARED_FOR_MODERATE = 5
_EXTERNAL = ("arxiv", "semantic_scholar")


@dataclass
class Aggregate:
    verdict: str
    confidence: str
    summary: str
    notes: list[str] = field(default_factory=list)


def _desc(c: Candidate) -> str:
    return f"“{c.title}”" + (f" ({c.year})" if c.year else "")


def _source_notes(sources: list[SourceReport]) -> list[str]:
    notes = []
    for s in sources:
        if s.status in ("failed", "partial"):
            what = "could not be searched" if s.status == "failed" else "was only partly searched"
            notes.append(f"{s.name} {what} ({s.error or 'unknown error'}); re-run the check when it is available.")
    return notes


def aggregate(
    candidates: list[Candidate],
    sources: list[SourceReport],
    embedding_available: bool,
    stopped_reason: str | None = None,
) -> Aggregate:
    compared = [c for c in candidates if c.compared and c.relation]
    searched = [s.name for s in sources if s.status in ("ok", "partial")]
    notes: list[str] = []

    # ---- nothing could be examined: say so rather than imply "no overlap"
    if not candidates and not searched:
        return Aggregate(
            "INCONCLUSIVE", "low",
            "No source could be searched, so nothing was checked. This says nothing about whether the idea is new.",
            _source_notes(sources) or ["Re-run the check once the sources are reachable."],
        )
    if candidates and not compared:
        reason = f" ({stopped_reason})" if stopped_reason else ""
        notes = ["Re-run the check after the Gemini quota resets, or point GEMINI_MODEL at a model with quota left."]
        return Aggregate(
            "INCONCLUSIVE", "low",
            f"{len(candidates)} candidate papers were found but none could be compared with your idea{reason}.",
            notes + _source_notes(sources),
        )

    if not candidates:
        return Aggregate(
            "NO_OVERLAP_FOUND", "low",
            f"The searches ({', '.join(searched)}) returned no candidate papers at all, so there was nothing to "
            "compare. That usually means the queries were too narrow, not that the idea is new.",
            ["Rephrase the idea with the standard names for its objects and try again."] + _source_notes(sources),
        )

    # ---- strongest overlap among compared candidates
    best = max(
        compared,
        key=lambda c: (SEVERITY[c.relation], CONFIDENCE_RANK.get(c.confidence or "low", 0), c.combined_score),
    )
    verdict = best.relation
    abstract_only = [c for c in compared if c.evidence_level != "corpus_full_text"]

    # ---- confidence
    if verdict == "NO_OVERLAP_FOUND":
        external_ok = all(s.status == "ok" for s in sources if s.name in _EXTERNAL)
        well_covered = (
            external_ok and embedding_available and not stopped_reason
            and len(compared) >= MIN_COMPARED_FOR_MODERATE
        )
        confidence = "moderate" if well_covered else "low"  # never "high": absence of evidence
    else:
        confidence = best.confidence or "low"

    # ---- summary
    if verdict == "NO_OVERLAP_FOUND":
        summary = (
            f"No overlapping work was found in the sources searched ({', '.join(searched)}); "
            f"{len(compared)} candidate papers were compared. This does not establish that the idea is new: "
            "it means nothing close turned up in those sources."
        )
    else:
        summary = f"{LABELS[verdict]}. Closest match: {_desc(best)}."
        if best.mapping:
            summary += f" {best.mapping}"

    # ---- what would change this verdict
    overlapping = [c for c in compared if SEVERITY[c.relation] > 0]
    overlapping.sort(key=lambda c: (SEVERITY[c.relation], c.combined_score), reverse=True)
    for c in overlapping[:3]:
        hint = c.verification_hint or "Read the relevant sections to confirm or rule out the overlap."
        basis = " (this comparison used only the abstract)" if c.evidence_level != "corpus_full_text" else ""
        link = f" {c.url}" if c.url else ""
        notes.append(f"Reading {_desc(c)} in full{basis} would settle it: {hint}{link}".strip())
    for c in compared:
        if c.comparison_note and "downgraded" in c.comparison_note:
            notes.append(f"The claimed overlap with {_desc(c)} could not be verified against its text; reading the paper would settle it.")
    notes += _source_notes(sources)
    if not embedding_available:
        notes.append("Embedding similarity was unavailable, so candidates were ranked by keyword overlap alone; relevant papers may have been missed.")
    if stopped_reason:
        skipped = sum(1 for c in candidates if not c.compared)
        notes.append(f"{skipped} candidate(s) were not compared because the Gemini API became unavailable ({stopped_reason}). Re-run later for a fuller check.")
    if verdict in ("NO_OVERLAP_FOUND", "PARTIAL_OVERLAP") and abstract_only:
        notes.append(
            f"{len(abstract_only)} of {len(compared)} compared papers were judged from their abstract alone; "
            "an overlap that only shows up in a paper's body would not be visible."
        )
    if verdict == "NO_OVERLAP_FOUND":
        notes.append(
            "Work outside the searched sources could still overlap: paywalled journals, MathSciNet/zbMATH, "
            "older literature, and papers whose abstracts don't mention the construction."
        )
    return Aggregate(verdict, confidence, summary, notes)
