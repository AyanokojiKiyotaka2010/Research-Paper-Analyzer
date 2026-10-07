"""
Parses GROBID's TEI XML output into plain structures the rest of the
pipeline can work with: header metadata, body sections (in reading
order), and the bibliography. This is a thin layer over lxml — it does
NOT do the LLM-based structural tagging (Theorem/Proof/etc.) from
Stage 2.3; that's a separate step in app.services.structural_decomposition,
since tagging requires understanding content, not just TEI structure.
"""
from dataclasses import dataclass, field

from lxml import etree

_TEI_NS = {"tei": "http://www.tei-c.org/ns/1.0"}


@dataclass
class TeiSection:
    heading: str | None
    text: str
    sequence: int


@dataclass
class TeiReference:
    raw_text: str
    title: str | None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None


@dataclass
class TeiDocument:
    title: str | None
    abstract: str | None
    authors: list[str]
    sections: list[TeiSection]
    references: list[TeiReference]


def _text_of(el) -> str:
    """Flattens all text content of an element, collapsing whitespace."""
    text = " ".join(el.itertext())
    return " ".join(text.split())


def parse_tei(tei_xml: str) -> TeiDocument:
    root = etree.fromstring(tei_xml.encode("utf-8"))

    title_el = root.find(".//tei:titleStmt/tei:title", _TEI_NS)
    title = _text_of(title_el) if title_el is not None else None

    abstract_el = root.find(".//tei:profileDesc/tei:abstract", _TEI_NS)
    abstract = _text_of(abstract_el) if abstract_el is not None else None

    authors = []
    for author_el in root.findall(".//tei:sourceDesc//tei:author", _TEI_NS):
        forename = author_el.find(".//tei:forename", _TEI_NS)
        surname = author_el.find(".//tei:surname", _TEI_NS)
        parts = [_text_of(forename) if forename is not None else "", _text_of(surname) if surname is not None else ""]
        name = " ".join(p for p in parts if p)
        if name:
            authors.append(name)

    sections = []
    body = root.find(".//tei:text/tei:body", _TEI_NS)
    if body is not None:
        for i, div in enumerate(body.findall("tei:div", _TEI_NS)):
            head_el = div.find("tei:head", _TEI_NS)
            heading = _text_of(head_el) if head_el is not None else None
            # exclude the heading itself from the body text
            text = _text_of(div)
            if heading and text.startswith(heading):
                text = text[len(heading):].strip()
            if text:
                sections.append(TeiSection(heading=heading, text=text, sequence=i))

    references = []
    for bibl in root.findall(".//tei:listBibl/tei:biblStruct", _TEI_NS):
        raw_text = _text_of(bibl)
        if not raw_text:
            continue

        ref_title_el = bibl.find(".//tei:title", _TEI_NS)
        ref_title = _text_of(ref_title_el) if ref_title_el is not None else None

        ref_authors = []
        for author_el in bibl.findall(".//tei:author", _TEI_NS):
            forename = author_el.find(".//tei:forename", _TEI_NS)
            surname = author_el.find(".//tei:surname", _TEI_NS)
            parts = [_text_of(forename) if forename is not None else "", _text_of(surname) if surname is not None else ""]
            name = " ".join(p for p in parts if p)
            if name:
                ref_authors.append(name)

        year = None
        date_el = bibl.find(".//tei:date", _TEI_NS)
        if date_el is not None:
            when = date_el.get("when")
            if when and len(when) >= 4 and when[:4].isdigit():
                year = int(when[:4])

        doi = None
        for idno in bibl.findall(".//tei:idno", _TEI_NS):
            if idno.get("type", "").lower() == "doi":
                doi = _text_of(idno)

        references.append(
            TeiReference(raw_text=raw_text, title=ref_title, authors=ref_authors, year=year, doi=doi)
        )

    return TeiDocument(
        title=title,
        abstract=abstract,
        authors=authors,
        sections=sections,
        references=references,
    )
