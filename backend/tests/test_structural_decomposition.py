import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.services.structural_decomposition import TaggedBlock, extract_claims, tag_sections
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


def test_extract_claims_parses_and_skips_blank_statements():
    block = TaggedBlock(block_type="theorem", title="Theorem 1", content="...", sequence=1)
    reply = [
        {"statement": "Gaps are bounded", "depends_on_summaries": ["Definition of gap"]},
        {"statement": "", "depends_on_summaries": []},
        {"depends_on_summaries": []},
    ]
    with patch(PATH, AsyncMock(return_value=reply)):
        claims = asyncio.run(extract_claims(block))
    assert len(claims) == 1
    assert claims[0].statement == "Gaps are bounded"
    assert claims[0].depends_on_summaries == ["Definition of gap"]
    assert claims[0].block_sequence == 1


def test_extract_claims_non_list_reply_gives_no_claims():
    block = TaggedBlock(block_type="result", title=None, content="...", sequence=0)
    with patch(PATH, AsyncMock(return_value={"unexpected": True})):
        assert asyncio.run(extract_claims(block)) == []
