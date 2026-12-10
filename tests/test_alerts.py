import json

import pytest

from servicios_common import alerts
from servicios_common.alerts import AlertError, NtfyConfig, send_push


def test_dry_run_writes_json_and_does_not_touch_the_network(tmp_path, monkeypatch):
    monkeypatch.setattr(alerts.urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used in dry-run")))
    result = send_push("Contrato por vencer", "Seguro vence en 7 días", priority=4, tags=["warning"],
                       outbox=tmp_path, config=NtfyConfig(topic="demo-alertas"))
    assert result.live is False and result.path.exists()
    data = json.loads(result.path.read_text(encoding="utf-8"))
    assert data["title"] == "Contrato por vencer"
    assert data["priority"] == 4 and data["tags"] == ["warning"]
    assert data["topic"] == "demo-alertas"


def test_priority_is_validated(tmp_path):
    with pytest.raises(AlertError):
        send_push("x", "y", priority=9, outbox=tmp_path)


def test_live_needs_url_and_topic():
    with pytest.raises(AlertError, match="NTFY_URL"):
        send_push("x", "y", live=True, config=NtfyConfig())


def test_live_posts_to_topic_with_headers_and_basic_auth(monkeypatch):
    seen = {}

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["data"] = request.data
        seen["headers"] = {k.lower(): v for k, v in request.header_items()}
        return FakeResponse()

    monkeypatch.setattr(alerts.urllib.request, "urlopen", fake_urlopen)
    cfg = NtfyConfig(url="https://ntfy.test/", topic="demo-alertas", user="kevin", password="pw")
    cfg = NtfyConfig.from_env({"NTFY_URL": "https://ntfy.test/", "NTFY_TOPIC_DEMO": "demo-alertas",
                               "NTFY_USER": "kevin", "NTFY_PASSWORD": "pw"})
    result = send_push("Aviso", "Hola mundo", priority=5, tags=["rotating_light", "warning"], live=True, config=cfg)
    assert result.live is True
    assert seen["url"] == "https://ntfy.test/demo-alertas"
    assert seen["data"] == "Hola mundo".encode("utf-8")
    assert seen["headers"]["priority"] == "5"
    assert seen["headers"]["tags"] == "rotating_light,warning"
    assert seen["headers"]["authorization"].startswith("Basic ")


def test_non_latin1_titles_are_encoded_for_headers(monkeypatch):
    seen = {}

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(alerts.urllib.request, "urlopen",
                        lambda request, timeout=None: seen.update(h={k.lower(): v for k, v in request.header_items()})
                        or FakeResponse())
    cfg = NtfyConfig(url="https://ntfy.test", topic="demo-x", token="tok")
    send_push("Alerta ✅", "ok", live=True, config=cfg)
    assert seen["h"]["title"].startswith("=?UTF-8?B?")
    assert seen["h"]["authorization"] == "Bearer tok"


def test_config_from_env_strips_trailing_slash():
    cfg = NtfyConfig.from_env({"NTFY_URL": "https://ntfy.test/", "NTFY_TOPIC_DEMO": "demo-a"})
    assert cfg.url == "https://ntfy.test" and cfg.topic == "demo-a"
