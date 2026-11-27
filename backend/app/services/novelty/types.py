import uuid
from dataclasses import asdict, dataclass, field

# The four graded outcomes of Stage 3.5, plus INCONCLUSIVE (see models.novelty.Verdict).
RELATIONS = ("CONFIRMED_OVERLAP", "RESULT_OVERLAP_METHOD_DIFFERS", "PARTIAL_OVERLAP", "NO_OVERLAP_FOUND")
SEVERITY = {"NO_OVERLAP_FOUND": 0, "PARTIAL_OVERLAP": 1, "RESULT_OVERLAP_METHOD_DIFFERS": 2, "CONFIRMED_OVERLAP": 3}
CONFIDENCE_RANK = {"low": 0, "moderate": 1, "high": 2}
CONFIDENCE_BY_RANK = {v: k for k, v in CONFIDENCE_RANK.items()}

# The most confidence a comparison may claim given what it was actually shown.
EVIDENCE_CONFIDENCE_CAP = {"corpus_full_text": "high", "abstract_only": "moderate", "title_only": "low"}


@dataclass
class Fingerprint:
    core_construct: str
    target_domain: str
    method_type: str
    key_parameters: list[str]
    search_queries: list[str]

    def to_dict(self) -> dict:
        return asdict(self)

    def focus_text(self) -> str:
        """A compact statement of what is being proposed, used for embedding."""
        parts = [self.core_construct, self.method_type, self.target_domain, ", ".join(self.key_parameters)]
        return ". ".join(p for p in parts if p)


@dataclass
class SourceReport:
    name: str
    status: str = "ok"  # ok | partial | failed | skipped
    queries_run: int = 0
    queries_failed: int = 0
    count: int = 0
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Candidate:
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    url: str | None = None
    arxiv_id: str | None = None
    doi: str | None = None
    semantic_scholar_id: str | None = None
    corpus_paper_id: uuid.UUID | None = None
    sources: list[str] = field(default_factory=list)
    abstract: str | None = None
    # Exactly the text the comparison step is shown (and quotes are verified against).
    evidence_text: str = ""
    evidence_level: str = "abstract_only"

    lexical_score: float = 0.0
    embedding_score: float | None = None
    combined_score: float = 0.0

    compared: bool = False
    relation: str | None = None
    confidence: str | None = None
    mapping: str | None = None
    differences: str | None = None
    evidence_quote: str | None = None
    quote_verified: bool | None = None
    verification_hint: str | None = None
    comparison_note: str | None = None
