from app.services import embedding_service


def test_embed_batch_empty_input_does_not_load_the_model():
    # Must not import sentence-transformers or download weights for an empty batch.
    assert embedding_service.embed_batch([]) == []


def test_pdf_fallback_extracts_text_from_a_real_pdf(tmp_path):
    # Uses the real PyMuPDF library (its API changed across major versions).
    import pymupdf

    from app.services import pdf_fallback

    path = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Bounded gaps between primes")
    doc.new_page().insert_text((72, 72), "Second page text")
    doc.save(str(path))
    doc.close()

    text = pdf_fallback.extract_raw_text(str(path))
    assert "Bounded gaps between primes" in text and "Second page text" in text
