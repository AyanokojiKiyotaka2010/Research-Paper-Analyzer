from app.services.tei_parser import parse_tei

SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt><title level="a" type="main">A Sample Paper on Prime Distributions</title></titleStmt>
      <sourceDesc><biblStruct><analytic>
        <author><persName><forename type="first">Jane</forename><surname>Doe</surname></persName></author>
        <author><persName><forename type="first">John</forename><surname>Smith</surname></persName></author>
      </analytic></biblStruct></sourceDesc>
    </fileDesc>
    <profileDesc><abstract><p>We prove a new bound on prime gaps.</p></abstract></profileDesc>
  </teiHeader>
  <text><body>
    <div><head>1 Introduction</head><p>Prime distribution has been studied extensively.</p></div>
    <div><head>2 Main Theorem</head><p>Theorem 1. For all large n, the gap is bounded.</p></div>
    <div><p>A section with no heading.</p></div>
    <listBibl>
      <biblStruct>
        <analytic>
          <title level="a">On Prime Gaps</title>
          <author><persName><forename type="first">Alice</forename><surname>Johnson</surname></persName></author>
        </analytic>
        <monogr><imprint><date when="2019-01-01">2019</date></imprint></monogr>
        <idno type="DOI">10.1234/example.2019</idno>
      </biblStruct>
      <biblStruct><analytic><title level="a">Untitled-year ref</title></analytic></biblStruct>
    </listBibl>
  </body></text>
</TEI>"""


def test_header_metadata():
    doc = parse_tei(SAMPLE)
    assert doc.title == "A Sample Paper on Prime Distributions"
    assert doc.authors == ["Jane Doe", "John Smith"]
    assert doc.abstract == "We prove a new bound on prime gaps."


def test_sections_in_order_with_heading_stripped_from_text():
    doc = parse_tei(SAMPLE)
    assert [s.heading for s in doc.sections] == ["1 Introduction", "2 Main Theorem", None]
    assert [s.sequence for s in doc.sections] == [0, 1, 2]
    assert doc.sections[1].text.startswith("Theorem 1.")


def test_bibliography_extraction():
    doc = parse_tei(SAMPLE)
    assert len(doc.references) == 2
    ref = doc.references[0]
    assert (ref.title, ref.authors, ref.year, ref.doi) == ("On Prime Gaps", ["Alice Johnson"], 2019, "10.1234/example.2019")
    assert doc.references[1].year is None and doc.references[1].doi is None
