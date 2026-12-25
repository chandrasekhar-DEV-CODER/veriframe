import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from veriframe.config.providers import detect_providers, is_real_api_key
from veriframe.pipeline import render_upgraded_briefing_mp4
from veriframe.pipeline.parallel_orchestrator import _probe_media_seconds


def test_probe_media_seconds_handles_missing_and_failing_ffprobe():
    with tempfile.TemporaryDirectory() as tmp:
        missing = Path(tmp) / "does_not_exist.mp4"
        assert _probe_media_seconds(missing) == 0.0

    with patch("subprocess.check_output", side_effect=RuntimeError("ffprobe crashed")):
        assert _probe_media_seconds(Path("dummy.mp4")) == 0.0


def test_render_missing_run_dir_raises_cleanly():
    with tempfile.TemporaryDirectory() as tmp:
        bogus = Path(tmp) / "nonexistent_run"
        with pytest.raises((FileNotFoundError, ValueError, RuntimeError)):
            render_upgraded_briefing_mp4(run_dir=str(bogus))


def test_providers_zero_cost_fallback_without_keys(monkeypatch):
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VEO_API_KEY", "PEXELS_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert not is_real_api_key("")
    assert not is_real_api_key("   ")
    assert not is_real_api_key("YOUR_API_KEY_HERE")
    caps = detect_providers()
    assert hasattr(caps, 'llm_backend') and hasattr(caps, 'tts_backend')

def test_omniroute_config_opt_in(monkeypatch):
    from veriframe.config.providers import get_omniroute_config

    monkeypatch.setattr("veriframe.config.providers._load_dotenv_if_present", lambda *a, **k: None)
    monkeypatch.delenv("OMNIROUTE_BASE_URL", raising=False)
    monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)
    monkeypatch.delenv("OMNIROUTE_MODEL", raising=False)
    off_cfg = get_omniroute_config()
    assert off_cfg["enabled"] is False
    assert off_cfg["model"] == "auto/free"

    monkeypatch.setenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1/")
    monkeypatch.setenv("OMNIROUTE_MODEL", "auto/cheap")
    on_cfg = get_omniroute_config()
    assert on_cfg["enabled"] is True
    assert on_cfg["base_url"] == "http://localhost:20128/v1"
    assert on_cfg["model"] == "auto/cheap"
