from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from veriframe.media import verification_router as vrouter


def test_verify_api_chain_fails_over_in_priority_order(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("VERIFRAME_ALLOW_VERIFY_API", "1")
    monkeypatch.setenv("VERIFRAME_VERIFY_API_MODEL", "primary-verify")
    monkeypatch.setenv("VERIFRAME_VERIFY_API_FALLBACK_MODEL", "secondary-verify")

    called: list[str] = []

    def fake_invoke(spec, topic, claim_or_caption, image_path=None):
        called.append(spec.model_id)
        if spec.model_id == "primary-verify":
            raise RuntimeError("429 rate limit")
        return {"relevant": True, "is_slide_or_logo": False, "reason": "matched topic"}

    with patch.object(vrouter, "_invoke_gemini_verify", side_effect=fake_invoke):
        res = vrouter.verify_asset_with_priority(
            topic="Deep-sea exploration",
            claim_or_caption="Autonomous ROV mapping hydrothermal vents",
        )

    assert called == ["primary-verify", "secondary-verify"]
    assert res["stage"] == "api_chain"
    assert res["model_id"] == "secondary-verify"
    assert res["passed"] is True
    assert len(res["attempts"]) == 2
    assert res["attempts"][0]["ok"] is False
    assert res["attempts"][1]["ok"] is True


def test_verify_falls_back_to_local_when_all_apis_fail(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("VERIFRAME_ALLOW_VERIFY_API", "1")
    monkeypatch.setenv("VERIFRAME_VERIFY_API_MODEL", "primary-verify")
    monkeypatch.setenv("VERIFRAME_VERIFY_API_FALLBACK_MODEL", "secondary-verify")

    def always_fail(spec, topic, claim_or_caption, image_path=None):
        raise RuntimeError("timeout")

    with patch.object(vrouter, "_invoke_gemini_verify", side_effect=always_fail):
        res = vrouter.verify_asset_with_priority(
            topic="Deep-sea exploration",
            claim_or_caption="Deep-sea ocean floor bathymetry drone",
        )

    assert res["stage"] == "local_heuristic_fallback"
    assert res["passed"] is True
    assert len(res["attempts"]) == 3


def test_verify_skips_api_when_not_approved(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("VERIFRAME_ALLOW_VERIFY_API", raising=False)

    res = vrouter.verify_asset_with_priority(
        topic="Deep-sea exploration",
        claim_or_caption="Epi Info 7 university campus building",
    )

    assert res["stage"] == "local_heuristic_fallback"
    assert res["passed"] is False
    assert len(res["attempts"]) == 1


def test_verify_api_rejects_slide_or_logo(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("VERIFRAME_ALLOW_VERIFY_API", "1")

    with patch.object(
        vrouter,
        "_invoke_gemini_verify",
        return_value={"relevant": True, "is_slide_or_logo": True, "reason": "presentation slide"},
    ):
        res = vrouter.verify_asset_with_priority(
            topic="Deep-sea exploration",
            claim_or_caption="Deep-sea slide deck",
            image_path=Path("slide.png"),
        )

    assert res["stage"] == "api_chain"
    assert res["passed"] is False
