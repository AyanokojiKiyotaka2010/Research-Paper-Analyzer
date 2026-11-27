import math
import re
import unicodedata

_STOPWORDS = frozenset(
    "a an and are as at be by for from has have in into is it its of on or that the their this to "
    "was were which with via using use over under between than then also can new such these those".split()
)
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9\-]+")


def tokenize(text: str | None) -> set[str]:
    """Lowercased content words (3+ chars, no stopwords)."""
    if not text:
        return set()
    return {w for w in _WORD_RE.findall(text.lower()) if len(w) >= 3 and w not in _STOPWORDS}


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def normalize_arxiv_id(raw: str | None) -> str | None:
    """Drops the version suffix and URL prefix so 2401.12345v2 and 2401.12345 match."""
    if not raw:
        return None
    raw = raw.strip().split("/abs/")[-1]
    return re.sub(r"v\d+$", "", raw) or None


def normalize_doi(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    return raw or None


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    text = unicodedata.normalize("NFKC", title).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def normalize_for_match(text: str) -> str:
    """Case/punctuation/whitespace-insensitive form used for quote verification."""
    text = unicodedata.normalize("NFKC", text).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def clip(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
