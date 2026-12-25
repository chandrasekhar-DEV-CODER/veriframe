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

def test_candidate_ranking_prioritizes_topic_matches():
    from veriframe.media.vision_filter import score_asset_topic_relevance

    topic = "Dholera Semiconductor Fab"
    pool = [
        "hillside_broadcast_tower_dusk.jpg",
        "shape_of_bits_and_qubits.png",
        "dholera_semiconductor_fab_cleanroom.jpg",
        "modern_corporate_office_facade.jpg",
    ]
    ranked = sorted(pool, key=lambda name: score_asset_topic_relevance(name, topic), reverse=True)
    assert ranked[0] == "dholera_semiconductor_fab_cleanroom.jpg"
    assert ranked[-1] == "shape_of_bits_and_qubits.png"
