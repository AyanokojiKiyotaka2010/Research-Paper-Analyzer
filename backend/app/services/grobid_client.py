"""
GROBID client (Stage 2.2). GROBID runs as a separate service (see
docker-compose.yml) and returns TEI XML for a submitted PDF.
Docs: https://grobid.readthedocs.io/en/latest/Grobid-service/
"""
import httpx

from app.core.config import get_settings

settings = get_settings()


class GrobidUnavailableError(Exception):
    """Raised when GROBID can't be reached — callers should fall back to PyMuPDF."""


async def parse_pdf_to_tei(pdf_path: str) -> str:
    """
    Submits a PDF to GROBID's processFulltextDocument endpoint and
    returns the TEI XML response. Raises GrobidUnavailableError if the
    service is unreachable (caller should fall back to app.services.pdf_fallback).
    """
    url = f"{settings.grobid_url}/api/processFulltextDocument"

    try:
        with open(pdf_path, "rb") as f:
            files = {"input": (pdf_path, f, "application/pdf")}
            async with httpx.AsyncClient(timeout=settings.grobid_timeout_seconds) as client:
                resp = await client.post(
                    url,
                    files=files,
                    data={
                        "consolidateHeader": "1",
                        "consolidateCitations": "1",
                        "includeRawCitations": "1",
                    },
                )
    except httpx.ConnectError as exc:
        raise GrobidUnavailableError(f"GROBID unreachable at {settings.grobid_url}") from exc

    if resp.status_code != 200:
        raise GrobidUnavailableError(f"GROBID returned status {resp.status_code}: {resp.text[:500]}")

    return resp.text


async def is_grobid_alive() -> bool:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{settings.grobid_url}/api/isalive")
        return resp.status_code == 200
    except httpx.RequestError:
        return False
