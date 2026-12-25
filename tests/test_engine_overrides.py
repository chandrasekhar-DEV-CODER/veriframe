from veriframe.config.providers import resolve_engine_overrides


def test_default_zero_cost_overrides(monkeypatch):
    monkeypatch.setattr("veriframe.config.providers._load_dotenv_if_present", lambda *a, **k: None)
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VEO_API_KEY", "ELEVENLABS_API_KEY", "OMNIROUTE_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    cfg = resolve_engine_overrides(None)
    assert cfg["vision_backend"] == "local_heuristic"
    assert cfg["video_backend"] == "stock_ken_burns"
    assert cfg["tts_backend"] == "edge-tts"
    assert cfg["tts_voice"] == "en-IN-NeerjaNeural"
    assert cfg["fallbacks"] == []


def test_omniroute_and_ollama_overrides(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")

    omni_cfg = resolve_engine_overrides({"llm": "omniroute_free", "vision": "omniroute", "tts": "edge_te"})
    assert omni_cfg["llm_backend"] == "omniroute"
    assert omni_cfg["llm_model"] == "auto/free"
    assert omni_cfg["vision_backend"] == "omniroute"
    assert omni_cfg["tts_voice"] == "te-IN-ShrutiNeural"

    ollama_cfg = resolve_engine_overrides({"llm": "ollama", "tts": "edge_hi"})
    assert ollama_cfg["llm_backend"] == "ollama"
    assert ollama_cfg["llm_model"] == "llama3.2:3b"
    assert ollama_cfg["tts_voice"] == "hi-IN-SwaraNeural"
    assert ollama_cfg["is_zero_cost"] is True


def test_missing_key_graceful_fallback(monkeypatch):
    monkeypatch.setattr("veriframe.config.providers._load_dotenv_if_present", lambda *a, **k: None)
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VEO_API_KEY", "ELEVENLABS_API_KEY", "OMNIROUTE_BASE_URL"):
        monkeypatch.delenv(k, raising=False)

    cfg = resolve_engine_overrides({
        "llm": "omniroute_cheap",
        "vision": "gemini",
        "video": "veo",
        "tts": "elevenlabs",
    })
    assert cfg["vision_backend"] == "local_heuristic"
    assert cfg["video_backend"] == "stock_ken_burns"
    assert cfg["tts_backend"] == "edge-tts"
    assert len(cfg["fallbacks"]) == 4
