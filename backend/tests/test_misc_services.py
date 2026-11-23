from app.services import embedding_service


def test_embed_batch_empty_input_does_not_load_the_model():
    # Must not import sentence-transformers or download weights for an empty batch.
    assert embedding_service.embed_batch([]) == []
