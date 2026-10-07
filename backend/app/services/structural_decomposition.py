"""
Stage 2.3 — the real product, not just PDF parsing. Takes the raw TEI
sections (app.services.tei_parser output) and uses Gemini to:
  1. Tag each section by type (Definition/Theorem/Proof/Result/etc.)
  2. Extract formal claims as {statement, depends_on, proves} objects

Design note: we ask the LLM to classify + extract structure from text
it's given (a comparison/extraction task), never to recall facts from
memory — same reliability principle Stage 3.4 uses for novelty-checking.
"""
from dataclasses import dataclass

from app.services.llm.gemini_client import generate_json
from app.services.tei_parser import TeiSection

_VALID_BLOCK_TYPES = {
    "abstract", "introduction", "definition", "theorem", "lemma",
    "proof", "result", "discussion", "reference_list", "other",
}


@dataclass
class TaggedBlock:
    block_type: str
    title: str | None
    content: str
    sequence: int


@dataclass
class ExtractedClaim:
    statement: str
    block_sequence: int  # which TaggedBlock this claim came from
    depends_on_summaries: list[str]  # free-text descriptions, resolved to claim ids later


_TAGGING_PROMPT = """You are analyzing a mathematics/physics research paper that has been \
split into raw sections. For EACH section below, classify it into exactly one of these types:

abstract, introduction, definition, theorem, lemma, proof, result, discussion, reference_list, other

Respond with ONLY a JSON array, one object per section, in the same order as given, each with:
{{"block_type": "<one of the types above>", "title": "<short label like 'Theorem 3.2', or null if none>"}}

Sections:
{sections_block}
"""

_CLAIM_EXTRACTION_PROMPT = """You are extracting formal mathematical/physical claims from a \
research paper section. This section has been classified as: {block_type}

Section content:
{content}

If this section states one or more formal claims (a theorem, lemma, or named result — NOT a \
proof, NOT an introduction, NOT a discussion), extract each as a JSON object with:
{{
  "statement": "<a concise restatement of the claim, in your own words, not a verbatim quote>",
  "depends_on_summaries": ["<brief description of a definition/prior result this claim relies on>", ...]
}}

If this section contains no formal claims (e.g. it's a proof, introduction, or discussion), \
respond with an empty array.

Respond with ONLY a JSON array of these objects (empty array if none apply).
"""


async def tag_sections(sections: list[TeiSection]) -> list[TaggedBlock]:
    """
    Batches all sections into one prompt for efficiency (Stage 5's
    rate-limit awareness) rather than one call per section.
    """
    if not sections:
        return []

    sections_block = "\n\n".join(
        f"[{s.sequence}] Heading: {s.heading or '(none)'}\n{s.text[:2000]}" for s in sections
    )
    prompt = _TAGGING_PROMPT.format(sections_block=sections_block)

    result = await generate_json(prompt)
    if not isinstance(result, list) or len(result) != len(sections):
        raise ValueError(
            f"Gemini tagging returned {len(result) if isinstance(result, list) else 'non-list'} "
            f"items for {len(sections)} sections — expected a 1:1 match."
        )

    tagged = []
    for section, tag in zip(sections, result):
        block_type = tag.get("block_type", "other")
        if block_type not in _VALID_BLOCK_TYPES:
            block_type = "other"
        tagged.append(
            TaggedBlock(
                block_type=block_type,
                title=tag.get("title"),
                content=section.text,
                sequence=section.sequence,
            )
        )
    return tagged


async def extract_claims(block: TaggedBlock) -> list[ExtractedClaim]:
    """
    Only called for blocks likely to contain claims (theorem/lemma/result) —
    the caller (ingestion pipeline) should filter by block_type first to
    avoid wasting LLM calls on proofs/discussion/etc.
    """
    prompt = _CLAIM_EXTRACTION_PROMPT.format(block_type=block.block_type, content=block.content[:3000])
    result = await generate_json(prompt)

    if not isinstance(result, list):
        return []

    claims = []
    for item in result:
        statement = item.get("statement")
        if not statement:
            continue
        claims.append(
            ExtractedClaim(
                statement=statement,
                block_sequence=block.sequence,
                depends_on_summaries=item.get("depends_on_summaries", []),
            )
        )
    return claims
