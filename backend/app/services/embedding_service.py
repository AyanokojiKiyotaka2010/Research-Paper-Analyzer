"""
Stage 2.5 — generates embeddings per structural block using a free,
local sentence-transformers model (no API cost, no rate limit).

The model is loaded lazily and cached at module level, since loading
is slow (~seconds) and should only happen once per process, not once
per request.

NOTE: this module could not be executed in the sandbox this was built
in — huggingface.co (where the model weights download from on first
use) was not reachable there. The code follows sentence-transformers'
documented API exactly; verify it actually runs with:
    python -c "from app.services.embedding_service import embed_text; print(embed_text('test'))"
on a machine with normal internet access before relying on it.
"""
from functools import lru_cache

from app.core.config import get_settings

settings = get_settings()


@lru_cache
def _get_model():
    # Imported here, not at module level, so importing this file doesn't
    # force-load sentence-transformers (and its torch dependency) for
    # code paths that never actually need to embed anything.
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(settings.embedding_model_name)


def embed_text(text: str) -> list[float]:
    """
    Returns a single embedding vector (length = settings.embedding_dimensions).
    Truncation of very long text is handled by the underlying model's
    tokenizer/max_seq_length — callers don't need to pre-truncate.
    """
    model = _get_model()
    vector = model.encode(text, convert_to_numpy=True)
    return vector.tolist()


def embed_batch(texts: list[str]) -> list[list[float]]:
    """
    Batched version — meaningfully faster than calling embed_text() in a
    loop when embedding many blocks from the same paper at once.
    """
    if not texts:
        return []
    model = _get_model()
    vectors = model.encode(texts, convert_to_numpy=True, batch_size=16)
    return vectors.tolist()
