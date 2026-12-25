from veriframe.media.vision_filter import score_asset_topic_relevance


def test_relevance_scores_topic_matches_above_generic():
    topic = "Dholera Semiconductor Wafer Fab Cleanroom"
    good = score_asset_topic_relevance("dholera_semiconductor_cleanroom.jpg", topic)
    generic = score_asset_topic_relevance("modern_corporate_office_facade.jpg", topic)
    offtopic = score_asset_topic_relevance("hillside_broadcast_tower_dusk.jpg", topic)
    blocked = score_asset_topic_relevance("shape_of_bits_and_qubits.png", topic)

    assert good >= 0.8
    assert generic < 0.2
    assert offtopic < 0.2
    assert blocked == 0.0
