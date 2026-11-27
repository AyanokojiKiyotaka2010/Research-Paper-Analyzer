import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.services.structural_decomposition import TaggedBlock, extract_claims_batch, tag_sections
from app.services.tei_parser import TeiSection

SECTIONS = [
    TeiSection(heading="1 Introduction", text="Prime distribution has been studied.", sequence=0),
    TeiSection(heading="2 Main Theorem", text="Theorem 1. The gap is bounded.", sequence=1),
]
PATH = "app.services.structural_decomposition.generate_json"


def test_tag_sections_happy_path():
    reply = [{"block_type": "introduction", "title": None}, {"block_type": "theorem", "title": "Theorem 1"}]
    with patch(PATH, AsyncMock(return_value=reply)):
        tagged = asyncio.run(tag_sections(SECTIONS))
    assert [t.block_type for t in tagged] == ["introduction", "theorem"]
    assert tagged[1].title == "Theorem 1" and tagged[1].sequence == 1


def test_tag_sections_rejects_length_mismatch():
    with patch(PATH, AsyncMock(return_value=[{"block_type": "introduction", "title": None}])):
        with pytest.raises(ValueError, match="1:1"):
            asyncio.run(tag_sections(SECTIONS))


def test_tag_sections_rejects_non_list():
    with patch(PATH, AsyncMock(return_value={"oops": 1})):
        with pytest.raises(ValueError):
            asyncio.run(tag_sections(SECTIONS))


def test_invalid_block_type_falls_back_to_other():
    reply = [{"block_type": "nonsense", "title": None}, {"block_type": "theorem", "title": None}]
    with patch(PATH, AsyncMock(return_value=reply)):
        tagged = asyncio.run(tag_sections(SECTIONS))
    assert tagged[0].block_type == "other"


def test_tag_sections_empty_input_makes_no_llm_call():
    mock = AsyncMock()
    with patch(PATH, mock):
        assert asyncio.run(tag_sections([])) == []
    mock.assert_not_called()


def _blocks():
    return [
        TaggedBlock(block_type="theorem", title="Theorem 1", content="Gaps are bounded.", sequence=1),
        TaggedBlock(block_type="result", title=None, content="Bound is tight.", sequence=4),
    ]


def test_extract_claims_batch_uses_one_call_for_many_blocks():
    reply = [
        {"block_sequence": 1, "statement": "Gaps are bounded", "depends_on_summaries": ["Definition of gap"]},
        {"block_sequence": 4, "statement": "The bound is tight", "depends_on_summaries": []},
    ]
    mock = AsyncMock(return_value=reply)
    with patch(PATH, mock):
        claims = asyncio.run(extract_claims_batch(_blocks()))
    assert mock.call_count == 1
    assert [(c.block_sequence, c.statement) for c in claims] == [(1, "Gaps are bounded"), (4, "The bound is tight")]
    assert claims[0].depends_on_summaries == ["Definition of gap"]


def test_extract_claims_batch_discards_malformed_and_unknown_block_claims():
    reply = [
        {"block_sequence": 1, "statement": "", "depends_on_summaries": []},      # blank statement
        {"block_sequence": 99, "statement": "from a block we never sent"},        # unknown block
        {"block_sequence": "n/a", "statement": "unparseable sequence"},
        {"statement": "no sequence at all"},
        "not even an object",
        {"block_sequence": "4", "statement": "string sequence is accepted", "depends_on_summaries": "oops"},
    ]
    with patch(PATH, AsyncMock(return_value=reply)):
        claims = asyncio.run(extract_claims_batch(_blocks()))
    assert [(c.block_sequence, c.statement, c.depends_on_summaries) for c in claims] == [(4, "string sequence is accepted", [])]


def test_extract_claims_batch_non_list_reply_gives_no_claims():
    with patch(PATH, AsyncMock(return_value={"unexpected": True})):
        assert asyncio.run(extract_claims_batch(_blocks())) == []


def test_extract_claims_batch_empty_input_makes_no_llm_call():
    mock = AsyncMock()
    with patch(PATH, mock):
        assert asyncio.run(extract_claims_batch([])) == []
    mock.assert_not_called()


def test_extract_claims_batch_splits_oversized_input_into_several_calls():
    big = [TaggedBlock(block_type="theorem", title=None, content="x" * 3000, sequence=i) for i in range(25)]  # 75k chars
    mock = AsyncMock(return_value=[])
    with patch(PATH, mock):
        asyncio.run(extract_claims_batch(big))
    assert mock.call_count == 3  # 30k-char batches
