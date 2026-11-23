import pytest

from app.services.llm.gemini_client import parse_json_text
from app.services.sources.arxiv_client import extract_arxiv_id


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2401.12345", "2401.12345"),
        ("2401.12345v2", "2401.12345v2"),
        ("https://arxiv.org/abs/2401.12345v2", "2401.12345v2"),
        ("arxiv.org/pdf/1706.03762", "1706.03762"),
        ("1234.5678", "1234.5678"),
        ("math/0211159", "math/0211159"),
        ("math.NT/0309302v1", "math.NT/0309302v1"),
        ("https://arxiv.org/abs/math/0211159v1", "math/0211159v1"),
        ("https://arxiv.org/pdf/hep-th/9711200", "hep-th/9711200"),
    ],
)
def test_extract_arxiv_id(raw, expected):
    assert extract_arxiv_id(raw) == expected


def test_extract_arxiv_id_rejects_garbage():
    with pytest.raises(ValueError):
        extract_arxiv_id("hello world")


def test_parse_json_text_clean_and_fenced():
    assert parse_json_text('[{"a": 1}]') == [{"a": 1}]
    assert parse_json_text('```json\n[{"a": 1}]\n```') == [{"a": 1}]
    assert parse_json_text('  {"k": "v"}  ') == {"k": "v"}


def test_parse_json_text_rejects_non_json():
    with pytest.raises(ValueError):
        parse_json_text("Sure! Here is your answer: ...")
