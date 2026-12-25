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

def test_pipeline_modules_accept_engine_overrides():
    import inspect
    from veriframe.media.vision_filter import verify_image_relevance
    from veriframe.pipeline.deep_scriptwriter import write_deep_documentary_script
    from veriframe.pipeline.parallel_orchestrator import render_upgraded_briefing_mp4

    assert "engine_overrides" in inspect.signature(verify_image_relevance).parameters
    assert "engine_overrides" in inspect.signature(write_deep_documentary_script).parameters
    assert "engine_overrides" in inspect.signature(render_upgraded_briefing_mp4).parameters

    res = write_deep_documentary_script(
        {"topic": "Test Topic", "summary": "", "key_facts": [], "articles": []},
        run_nonce="override-check",
        engine_overrides={"llm": "ollama", "tts": "edge_te"},
    )
    assert res.get("engine_used", {}).get("llm_backend") == "ollama"
    assert res.get("engine_used", {}).get("tts_voice") == "te-IN-ShrutiNeural"

def test_openai_compat_caller_handles_unreachable_endpoint():
    from veriframe.pipeline.deep_scriptwriter import _call_openai_compat_chat

    out = _call_openai_compat_chat(
        "http://127.0.0.1:59999/v1",
        "auto/free",
        "Test prompt",
        timeout_sec=0.5,
    )
    assert out is None

def test_verify_dossier_claims_corroborates_and_flags_unconfirmed():
    from veriframe.pipeline.deep_scriptwriter import verify_dossier_claims, write_deep_documentary_script

    dossier = {
        "topic": "Dholera Semiconductor Fab",
        "sources_analyzed": 2,
        "articles": [
            {"title": "Dholera Fab Construction", "summary": "Tata Electronics and PSMC advance semiconductor wafer facility in Dholera."},
            {"title": "Wafer Capacity Update", "summary": "Dholera semiconductor project targets high-volume wafer fabrication."},
        ],
        "verified_facts": ["Tata Electronics and PSMC advance semiconductor wafer facility in Dholera."],
        "official_claims_to_scrutinize": ["Unverified hypothetical quantum orbital fab on Mars"],
        "risks_and_bottlenecks": ["Water supply scaling needs verification."],
    }
    report = verify_dossier_claims(dossier)
    assert len(report["verified_claims"]) >= 1
    assert any("Mars" in item["claim"] for item in report["disputed_or_unconfirmed"])

    script = write_deep_documentary_script(dossier, run_nonce="claim-check")
    assert "claim_verification" in script

def test_plan_beat_visual_queries_attaches_queries_per_beat():
    from veriframe.pipeline.deep_scriptwriter import write_deep_documentary_script

    dossier = {
        "topic": "Dholera Semiconductor Fab",
        "sources_analyzed": 1,
        "verified_facts": ["Semiconductor wafer fabrication plant planned in Dholera special investment region."],
    }
    res = write_deep_documentary_script(dossier, run_nonce="visual-q-check")
    beats = res.get("beats") or []
    assert len(beats) == 4
    assert all(isinstance(b.get("visual_queries"), list) and len(b["visual_queries"]) >= 1 for b in beats)
